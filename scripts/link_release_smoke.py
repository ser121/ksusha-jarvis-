"""Loopback-only v3 link smoke on synthetic staged or restored Docker data."""
import argparse
import hashlib
import json
from urllib.parse import quote

from scripts.folder_release_smoke import smoke_v2
from scripts.release_smoke import (
    PASSWORD, EDIT_TITLE, EDIT_JSON, MEMORY_KEY, MEMORY_VALUE,
    authenticated_cookie, expect_json, require,
)

LINKS = "/v2/memory/links"
THIRD_TITLE = "Синтетический проект связи CI"
THIRD_CONTENT = {"fixture": "relation archive"}


def smoke_v3(port, phase, schema_version=3, *, include_agent=True):
    require(schema_version in (3,4) and (schema_version==3 or phase=="after"), "read-only v3 link regression on v4")
    require(include_agent or (schema_version==4 and phase=="after"),"memory-only digest only on read-only v4 stage")
    # Reuse the read-only folder regression on v3, including exact
    # original placement, category projection and record edit revision.
    smoke_v2(port, "after", schema_version=schema_version)
    expect_json(port, LINKS + "/capabilities", 401)
    headers, _ = expect_json(port, "/auth/session", 200, method="POST", body={"password": PASSWORD})
    cookie = authenticated_cookie(headers)
    headers, capability = expect_json(port, LINKS + "/capabilities", 200, cookie=cookie)
    require(capability == {"enabled": True, "migration_required": False} and
            headers.get("Cache-Control") == "no-store", "explicit v3 link capability")
    _, page = expect_json(port, "/v2/memory/page?folder=people&limit=20", 200, cookie=cookie)
    records = {row["title"]: row["id"] for row in page["items"]}
    require(EDIT_TITLE in records and MEMORY_KEY in records, "both prior v1/v2 endpoints")
    a, b = records[EDIT_TITLE], records[MEMORY_KEY]
    require(a != b, "distinct source records")
    _, legacy = expect_json(port, "/memory/" + MEMORY_KEY, 200, cookie=cookie)
    require(legacy == {"key": MEMORY_KEY, "value": MEMORY_VALUE}, "legacy endpoint unchanged")

    def get_links(item, status, total, authorized=True):
        url = LINKS + "?item_id=" + quote(item, safe="") + "&status=" + status + "&offset=0&limit=20"
        headers, data = expect_json(port, url, 200 if authorized else 401,
                                    **({"cookie": cookie} if authorized else {}))
        require(headers.get("Cache-Control") == "no-store", "private relation page no-store")
        if not authorized:
            return
        require(set(data) == {"total", "offset", "limit", "items", "omitted", "scanned",
                               "next_offset", "pagination_limited", "item_id", "status"} and
                data["item_id"] == item and data["status"] == status and data["offset"] == 0 and
                data["limit"] == 20 and data["total"] == data["scanned"] == total and
                data["omitted"] == 0 and data["next_offset"] is None and
                data["pagination_limited"] is False and len(data["items"]) == total,
                "exact bounded relation page and attested scope")
        require(0 < int(headers.get("Content-Length", "0")) <= 96*1024, "relation page byte limit")
        return data["items"]

    def mutation(path, body, code=200, authorized=True):
        headers, result = expect_json(port, path, code, method="POST", body=body,
                                      **({"cookie": cookie} if authorized else {}))
        require(headers.get("Cache-Control") == "no-store", "private relation mutation no-store")
        return result

    def verify_row(row, x, y, status, revision):
        require(set(row) == {"id", "item_a", "item_b", "status", "revision", "created_at", "updated_at"}
                and (row["item_a"], row["item_b"]) == tuple(sorted((x, y)))
                and row["status"] == status and row["revision"] == revision,
                "canonical pair and exact revision/status")

    get_links(a, "active", 0 if phase == "before" else 1, authorized=False)
    if phase == "before":
        get_links(a, "active", 0)
        get_links(a, "archived", 0)
        payload = {"item_a": b, "item_b": a, "confirm": True}
        mutation(LINKS, payload, 401, authorized=False)
        mutation(LINKS, {**payload, "confirm": False}, 422)
        mutation(LINKS, {**payload, "item_b": b}, 422)
        mutation(LINKS, {**payload, "item_b": "synthetic-absent-record"}, 404)
        initial = mutation(LINKS, payload)
        verify_row(initial, a, b, "active", 0)
        mutation(LINKS, {"item_a": a, "item_b": b, "confirm": True}, 409)
        route = LINKS + "/" + initial["id"]
        mutation(route + "/archive", {"expected_revision": 1, "confirm": True}, 409)
        archived = mutation(route + "/archive", {"expected_revision": 0, "confirm": True})
        verify_row(archived, a, b, "archived", 1)
        get_links(a, "active", 0)
        require(get_links(a, "archived", 1)[0]["id"] == initial["id"], "archived rather than removed")
        mutation(route + "/restore", {"expected_revision": 0, "confirm": True}, 409)
        restored = mutation(route + "/restore", {"expected_revision": 1, "confirm": True})
        verify_row(restored, a, b, "active", 2)
        require(restored["id"] == initial["id"], "restore preserves identity")
        # A second pair remains archived across recreation AND recovery.
        _, suggestion = expect_json(port, "/v2/memory/suggestions", 200, method="POST", cookie=cookie,
            body={"item_type": "project", "title": THIRD_TITLE, "content": THIRD_CONTENT})
        _, decision = expect_json(port, "/v2/memory/suggestions/" + suggestion["id"] + "/decision",
            200, method="POST", cookie=cookie, body={"approve": True})
        c = decision["memory_item_id"]
        other = mutation(LINKS, {"item_a": a, "item_b": c, "confirm": True})
        verify_row(other, a, c, "active", 0)
        other = mutation(LINKS + "/" + other["id"] + "/archive", {"expected_revision": 0, "confirm": True})
        verify_row(other, a, c, "archived", 1)

    _, projects = expect_json(port, "/v2/memory/page?folder=projects", 200, cookie=cookie)
    found = [r for r in projects["items"] if r["title"] == THIRD_TITLE]
    require(len(found) == 1, "synthetic additional related endpoint persisted")
    c = found[0]["id"]
    active, archived = get_links(a, "active", 1)[0], get_links(a, "archived", 1)[0]
    for row, counterpart, title, typ, status, revision in (
        (active, b, MEMORY_KEY, "fact", "active", 2),
        (archived, c, THIRD_TITLE, "project", "archived", 1),
    ):
        require((row["related_id"], row["related_title"], row["related_type"]) == (counterpart, title, typ),
                "scope contains only counterpart preview")
        verify_row({k:v for k,v in row.items() if not k.startswith("related_")}, a, counterpart, status, revision)
        reverse = get_links(counterpart, status, 1)[0]
        require(reverse["id"] == row["id"] and reverse["related_id"] == a and
                reverse["related_title"] == EDIT_TITLE and reverse["revision"] == revision,
                "same symmetric relation on opposite endpoint")
    get_links(b, "archived", 0)
    get_links(c, "active", 0)
    require(active["id"] != archived["id"], "unique separate retained pairs")
    # Read full original records and AGENT queue without rerunning anything.
    _, edited = expect_json(port, "/v2/memory/items/" + quote(a, safe="") + "/edit", 200, cookie=cookie)
    require(edited["content_json"] == EDIT_JSON and edited["revision"] == 1, "exact original editor content unchanged")
    _, third = expect_json(port, "/v2/memory/items/" + quote(c, safe="") + "/edit", 200, cookie=cookie)
    require(json.loads(third["content_json"]) == THIRD_CONTENT and third["revision"] == 0, "linked record unchanged")
    _, placement = expect_json(port, "/v2/memory/folders/placement/" + quote(a, safe=""), 200, cookie=cookie)
    require(placement["revision"] == 1 and placement["folder_id"], "original placement unchanged")
    if include_agent:
        _, tasks = expect_json(port, "/agent/tasks", 200, cookie=cookie)
        require(len(tasks) == 3 and {t["tool"] for t in tasks} == {"clock.now","memory.search_count","reminder.local"}
                and all(t["status"] == ("queued" if t["tool"] == "reminder.local" else "succeeded") for t in tasks),
                "unchanged synthetic AGENT queue")
        _, reminders = expect_json(port, "/agent/reminders", 200, cookie=cookie)
        require(len(reminders["items"]) == 1 and reminders["items"][0]["text"] == "Синтетическое напоминание"
                and not reminders["items"][0]["is_due"], "unchanged future reminder")
    expect_json(port, "/auth/session", 200, method="DELETE", cookie=cookie)
    expect_json(port, LINKS + "/capabilities", 401, cookie=cookie)
    # Digest the exact synthetic IDs, record/placement revisions, timestamps,
    # retained relation identities and task state; no record data in logs.
    fixture = {"active": active, "archived": archived, "edited": edited, "third": third, "placement": placement}
    if include_agent:
        fixture.update(tasks=sorted(tasks,key=lambda x:x["id"]),reminders=reminders["items"])
    digest = hashlib.sha256(json.dumps(fixture, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    print(("K-01 v3 exact fixture digest: " if include_agent else "K-01 v3 exact memory-only fixture digest: ") + digest)
    print(f"K-01 v3 link loopback smoke ({phase}): OK")
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--phase", choices=("before", "after", "restored"), required=True)
    args = parser.parse_args()
    smoke_v3(args.port, args.phase)


if __name__ == "__main__":
    main()
