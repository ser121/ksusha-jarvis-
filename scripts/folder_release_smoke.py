"""Loopback-only v2 folder smoke on synthetic staged Docker data."""
import argparse

from scripts.release_smoke import (
    PASSWORD, EDIT_TITLE, EDIT_JSON, authenticated_cookie, expect_json,
    require, wait_healthy, verify_static_assets,
)

ROOT_NAME = "Синтетическая папка CI"
CHILD_NAME = "Синтетическая вложенная папка CI"
ARCHIVE_NAME = "Синтетическая пустая папка CI"


def smoke_v2(port, phase, schema_version=2):
    require(schema_version in (2,3,4) and (schema_version==2 or phase=="after"), "read-only folder regression on v3/v4")
    wait_healthy(port)
    verify_static_assets(port)
    expect_json(port, "/v2/memory/folders/capabilities", 401)
    headers, _ = expect_json(port, "/auth/session", 200, method="POST", body={"password": PASSWORD})
    cookie = authenticated_cookie(headers)
    _, caps = expect_json(port, "/v2/memory/folders/capabilities", 200, cookie=cookie)
    require(caps == {"enabled": True, "migration_required": False}, "explicit folder staging enabled")
    _, page = expect_json(port, "/v2/memory/page?folder=people", 200, cookie=cookie)
    matches = [item for item in page["items"] if item.get("title") == EDIT_TITLE]
    require(len(matches) == 1, "migrated synthetic owner memory")
    memory_id = matches[0]["id"]
    expect_json(port, "/v2/memory/links/capabilities", 401)
    _, links = expect_json(port, "/v2/memory/links/capabilities", 200, cookie=cookie)
    require(links == {"enabled": schema_version>=3, "migration_required": schema_version==2},
            "link capability matches staged schema")
    if schema_version==2:
        expect_json(port, "/v2/memory/links?item_id="+memory_id, 503, cookie=cookie)
    if phase == "before":
        expect_json(port, "/v2/memory/folders", 422, method="POST", cookie=cookie,
                    body={"name": ROOT_NAME, "confirm": False})
        _, parent = expect_json(port, "/v2/memory/folders", 200, method="POST", cookie=cookie,
                                body={"name": ROOT_NAME, "confirm": True})
        _, child = expect_json(port, "/v2/memory/folders", 200, method="POST", cookie=cookie,
                               body={"name": CHILD_NAME, "parent_id": parent["id"], "confirm": True})
        expect_json(port, "/v2/memory/folders/"+parent["id"]+"/move", 409, method="POST", cookie=cookie,
                    body={"parent_id": child["id"], "expected_revision": 0, "confirm": True})
        assignment = {"item_id": memory_id, "folder_id": child["id"], "expected_revision": 0, "confirm": True}
        _, placed = expect_json(port, "/v2/memory/folders/placement", 200, method="POST", cookie=cookie, body=assignment)
        require(placed["revision"] == 1, "folder placement CAS")
        expect_json(port, "/v2/memory/folders/placement", 409, method="POST", cookie=cookie, body=assignment)
        expect_json(port, "/v2/memory/folders/"+child["id"]+"/archive", 409, method="POST", cookie=cookie,
                    body={"expected_revision": 0, "confirm": True})
        _, empty = expect_json(port,"/v2/memory/folders",200,method="POST",cookie=cookie,
                              body={"name":ARCHIVE_NAME,"confirm":True})
        _, archived = expect_json(port,"/v2/memory/folders/"+empty["id"]+"/archive",200,method="POST",cookie=cookie,
                                  body={"expected_revision":0,"confirm":True})
        require(archived["status"]=="archived","empty folder archived, not deleted")
    _, roots = expect_json(port, "/v2/memory/folders", 200, cookie=cookie)
    require(roots["total"] == 1 and roots["items"][0]["name"] == ROOT_NAME, "root and archive persistence")
    parent_id=roots["items"][0]["id"]
    _, children=expect_json(port,"/v2/memory/folders?parent_id="+parent_id,200,cookie=cookie)
    require(children["total"]==1 and children["items"][0]["name"]==CHILD_NAME,"actual nested folder")
    child_id=children["items"][0]["id"]
    _, entries=expect_json(port,"/v2/memory/folders/entries?folder_id="+child_id,200,cookie=cookie)
    require(entries["total"]==1 and entries["items"][0]["id"]==memory_id,"folder placement persistence")
    # Category projection must preserve the matching ancestor path and
    # never return an unscoped page or include the nonmatching category.
    expect_json(port,"/v2/memory/folders?category=people",401)
    _, scoped=expect_json(port,"/v2/memory/folders?category=people",200,cookie=cookie)
    require(scoped["category"]=="people" and scoped["total"]==1 and
            scoped["items"][0]["id"]==parent_id and scoped["items"][0]["folder_count"]==1 and
            scoped["items"][0]["item_count"]==0,"category ancestor visibility")
    _, scope_children=expect_json(port,"/v2/memory/folders?category=people&parent_id="+parent_id,200,cookie=cookie)
    require(scope_children["category"]=="people" and scope_children["total"]==1 and
            scope_children["items"][0]["id"]==child_id and scope_children["items"][0]["item_count"]==1,
            "category nested visibility")
    _, scope_entries=expect_json(port,"/v2/memory/folders/entries?category=people&folder_id="+child_id,200,cookie=cookie)
    require(scope_entries["category"]=="people" and scope_entries["items"]==entries["items"],
            "category scoped record")
    _, nonmatching=expect_json(port,"/v2/memory/folders?category=projects",200,cookie=cookie)
    require(nonmatching["category"]=="projects" and nonmatching["total"]==0,"nonmatching folder excluded")
    _, nonmatching_entries=expect_json(port,"/v2/memory/folders/entries?category=projects&folder_id="+child_id,200,cookie=cookie)
    require(nonmatching_entries["category"]=="projects" and nonmatching_entries["total"]==0,"nonmatching entry excluded")
    expect_json(port,"/v2/memory/folders?category=unknown",422,cookie=cookie)
    _, placement=expect_json(port,"/v2/memory/folders/placement/"+memory_id,200,cookie=cookie)
    require(placement=={"item_id":memory_id,"folder_id":child_id,"revision":1},"exact placement revision")
    _, edited=expect_json(port,"/v2/memory/items/"+memory_id+"/edit",200,cookie=cookie)
    require(edited["content_json"]==EDIT_JSON and edited["revision"]==1,"original content and revision unchanged")
    expect_json(port,"/auth/session",200,method="DELETE",cookie=cookie)
    expect_json(port,"/v2/memory/folders",401,cookie=cookie)
    print(f"K-01 v{schema_version} folder loopback smoke ({phase}): OK")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,required=True)
    parser.add_argument("--phase",choices=("before","after"),required=True)
    args=parser.parse_args()
    smoke_v2(args.port,args.phase)


if __name__=="__main__":
    main()
