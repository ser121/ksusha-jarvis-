"""Smoke-test K-01 exclusively over an isolated runner's loopback interface.

All data and credentials in this file are synthetic test fixtures.
"""
import argparse
from http.cookies import SimpleCookie
import json
from pathlib import Path
import time
import urllib.error
import urllib.request


PASSWORD = "k01-smoke-only-password"
MEMORY_KEY = "release-smoke"
MEMORY_VALUE = "Тест сохранения памяти K-01"
REVIEW_KEY = "release-smoke-review"
REVIEW_TITLE = "Синтетическое предложение"
EDIT_TITLE = "Синтетическая запись после редактирования"
EDIT_JSON = '{"n":9007199254740993,"text":"фикстура"}'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def request(port, path, *, method="GET", body=None, cookie=None):
    if not 1 <= port <= 65535 or not path.startswith("/") or path.startswith("//"):
        raise ValueError("Invalid loopback request")
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", data=data, method=method, headers=headers,
    )
    try:
        response = OPENER.open(req, timeout=4)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, response.headers, response.read()


def require(condition, label):
    if not condition:
        raise RuntimeError(f"Smoke check failed: {label}")


def expect_json(port, path, status, **kwargs):
    actual, headers, payload = request(port, path, **kwargs)
    require(actual == status, f"{path} expected HTTP {status}, got {actual}")
    try:
        return headers, json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError(f"Smoke check failed: {path} did not return JSON") from None


def wait_healthy(port):
    for _ in range(45):
        try:
            _, result = expect_json(port, "/health", 200)
            require(result.get("status") == "healthy", "healthy API")
            require(result.get("ai_configured") is False, "no AI provider configured")
            return
        except (OSError, RuntimeError):
            time.sleep(1)
    raise RuntimeError("Smoke check failed: healthy offline API not available")


def authenticated_cookie(headers):
    raw = headers.get("Set-Cookie", "")
    cookies = SimpleCookie()
    cookies.load(raw)
    require(len(cookies) == 1, "exactly one session cookie")
    morsel = next(iter(cookies.values()))
    require(bool(morsel.value), "session cookie has value")
    require(bool(morsel["secure"]) and bool(morsel["httponly"]), "secure HttpOnly cookie")
    require(morsel["samesite"].lower() == "strict", "SameSite=Strict cookie")
    return f"{morsel.key}={morsel.value}"


# Fixed public runtime assets; compare the exact clean checked-out source
# bytes rather than accepting a 200 response for an old cached shell.
APP_ROOT = Path(__file__).resolve().parents[1] / "app"
RUNTIME_ASSETS = (
    "index.html", "styles.css", "manifest.webmanifest", "sw.js", "app.js",
    "ui-state.js", "voice-recorder.js", "voice-pcm.js", "voice-turn-preview.js", "voice-output.js", "voice-local-speech.js",
    "memory-edit.js", "memory-manual-draft.js", "memory-links.js", "memory-attachments.js", "avatar-stage.js", "avatar-fixture.js", "avatar-glb.js", "avatar-skin.js", "avatar-skin-fixture.js", "avatar-morph.js", "avatar-morph-fixture.js", "neural-map.js", "neural-volume.js", "folder-browser.js", "folder-graph.js", "reminder-ui.js", "agent-controls.js", "agent-status.js", "agent-notifications.js", "plan-preview.js", "plan-runtime-ui.js", "core-readiness-ui.js", "platform-auth-ui.js", "text-stats.js", "project-draft-ui.js",
)


def verify_static_assets(port):
    for name in RUNTIME_ASSETS:
        expected = (APP_ROOT / name).read_bytes()
        path = "/app/" if name == "index.html" else f"/app/{name}"
        status, _, body = request(port, path)
        require(status == 200, f"runtime asset {name} returns HTTP 200")
        require(bool(expected) and body == expected, f"runtime asset {name} equals exact source bytes")
    print(f"K-01 static assets: {len(RUNTIME_ASSETS)} exact source files verified")


def smoke(port, phase):
    wait_healthy(port)
    verify_static_assets(port)
    private_headers, _ = expect_json(port, "/memory", 401)
    require(private_headers.get("Cache-Control") == "no-store", "private responses are not cacheable")
    expect_json(port, "/auth/session", 401)
    expect_json(port, "/agent/tasks", 401)
    expect_json(port, "/auth/session", 401, method="POST", body={"password": "invalid"})
    headers, login = expect_json(
        port, "/auth/session", 200, method="POST", body={"password": PASSWORD},
    )
    require(login.get("status") == "authenticated", "authenticated login")
    # Explicitly send the secure cookie only to this loopback HTTP smoke test.
    # A real browser must receive and send it over HTTPS.
    cookie = authenticated_cookie(headers)
    _, state = expect_json(port, "/auth/session", 200, cookie=cookie)
    require(state.get("status") == "authenticated", "session status")
    expect_json(port, "/chat", 503, method="POST", cookie=cookie, body={"message": "offline smoke"})
    if phase == "before":
        _, saved = expect_json(
            port, "/memory", 200, method="POST", cookie=cookie,
            body={"key": MEMORY_KEY, "value": MEMORY_VALUE},
        )
        require(saved.get("status") == "saved", "write synthetic SQLite memory")
    _, item = expect_json(port, f"/memory/{MEMORY_KEY}", 200, cookie=cookie)
    require(item == {"key": MEMORY_KEY, "value": MEMORY_VALUE}, "read synthetic SQLite memory")
    expect_json(port, "/v2/memory/search/ranked", 401, method="POST", body={"q":"фикстура"})
    expect_json(port, "/v2/memory/suggestions/review", 401)
    if phase == "before":
        _, suggestion = expect_json(
            port, "/v2/memory/suggestions", 200, method="POST", cookie=cookie,
            body={"item_type":"fact", "key":REVIEW_KEY, "title":REVIEW_TITLE, "content":{"test":True}},
        )
        suggestion_id = suggestion["id"]
        _, review = expect_json(port, "/v2/memory/suggestions/review", 200, cookie=cookie)
        require(any(x["id"] == suggestion_id and x["content"] == {"test":True} for x in review["items"]),
                "complete pending review")
        decision_path = f"/v2/memory/suggestions/{suggestion_id}/decision"
        _, decision = expect_json(port, decision_path, 200, method="POST", cookie=cookie, body={"approve":True})
        expect_json(port, decision_path, 409, method="POST", cookie=cookie, body={"approve":True})
        edit_path = f"/v2/memory/items/{decision['memory_item_id']}/edit"
        _, initial = expect_json(port, edit_path, 200, cookie=cookie)
        require(initial["revision"] == 0 and initial["title"] == REVIEW_TITLE, "initial owner revision")
        edit = {"title":EDIT_TITLE,"content_json":EDIT_JSON,"expected_revision":0}
        expect_json(port, edit_path, 401, method="PATCH", body=edit)
        headers, result = expect_json(port, edit_path, 200, method="PATCH", body=edit, cookie=cookie)
        require(result["changed"] and result["revision"] == 1, "versioned owner edit")
        require(headers.get("Cache-Control") == "no-store", "edit not cacheable")
        expect_json(port, edit_path, 409, method="PATCH", body=edit, cookie=cookie)
        _, noop = expect_json(port, edit_path, 200, method="PATCH", cookie=cookie,
                             body={**edit,"expected_revision":1})
        require(not noop["changed"], "unchanged current revision is no-op")
    _, review = expect_json(port, "/v2/memory/suggestions/review", 200, cookie=cookie)
    require(review["total_pending"] == 0, "decision persists")
    ranked_headers, ranked = expect_json(
        port, "/v2/memory/search/ranked", 200, method="POST", cookie=cookie,
        body={"q":"фикстура", "limit":20},
    )
    require(ranked_headers.get("Cache-Control") == "no-store", "ranked search not cacheable")
    matches = [x for x in ranked["items"] if x.get("item_key") == REVIEW_KEY]
    require(len(matches) == 1 and matches[0]["title"] == EDIT_TITLE, "ranked updated memory")
    edit_path = f"/v2/memory/items/{matches[0]['id']}/edit"
    _, edited = expect_json(port, edit_path, 200, cookie=cookie)
    require(edited["revision"] == 1 and edited["content_json"] == EDIT_JSON,
            "exact versioned edit survives recreate")
    expect_json(port, "/v2/memory/page?folder=people", 401)
    preview_headers, page = expect_json(port, "/v2/memory/page?folder=people&limit=20", 200, cookie=cookie)
    require(preview_headers.get("Cache-Control") == "no-store", "preview page not cacheable")
    require(page["counts"]["fact"] >= 1 and page["page_total"] == page["counts"]["fact"],
            "owner category count from bounded page")
    require(any(x["id"] == matches[0]["id"] and x["title"] == EDIT_TITLE and
                x["content"] == EDIT_JSON and not x["preview_truncated"] for x in page["items"]),
            "bounded preview reflects exact saved record across recreate")
    require(0 < int(preview_headers.get("Content-Length", "0")) <= 96*1024,
            "preview page wire byte limit")
    expect_json(port, "/v2/memory/folders/capabilities", 401)
    _, folder_caps = expect_json(port, "/v2/memory/folders/capabilities", 200, cookie=cookie)
    require(folder_caps == {"enabled": False, "migration_required": True},
            "fresh v1 container does not auto-migrate folder schema")

    expect_json(port, "/v2/memory/links/capabilities", 401)
    _, links = expect_json(port, "/v2/memory/links/capabilities", 200, cookie=cookie)
    require(links == {"enabled": False, "migration_required": True}, "fresh v1 links unavailable")
    expect_json(port, "/v2/memory/links?item_id="+matches[0]["id"], 503, cookie=cookie)


    voice_headers, voice = expect_json(port, "/voice/capabilities", 200, cookie=cookie)
    require(voice.get("transcription") is False and voice.get("synthesis") is False, "voice provider deliberately disabled")
    require(voice_headers.get("Cache-Control") == "no-store", "voice capabilities not cacheable")
    _, catalog = expect_json(port, "/agent/tools", 200, cookie=cookie)
    require({tool.get("name") for tool in catalog} == {"clock.now","memory.search_count","reminder.local"}
            and all(tool.get("risk") == "read_only" for tool in catalog), "read-only tools catalog")
    expect_json(port, "/agent/reminders", 401)
    if phase=="before":
        from datetime import datetime, timedelta, timezone
        future=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()
        reminder={"text":"Синтетическое напоминание","due_at":future,"confirm":True}
        expect_json(port,"/agent/reminders",422,method="POST",cookie=cookie,body={**reminder,"confirm":False})
        _, scheduled=expect_json(port,"/agent/reminders",200,method="POST",cookie=cookie,body=reminder)
        require(scheduled["status"]=="queued" and scheduled["tool"]=="reminder.local","local future reminder queued")
    _, reminders=expect_json(port,"/agent/reminders",200,cookie=cookie)
    require(any(x["text"]=="Синтетическое напоминание" and x["status"]=="queued" and not x["is_due"] for x in reminders["items"])
            and reminders["delivery"]=="in_app_only","future reminder persists without delivery")
    print("K-01 local reminder persistence: OK")
    if phase == "before":
        _, task = expect_json(
            port, "/agent/tasks", 200, method="POST", cookie=cookie,
            body={"tool": "clock.now", "arguments": {}},
        )
        require(task.get("status") == "queued", "queue read-only task")
        _, task = expect_json(port, "/agent/tasks/run-one", 200, method="POST", cookie=cookie)
        require(task.get("status") == "succeeded", "run read-only task")
        expect_json(port, "/agent/tasks", 422, method="POST", cookie=cookie,
                    body={"tool":"unlisted.fixture","arguments":{}})
        _, count_task = expect_json(port, "/agent/tasks", 200, method="POST", cookie=cookie,
                                   body={"tool":"memory.search_count","arguments":{"query":"фикстура"}})
        require(count_task["status"] == "queued", "queue read-only memory tool")
        _, count_result = expect_json(port, "/agent/tasks/run-one", 200, method="POST", cookie=cookie)
        require(count_result["status"] == "succeeded" and count_result["result"]["count"] == 1,
                "read-only memory count result")
    _, tasks = expect_json(port, "/agent/tasks", 200, cookie=cookie)
    require(any(task.get("status") == "succeeded" for task in tasks), "persisted agent task")
    require(any(task.get("status") == "succeeded" and task.get("tool") == "memory.search_count"
                and task.get("result",{}).get("count") == 1 for task in tasks), "persisted memory tool result")
    logout_headers, logout = expect_json(port, "/auth/session", 200, method="DELETE", cookie=cookie)
    require(logout.get("status") == "signed_out", "logout")
    require("max-age=0" in logout_headers.get("Set-Cookie", "").lower(), "logout clears cookie")
    expect_json(port, "/auth/session", 401, cookie=cookie)
    print(f"K-01 loopback smoke ({phase}): OK")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--phase", choices=("before", "after"), required=True)
    args = parser.parse_args()
    smoke(args.port, args.phase)


if __name__ == "__main__":
    main()
