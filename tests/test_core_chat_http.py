"""Actual loopback HTTP request integrity; no external model network."""
import http.client
import json
from pathlib import Path
import tempfile
import unittest

from backend.main import MAX_CHAT_BODY_BYTES
from test_http_integration import env_for,local_api,request,TOKEN
from test_memory_attachment_http import raw_post


class CoreChatHttpTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)

    def test_unauthorized_before_stream_and_strict_bounded_body(self):
        # Model is intentionally disabled; valid messages reach the normal 503,
        # invalid messages are rejected before any model/config/storage call.
        marker="synthetic-private-chat-marker"
        with local_api(env_for(self.root)) as port:
            huge=b"x"*(MAX_CHAT_BODY_BYTES+1)
            for auth,want in ((False,401),(True,413)):
                for body,chunked in ((huge,False),([huge[:32768],huge[32768:]],True)):
                    code,h,result=raw_post(port,"/chat",body,auth=auth,chunked=chunked)
                    self.assertEqual((code,h["Cache-Control"]),(want,"no-store"))
            cases=[
                (b'{"message":"'+marker.encode()+b'","message":"duplicate"}',"application/json",None,422),
                (b'{"message":"\xff"}',"application/json",None,422),
                (b'{"message":"\\ud800"}',"application/json",None,422),
                (b'{"message":NaN}',"application/json",None,422),
                (b'['*2000,"application/json",None,422),
                (b'{"message":"x"}',"text/plain",None,415),
                (b'{"message":"x"}',"application/json","gzip",415),
            ]
            for payload,ctype,encoding,expected in cases:
                code,h,result=raw_post(port,"/chat",payload,content_type=ctype,encoding=encoding)
                self.assertEqual((code,h["Cache-Control"]),(expected,"no-store"))
                self.assertNotIn(marker,str(result))
            invalid=[
                {"message":marker,"owner":"other"},
                {"message":marker,"history":[{"role":"system","content":marker}]},
                {"message":marker,"history":[{"role":"user","content":marker,"extra":True}]},
                {"message":marker,"history":[{"role":"user","content":marker}]*21},
                {"message":marker,"history":[{"role":"assistant","content":"я"*10000}]*3},
                {"message":1},{"message":""},{"message":marker,"history":"not list"},
            ]
            for body in invalid:
                code,h,result=request(port,"/chat",method="POST",body=body)
                self.assertEqual((code,h["Cache-Control"]),(422,"no-store"))
                self.assertNotIn(marker,str(result))
            self.assertEqual(request(port,"/chat",method="POST",body={"message":"fixture"})[0],503)
        self.assertFalse((self.root/"memory.sqlite3").exists())

    def test_incomplete_stream_times_out_without_processing(self):
        with local_api(env_for(self.root),setup_code="import backend.main as m; m.CHAT_BODY_TIMEOUT_SECONDS=0.15") as port:
            conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
            try:
                conn.putrequest("POST","/chat")
                conn.putheader("Content-Type","application/json")
                conn.putheader("Content-Length","100")
                conn.putheader("X-API-Key",TOKEN)
                conn.endheaders()
                conn.send(b"{")
                response=conn.getresponse()
                self.assertEqual((response.status,response.headers["Cache-Control"]),(408,"no-store"))
                response.read()
            finally:
                conn.close()
            self.assertEqual(request(port,"/chat",method="POST",body={"message":"fixture"})[0],503)

    def test_generic_remote_disabled_actual_health_and_request(self):
        # Even with a synthetic credential and URL, no transport may run.
        with local_api(env_for(self.root,AI_API_KEY="fixture",AI_MODEL="fixture",
                                AI_BASE_URL="https://synthetic.invalid/v1",AI_OPENAI_ALLOW_REMOTE="true")) as port:
            self.assertFalse(request(port,"/health",auth=False)[2]["ai_configured"])
            self.assertEqual(request(port,"/chat",method="POST",body={"message":"fixture"})[0],503)
        self.assertFalse((self.root/"memory.sqlite3").exists())
