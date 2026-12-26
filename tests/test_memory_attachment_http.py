"""Actual loopback HTTP, exclusively synthetic bytes and credentials."""
import base64
import hashlib
import http.client
import json
from pathlib import Path
import tempfile
import sqlite3
import struct
import zlib
import unittest
import urllib.parse
from http.cookies import SimpleCookie

from memory.attachments import AttachmentStore, create_attachment_staging
from memory.attachment_schema import MAX_ATTACHMENT_BYTES
from memory.folders import create_folder_staging
from memory.links import create_link_staging
from memory.sqlite_store import MemoryStore
from test_http_integration import env_for, local_api, request, TOKEN, PASSWORD


ROUTE = "/v2/memory/attachments"


def raw_post(port, path, body, *, auth=True, content_type="application/json",
             encoding=None, chunked=False):
    headers = {"Content-Type": content_type}
    if auth:
        headers["X-API-Key"] = TOKEN
    if encoding:
        headers["Content-Encoding"] = encoding
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
    try:
        connection.request("POST", path, body=body, headers=headers, encode_chunked=chunked)
        response = connection.getresponse()
        payload = response.read()
        return response.status, response.headers, json.loads(payload)
    finally:
        connection.close()


class AttachmentHttpTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.v1, self.v2, self.v3 = [self.root / f"v{i}.sqlite3" for i in range(1, 4)]
        self.path = self.root / "memory.sqlite3"
        m = MemoryStore(self.v1)
        m.create_profile("other", "Synthetic other")
        self.item = m.add_item("sergio", "fact", "Synthetic record", "A synthetic private record")
        self.other = m.add_item("other", "fact", "Synthetic other", "Other fixture")
        create_folder_staging(self.v1, self.v2)
        create_link_staging(self.v2, self.v3)
        create_attachment_staging(self.v3, self.path)
        self.contents = "Тест синтетического файла".encode()
        self.body = self.make_body(self.contents)

    def make_body(self, contents, **extra):
        return {"item_id": self.item, "filename": "Тест (1).txt", "media_type": "text/plain",
                "size": len(contents), "sha256": hashlib.sha256(contents).hexdigest(),
                "contents_base64": base64.b64encode(contents).decode(), "confirm": True, **extra}

    def post(self, port, body=None, **kwargs):
        return request(port, ROUTE, method="POST", body=body or self.body, **kwargs)

    def test_owner_auth_create_list_download_cas_real_cookie(self):
        store = AttachmentStore(self.path)
        foreign = store.create("other", self.other, "foreign.txt", "text/plain", b"secret synthetic", confirm=True)
        with local_api(env_for(self.root)) as port:
            self.assertEqual(request(port, ROUTE+"/capabilities", auth=False)[0], 401)
            self.assertEqual(request(port, ROUTE+"/capabilities")[2], {
                "enabled": True, "migration_required": False, "max_file_bytes": 2*1024*1024,
                "max_owner_bytes": 20*1024*1024, "max_owner_attachments": 200})
            code, headers, _ = request(port, "/auth/session", method="POST",
                                       body={"password": PASSWORD}, auth=False)
            self.assertEqual(code, 200)
            cookie = SimpleCookie()
            cookie.load(headers["Set-Cookie"])
            cookie_value = cookie["k01_session"].OutputString().split(";", 1)[0]
            self.assertEqual(self.post(port, auth=False)[0], 401)
            code, headers, meta = self.post(port, auth=False, cookie=cookie_value)
            self.assertEqual(code, 200)
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(meta["sha256"], self.body["sha256"])
            self.assertEqual(meta["size"], len(self.contents))
            self.assertEqual(meta["item_id"], self.item)
            self.assertNotIn("contents_base64", meta)
            self.assertEqual(self.post(port)[0], 409)
            self.assertEqual(self.post(port, {**self.body, "item_id": self.other})[0],404)
            self.assertEqual(request(port, ROUTE+"?item_id="+self.other)[0],404)
            self.assertEqual(request(port, ROUTE+"?item_id="+self.item, auth=False)[0],401)
            code, headers, page = request(port, ROUTE+"?item_id="+self.item)
            self.assertEqual((code, page["total"], page["items"]), (200, 1, [meta]))
            self.assertEqual(headers["Cache-Control"],"no-store")
            self.assertNotIn("contents", str(page))
            url = ROUTE+"/"+meta["id"]
            self.assertEqual(request(port, url+"/download", auth=False)[0],401)
            self.assertEqual(request(port, ROUTE+"/"+foreign["id"]+"/download")[0],404)
            self.assertEqual(request(port, ROUTE+"/"+foreign["id"]+"/archive",method="POST",
                                     body={"expected_revision":0,"confirm":True})[0],404)
            code, headers, data = request(port, url+"/download", auth=False, cookie=cookie_value)
            self.assertEqual((code,data),(200,self.contents))
            self.assertEqual(headers["Content-Type"],"application/octet-stream")
            self.assertEqual(headers["Content-Length"], str(len(self.contents)))
            self.assertEqual(headers["Cache-Control"],"no-store")
            self.assertEqual(headers["X-Content-Type-Options"],"nosniff")
            self.assertEqual(headers["X-Content-SHA256"],meta["sha256"])
            self.assertEqual(headers["Content-Disposition"],"attachment; filename=attachment; filename*=UTF-8''"+
                             urllib.parse.quote(self.body["filename"],safe=""))
            for status, body in [(422,{"expected_revision":0,"confirm":False}),
                                 (422,{"expected_revision":True,"confirm":True}),
                                 (422,{"expected_revision":0,"confirm":True,"owner":"other"}),
                                 (409,{"expected_revision":1,"confirm":True})]:
                self.assertEqual(request(port,url+"/archive",method="POST",body=body)[0],status)
            self.assertEqual(request(port,url+"/archive",method="POST",
                                     body={"expected_revision":0,"confirm":True})[2]["revision"],1)
            self.assertEqual(request(port,url+"/download")[0],404)
            self.assertEqual(request(port,ROUTE+"?item_id="+self.item+"&status=archived")[2]["total"],1)
            self.assertEqual(request(port,url+"/restore",method="POST",
                                     body={"expected_revision":0,"confirm":True})[0],409)
            self.assertEqual(request(port,url+"/restore",method="POST",
                                     body={"expected_revision":1,"confirm":True})[2]["revision"],2)
            self.assertEqual(request(port,url+"/download")[2],self.contents)
            MemoryStore(self.path).archive_item(self.item,changed_by="sergio")
            self.assertEqual(request(port,url+"/download")[0],404)
            self.assertEqual(request(port,ROUTE+"?item_id="+self.item)[0],404)
            self.assertEqual(request(port,url+"/archive",method="POST",
                                     body={"expected_revision":2,"confirm":True})[2]["revision"],3)
            self.assertEqual(request(port,url+"/restore",method="POST",
                                     body={"expected_revision":3,"confirm":True})[0],404)

    def test_invalid_uploads_are_bounded_strict_and_do_not_echo_data(self):
        with local_api(env_for(self.root)) as port:
            for body in (
                {**self.body,"confirm":"true"}, {**self.body,"confirm":False},
                {**self.body,"profile_id":"other"}, {**self.body,"size":True},
                {**self.body,"sha256":"0"*64}, {**self.body,"size":len(self.contents)+1},
                {**self.body,"filename":"../secret.txt"}, {**self.body,"filename":"test.pdf"},
                {**self.body,"media_type":"application/pdf"},
                {**self.body,"contents_base64":"data:text/plain;base64,"+self.body["contents_base64"]},
                {**self.body,"contents_base64":"!!!!!"},
                self.make_body(b"a", contents_base64="YR=="), # nonzero pad bits
                self.make_body(b"\xff"), self.make_body(b"%PDF-1.4\n",filename="test.pdf",media_type="application/pdf"),
            ):
                code, headers, error = self.post(port,body)
                self.assertEqual(code,422,repr(error))
                self.assertEqual(headers["Cache-Control"],"no-store")
                self.assertNotIn(self.body["contents_base64"],str(error))
                self.assertNotIn("secret.txt",str(error))
            raw = json.dumps(self.body, ensure_ascii=False).encode()
            self.assertEqual(raw_post(port,ROUTE,b'{"confirm":false,'+raw[1:])[0],422)
            self.assertEqual(raw_post(port,ROUTE,raw,content_type="text/plain")[0],415)
            self.assertEqual(raw_post(port,ROUTE,raw,encoding="gzip")[0],415)
            self.assertEqual(raw_post(port,ROUTE,b"\xff")[0],422)
            self.assertEqual(request(port,ROUTE+"?item_id="+self.item+"&limit=21")[0],422)
            self.assertEqual(request(port,ROUTE+"?item_id="+self.item)[2]["total"],0)

    def test_actual_size_limit_and_stream_bound_even_without_content_length(self):
        # Use a full-size synthetic text fixture and a real chunked oversized body.
        with local_api(env_for(self.root)) as port:
            body = self.make_body(b"x"*MAX_ATTACHMENT_BYTES,filename="limit.txt")
            code, _, meta = self.post(port,body)
            self.assertEqual(code,200)
            self.assertEqual(meta["size"],MAX_ATTACHMENT_BYTES)
            self.assertEqual(len(request(port,ROUTE+"/"+meta["id"]+"/download")[2]),MAX_ATTACHMENT_BYTES)
            self.assertEqual(self.post(port,self.make_body(b"x"*(MAX_ATTACHMENT_BYTES+1)))[0],422)
            # Force stream limit to act: no Content-Length, multiple actual chunks.
            oversized = b"x"*(4*((MAX_ATTACHMENT_BYTES+2)//3)+4097)
            self.assertEqual(raw_post(port,ROUTE,oversized,auth=False)[0],401)
            self.assertEqual(raw_post(port,ROUTE,oversized)[0],413)
            chunks = (oversized[i:i+65536] for i in range(0,len(oversized),65536))
            self.assertEqual(raw_post(port,ROUTE,chunks,chunked=True)[0],413)
            self.assertEqual(request(port,ROUTE+"?item_id="+self.item)[2]["total"],1)

    def test_v1_v2_v3_capability_refuses_without_migration(self):
        for version, path in enumerate((self.v1,self.v2,self.v3),1):
            root = self.root / f"http-{version}"
            root.mkdir()
            destination = root/"memory.sqlite3"
            MemoryStore(path).backup_to(destination)
            with local_api(env_for(root)) as port:
                self.assertEqual(request(port,ROUTE+"/capabilities",auth=False)[0],401)
                result = request(port,ROUTE+"/capabilities")[2]
                self.assertEqual((result["enabled"],result["migration_required"]),(False,True))
                self.assertEqual(self.post(port)[0],503)
                self.assertEqual(request(port,ROUTE+"?item_id="+self.item)[0],503)
                self.assertEqual(request(port,ROUTE+"/00000000-0000-0000-0000-000000000000/download")[0],503)
            self.assertEqual(MemoryStore.verify_backup(destination)["schema_version"],version)

    def test_upload_slots_fail_closed_and_release_after_error(self):
        # Exercise the actual HTTP concurrency guard under a synthetic held slot.
        setup = "import backend.main as m\nm._attachment_upload_slots.acquire(); m._attachment_upload_slots.acquire()"
        with local_api(env_for(self.root),setup_code=setup) as port:
            self.assertEqual(self.post(port)[0],429)
            self.assertEqual(self.post(port,auth=False)[0],401)
        with local_api(env_for(self.root)) as port:
            self.assertEqual(self.post(port,{**self.body,"confirm":False})[0],422)
            self.assertEqual(self.post(port)[0],200)


    def test_exact_binary_png_and_pdf_envelope_round_trip(self):
        def chunk(name, data):
            return struct.pack(">I", len(data)) + name + data + struct.pack(">I",zlib.crc32(name+data))
        # A generated 1x1 RGBA PNG, not a user photograph.
        png = (b"\x89PNG\r\n\x1a\n"
               + chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,6,0,0,0))
               + chunk(b"IDAT",zlib.compress(b"\x00\x01\x02\x03\xff"))
               + chunk(b"IEND",b""))
        pdf = b"%PDF-1.4\nSynthetic envelope only\n%%EOF\n"
        with local_api(env_for(self.root)) as port:
            for name, kind, contents in (("Схема.png","image/png",png),
                                         ("Синтетика.pdf","application/pdf",pdf)):
                code, _, meta = self.post(port,self.make_body(contents,filename=name,media_type=kind))
                self.assertEqual(code,200)
                code, headers, body = request(port,ROUTE+"/"+meta["id"]+"/download")
                self.assertEqual((code,body),(200,contents))
                self.assertEqual(headers["Content-Type"],"application/octet-stream")
                self.assertEqual(headers["X-Content-SHA256"],hashlib.sha256(contents).hexdigest())
            self.assertEqual(request(port,ROUTE+"?item_id="+self.item)[2]["total"],2)

    def test_http_quota_archive_and_corrupt_download_refused(self):
        setup = "import memory.attachments as a; a.MAX_OWNER_BYTES=20; a.MAX_OWNER_ATTACHMENTS=2"
        with local_api(env_for(self.root),setup_code=setup) as port:
            a = self.post(port,self.make_body(b"1234567890"))[2]
            b = self.post(port,self.make_body(b"9876543210"))[2]
            self.assertEqual(self.post(port,self.make_body(b"x"))[0],409)
            self.assertEqual(request(port,ROUTE+"/"+a["id"]+"/archive",method="POST",
                                     body={"expected_revision":0,"confirm":True})[0],200)
            self.assertEqual(self.post(port,self.make_body(b"x"))[0],409)
            with sqlite3.connect(self.path) as c:
                c.execute("UPDATE memory_attachments SET contents=zeroblob(size) WHERE id=?",(b["id"],))
            code, headers, error = request(port,ROUTE+"/"+b["id"]+"/download")
            self.assertEqual(code,503)
            self.assertEqual(headers["Cache-Control"],"no-store")
            self.assertNotIn("Content-Disposition",headers)

    def test_stream_deadline_and_slot_release(self):
        setup = "import backend.main as m; m.ATTACHMENT_UPLOAD_TIMEOUT_SECONDS=0.15"
        with local_api(env_for(self.root),setup_code=setup) as port:
            conn = http.client.HTTPConnection("127.0.0.1",port,timeout=5)
            try:
                conn.putrequest("POST",ROUTE)
                conn.putheader("Content-Type","application/json")
                conn.putheader("X-API-Key",TOKEN)
                conn.putheader("Content-Length","100")
                conn.endheaders()
                conn.send(b"{")
                response = conn.getresponse()
                self.assertEqual(response.status,408)
                self.assertEqual(response.headers["Cache-Control"],"no-store")
                response.read()
            finally:
                conn.close()
            self.assertEqual(self.post(port)[0],200)


if __name__ == "__main__":
    unittest.main()
