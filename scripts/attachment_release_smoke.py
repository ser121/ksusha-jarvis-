"""Loopback-only attachment smoke. All fixture bytes and credentials synthetic."""
import argparse
import base64
import hashlib
import json
import struct
import zlib
from urllib.parse import quote

from scripts.link_release_smoke import smoke_v3
from scripts.release_smoke import PASSWORD, EDIT_TITLE, authenticated_cookie, expect_json, request, require, wait_healthy

ROUTE = "/v2/memory/attachments"
ABSENT = "00000000-0000-0000-0000-000000000000"
METADATA = {"id", "item_id", "filename", "media_type", "size", "sha256", "status", "revision", "created_at", "updated_at"}
TEXT = "Синтетический файл испытаний K-01\n".encode()
def chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name+data))
PNG = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,6,0,0,0))
       + chunk(b"IDAT",zlib.compress(b"\x00\x01\x02\x03\xff")) + chunk(b"IEND",b""))
FIXTURES = (("Синтетический текст.txt", "text/plain", TEXT),
            ("Синтетическая схема.png", "image/png", PNG))


def payload(item, fixture):
    name, mime, content = fixture
    return {"item_id":item,"filename":name,"media_type":mime,"size":len(content),
            "sha256":hashlib.sha256(content).hexdigest(),
            "contents_base64":base64.b64encode(content).decode("ascii"),"confirm":True}


def capability(port, cookie, enabled):
    expect_json(port, ROUTE+"/capabilities",401)
    headers, value = expect_json(port, ROUTE+"/capabilities",200,cookie=cookie)
    require(headers.get("Cache-Control")=="no-store" and value=={
        "enabled":enabled,"migration_required":not enabled,
        "max_file_bytes":2097152,"max_owner_bytes":20971520,"max_owner_attachments":200},
        "attachment capability/no implicit migration")


def login(port):
    headers, _ = expect_json(port, "/auth/session",200,method="POST",body={"password":PASSWORD})
    return authenticated_cookie(headers)


def refuse_old(port, version):
    require(version in (1,2,3),"legacy version")
    # Docker run returns before the API listens. Poll only read-only health;
    # never retry the login or any mutation after an uncertain response.
    wait_healthy(port)
    cookie=login(port)
    capability(port,cookie,False)
    expect_json(port,ROUTE+"?item_id="+ABSENT,503,cookie=cookie)
    expect_json(port,ROUTE+"/"+ABSENT+"/download",503,cookie=cookie)
    expect_json(port,ROUTE,503,method="POST",body=payload(ABSENT,FIXTURES[0]),cookie=cookie)
    expect_json(port,"/auth/session",200,method="DELETE",cookie=cookie)
    print(f"K-01 v{version} attachments unavailable without explicit staging: OK")


def smoke_v4(port, phase, *, include_agent=True):
    require(phase in ("before","after","restored"),"v4 phase")
    require(include_agent or phase=="after","memory-only v4 regression must be read-only")
    previous = smoke_v3(port,"after",schema_version=4,include_agent=include_agent)
    cookie=login(port)
    capability(port,cookie,True)
    _, page=expect_json(port,"/v2/memory/page?folder=people&limit=20",200,cookie=cookie)
    records=[row["id"] for row in page["items"] if row["title"]==EDIT_TITLE]
    require(len(records)==1,"exact owner attachment record")
    item=records[0]
    def mutate(path, body, code=200, authorized=True):
        headers, result=expect_json(port,path,code,method="POST",body=body,
                                    **({"cookie":cookie} if authorized else {}))
        require(headers.get("Cache-Control")=="no-store","mutation no-store")
        return result
    def listing(status,total):
        headers, obj=expect_json(port,ROUTE+"?item_id="+quote(item,safe="")+"&status="+status+"&limit=20",
                                 200,cookie=cookie)
        require(headers.get("Cache-Control")=="no-store" and
                0<int(headers.get("Content-Length","0"))<=96*1024,"bounded private metadata")
        require(set(obj)=={"total","offset","limit","items","omitted","scanned","next_offset",
                           "pagination_limited","item_id","status"} and obj["item_id"]==item and
                obj["status"]==status and obj["offset"]==0 and obj["limit"]==20 and
                obj["total"]==obj["scanned"]==len(obj["items"])==total and obj["omitted"]==0 and
                obj["next_offset"] is None and obj["pagination_limited"] is False,
                "exact scoped metadata page")
        return obj["items"]
    def verify(row, fixture, status, revision):
        name,mime,contents=fixture
        require(set(row)==METADATA and row["item_id"]==item and
                (row["filename"],row["media_type"],row["size"],row["sha256"],row["status"],row["revision"])==
                (name,mime,len(contents),hashlib.sha256(contents).hexdigest(),status,revision),
                "exact metadata, no BLOB, status/revision")
    def download(row, fixture):
        code, h, raw=request(port,ROUTE+"/"+row["id"]+"/download",cookie=cookie)
        require(code==200 and raw==fixture[2] and
                h.get("Content-Type")=="application/octet-stream" and
                h.get("Content-Length")==str(len(raw)) and h.get("Cache-Control")=="no-store" and
                h.get("X-Content-Type-Options")=="nosniff" and h.get("X-Content-SHA256")==row["sha256"] and
                h.get("Content-Disposition")=="attachment; filename=attachment; filename*=UTF-8''"+quote(row["filename"],safe=""),
                "exact opaque attachment download")
        return hashlib.sha256(raw).hexdigest()
    expect_json(port,ROUTE+"?item_id="+item,401)
    expect_json(port,ROUTE+"?item_id="+ABSENT,404,cookie=cookie)
    expect_json(port,ROUTE+"/"+ABSENT+"/download",404,cookie=cookie)
    if phase=="before":
        listing("active",0); listing("archived",0)
        data=payload(item,FIXTURES[0])
        mutate(ROUTE,data,401,authorized=False)
        mutate(ROUTE,{**data,"confirm":False},422)
        mutate(ROUTE,{**data,"sha256":"0"*64},422)
        mutate(ROUTE,{**data,"item_id":ABSENT},404)
        initial=mutate(ROUTE,data)
        verify(initial,FIXTURES[0],"active",0)
        mutate(ROUTE,data,409)
        path=ROUTE+"/"+initial["id"]
        mutate(path+"/archive",{"expected_revision":1,"confirm":True},409)
        archived=mutate(path+"/archive",{"expected_revision":0,"confirm":True})
        verify(archived,FIXTURES[0],"archived",1)
        expect_json(port,path+"/download",404,cookie=cookie)
        mutate(path+"/restore",{"expected_revision":0,"confirm":True},409)
        restored=mutate(path+"/restore",{"expected_revision":1,"confirm":True})
        verify(restored,FIXTURES[0],"active",2)
        require(restored["id"]==initial["id"],"restore identity")
        binary=mutate(ROUTE,payload(item,FIXTURES[1]))
        verify(binary,FIXTURES[1],"active",0)
        download(binary,FIXTURES[1])
        archived=mutate(ROUTE+"/"+binary["id"]+"/archive",{"expected_revision":0,"confirm":True})
        verify(archived,FIXTURES[1],"archived",1)
    active=listing("active",1)[0]; archived=listing("archived",1)[0]
    verify(active,FIXTURES[0],"active",2); verify(archived,FIXTURES[1],"archived",1)
    require(active["id"]!=archived["id"],"two independent files")
    expect_json(port,ROUTE+"/"+active["id"]+"/download",401)
    active_bytes=download(active,FIXTURES[0])
    expect_json(port,ROUTE+"/"+archived["id"]+"/download",404,cookie=cookie)
    # Digest the unchanged archive metadata before altering a disposable restored
    # copy. The staged source remains untouched, and backup verifies archived BLOBs.
    digest=hashlib.sha256(json.dumps({"v3":previous,"active":active,"archived":archived,
                    "active_bytes":active_bytes},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    if phase=="restored":
        recovered=mutate(ROUTE+"/"+archived["id"]+"/restore",{"expected_revision":1,"confirm":True})
        verify(recovered,FIXTURES[1],"active",2)
        require(recovered["id"]==archived["id"],"restored archive identity")
        download(recovered,FIXTURES[1])
        print("K-01 v4 recovered archive exact PNG bytes after explicit restore: OK")
    expect_json(port,"/auth/session",200,method="DELETE",cookie=cookie)
    expect_json(port,ROUTE+"/capabilities",401,cookie=cookie)
    print(("K-01 v4 exact fixture digest: " if include_agent else "K-01 v4 exact memory-only fixture digest: ")+digest)
    print(f"K-01 v4 attachment loopback smoke ({phase}): OK")
    return digest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,required=True)
    parser.add_argument("--phase",choices=("before","after","restored"))
    parser.add_argument("--legacy",type=int,choices=(1,2,3))
    parser.add_argument("--memory-only",action="store_true",help="Read-only v4 memory digest independent of AGENT staging")
    args=parser.parse_args()
    if args.memory_only and args.phase!="after":
        parser.error("Memory-only digest requires after phase")
    if (args.phase is None)==(args.legacy is None):
        parser.error("Choose exactly one phase or legacy version")
    if args.legacy:
        refuse_old(args.port,args.legacy)
    else:
        smoke_v4(args.port,args.phase,include_agent=not args.memory_only)


if __name__=="__main__":
    main()
