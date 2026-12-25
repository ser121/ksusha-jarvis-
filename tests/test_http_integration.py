"""Loopback-only integration tests of the real HTTP app and synthetic model.

No production data, credentials, provider service, SSH or payment is used.
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import concurrent.futures
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

from memory.sqlite_store import MemoryStore


TOKEN = "fixture-owner-token"
PASSWORD = "fixture-owner-password"
REPO_ROOT = Path(__file__).resolve().parents[1]
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def env_for(root, **extra):
    return {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(root),
        "MEMORY_DB_PATH": str(root / "memory.sqlite3"),
        "MEMORY_LEGACY_JSON_PATH": str(root / "data.json"),
        "AGENT_DB_PATH": str(root / "agent.sqlite3"),
        "SESSION_DB_PATH": str(root / "sessions.sqlite3"),
        "APP_API_TOKEN": TOKEN,
        "K01_LOGIN_PASSWORD": PASSWORD,
        "APP_SESSION_SECRET": "fixture-signing-key-not-for-production-1234567",
        **extra,
    }


def request(port, route, *, method="GET", body=None, auth=True, cookie=None):
    headers = {"Accept":"application/json"}
    if auth:
        headers["X-API-Key"] = TOKEN
    if cookie:
        headers["Cookie"] = cookie
    raw = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(f"http://127.0.0.1:{port}{route}", method=method, headers=headers, data=raw)
    try:
        response = OPENER.open(req, timeout=5)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        payload = response.read()
        if response.headers.get("Content-Type","").startswith("application/json"):
            payload = json.loads(payload)
        return response.status, response.headers, payload


@contextmanager
def local_api(environment, access_log=None, setup_code=None):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0)); port = sock.getsockname()[1]
    command = [sys.executable, "-m", "uvicorn", "backend.main:app", "--host","127.0.0.1", "--port", str(port)]
    if setup_code is not None:
        command = [sys.executable, "-c", setup_code + "\nimport sys, uvicorn\nuvicorn.run('backend.main:app', host='127.0.0.1', port=int(sys.argv[1]))", str(port)]
    process = subprocess.Popen(
        command,
        cwd=REPO_ROOT, env=environment, stdout=access_log if access_log is not None else subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(60):
            if process.poll() is not None:
                raise RuntimeError("Isolated API process stopped unexpectedly")
            try:
                status, _, _ = request(port, "/health", auth=False)
                if status == 200:
                    break
            except OSError:
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError("Isolated API did not become ready")
        yield port
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait(timeout=5)


class FakeModelHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.payloads.append(json.loads(body))
        code, result = self.server.reply
        self.send_response(code)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(json.dumps(result,ensure_ascii=False).encode("utf-8"))


class RealHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name)
        store = MemoryStore(cls.root / "memory.sqlite3")
        store.create_profile("test_other", "Synthetic other")
        cls.current = store.add_item("sergio", "fact", "Проект метка", "owner-marker")
        store.add_item("test_other", "fact", "Проект метка", "other-marker")
        archived = store.add_item("sergio", "fact", "Проект метка", "archived-marker")
        store.archive_item(archived, changed_by="sergio")
        store.add_item("sergio", "fact", "Проект устарел", "expired-marker", valid_until="2000-01-01T00:00:00Z")

        cls.model = ThreadingHTTPServer(("127.0.0.1",0), FakeModelHandler)
        cls.model.payloads = []
        cls.model.reply = (200, {"choices":[{"message":{"content":"synthetic model answer"}}]})
        worker = threading.Thread(target=cls.model.serve_forever, daemon=True); worker.start()
        cls.addClassCleanup(cls.model.server_close)
        cls.addClassCleanup(worker.join, 5)
        cls.addClassCleanup(cls.model.shutdown)
        cls.api = local_api(env_for(cls.root, AI_API_KEY="fixture-model-key",
                                  AI_BASE_URL=f"http://127.0.0.1:{cls.model.server_port}/v1", AI_MODEL="fixture-model"))
        cls.port = cls.api.__enter__()
        cls.addClassCleanup(cls.api.__exit__, None, None, None)

    def setUp(self):
        self.model.payloads.clear()
        self.model.reply = (200, {"choices":[{"message":{"content":"synthetic model answer"}}]})

    def test_all_private_route_families_require_auth_and_no_store(self):
        cases = [
            ("GET","/auth/session",None), ("GET","/memory",None), ("GET","/v2/memory",None),
            ("GET","/v2/memory/search?q=fixture",None), ("GET","/v2/memory/search/ranked?q=fixture",None), ("GET","/agent/tools",None),
            ("GET","/agent/tasks",None), ("GET","/voice/capabilities",None),
            ("POST","/v2/memory/search/ranked",{"q":"fixture"}),
            ("POST","/chat",{"message":"fixture"}),
            ("POST","/agent/tasks",{"tool":"clock.now","arguments":{}}),
            ("POST","/agent/tasks/run-one",None), ("DELETE","/agent/tasks/missing",None),
            ("POST","/agent/tasks/missing/resolve-interrupted",{"expected_started_at":"fixture","confirm_worker_stopped":True}),
        ]
        for method, route, body in cases:
            with self.subTest(method=method,route=route):
                status, headers, _ = request(self.port,route,method=method,body=body,auth=False)
                self.assertEqual(status,401)
                self.assertEqual(headers.get("Cache-Control"),"no-store")
        self.assertEqual(self.model.payloads, [])

    def test_session_cookie_roundtrip_and_logout(self):
        status, headers, data = request(self.port,"/auth/session",method="POST",
                                         body={"password":PASSWORD},auth=False)
        self.assertEqual(status,200)
        self.assertEqual(data["status"],"authenticated")
        self.assertEqual(headers.get("Cache-Control"),"no-store")
        cookies = SimpleCookie(); cookies.load(headers["Set-Cookie"])
        cookie = cookies["k01_session"]
        self.assertTrue(cookie["secure"] and cookie["httponly"])
        self.assertEqual(cookie["samesite"].lower(),"strict")
        pair = f"{cookie.key}={cookie.value}"
        status, _, _ = request(self.port,"/memory",auth=False,cookie=pair)
        self.assertEqual(status,200)
        status, headers, _ = request(self.port,"/auth/session",method="DELETE",auth=False,cookie=pair)
        self.assertEqual(status,200)
        self.assertIn("max-age=0",headers["Set-Cookie"].lower())
        self.assertEqual(request(self.port,"/memory",auth=False,cookie=pair)[0],401)
        self.assertEqual(request(self.port,"/memory",auth=False)[0],401)

    def test_memory_search_and_chat_context_exclude_other_profiles_and_stale_items(self):
        query = urllib.parse.urlencode({"q":"метка"})
        status, headers, items = request(self.port,"/v2/memory/search?"+query)
        self.assertEqual(status,200)
        self.assertEqual(headers.get("Cache-Control"),"no-store")
        self.assertEqual([item["id"] for item in items],[self.current])
        status, headers, ranked = request(self.port,"/v2/memory/search/ranked?"+query)
        self.assertEqual(status,200)
        self.assertEqual(headers.get("Cache-Control"),"no-store")
        self.assertEqual([item["id"] for item in ranked["items"]],[self.current])
        self.assertIn(ranked["engine"],("fts5","unicode-fallback"))
        status, headers, result = request(self.port,"/chat",method="POST",body={"message":"Проект"})
        self.assertEqual(status,200)
        self.assertEqual(result["answer"],"synthetic model answer")
        self.assertEqual(headers.get("Cache-Control"),"no-store")
        model_request = json.dumps(self.model.payloads,ensure_ascii=False)
        self.assertIn("owner-marker", model_request)
        for excluded in ("other-marker","archived-marker","expired-marker"):
            self.assertNotIn(excluded,model_request)

    def test_private_post_ranked_search_matches_get_and_cookie_authorization(self):
        path = "/v2/memory/search/ranked"
        for query, limit in (("метка", 20), ("", 1), ("!!!", 100), ("Про", 1)):
            with self.subTest(query=query,limit=limit):
                get = request(self.port,path+"?"+urllib.parse.urlencode({"q":query,"limit":limit}))
                post = request(self.port,path,method="POST",body={"q":query,"limit":limit})
                self.assertEqual((get[0],post[0]),(200,200))
                self.assertEqual(post[1].get("Cache-Control"),"no-store")
                self.assertEqual(get[2],post[2])
        _, headers, _ = request(self.port,"/auth/session",method="POST",auth=False,body={"password":PASSWORD})
        cookies = SimpleCookie(); cookies.load(headers["Set-Cookie"])
        cookie = "k01_session="+cookies["k01_session"].value
        query = {"q":"метка"}
        status, headers, result = request(self.port,path,method="POST",body=query,auth=False,cookie=cookie)
        self.assertEqual(status,200)
        self.assertEqual(headers.get("Cache-Control"),"no-store")
        self.assertEqual([x["id"] for x in result["items"]],[self.current])
        self.assertEqual(request(self.port,"/auth/session",method="DELETE",auth=False,cookie=cookie)[0],200)
        self.assertEqual(request(self.port,path,method="POST",auth=False,cookie=cookie,body=query)[0],401)
        self.assertEqual(self.model.payloads,[])

    def test_private_post_ranked_search_validation_does_not_echo_input(self):
        path = "/v2/memory/search/ranked"
        marker = "synthetic-private-marker"
        for body in ({"q":marker*20}, {"q":marker,"limit":0}, {"q":marker,"limit":101},
                     {"q":marker,"limit":True}, {"q":marker,"limit":"20"},
                     {"q":marker,"profile_id":"test_other"}, {"q":[marker]},
                     {"limit":20}, {"q":marker+" "+" ".join(str(i) for i in range(13))},
                     {"q":"a"*65}):
            with self.subTest(body=body):
                status, headers, result = request(self.port,path,method="POST",body=body)
                self.assertEqual(status,422)
                self.assertEqual(headers.get("Cache-Control"),"no-store")
                self.assertNotIn(marker,json.dumps(result))
        self.assertEqual(request(self.port,path,method="POST",body={"q":"x"*10000})[0],413)
        self.assertEqual(request(self.port,path,method="POST",body={"q":"x"*10000},auth=False)[0],401)
        for raw, content_type, expected in ((b'{"q":"synthetic-private-marker"', "application/json", 422),
                (marker.encode(), "text/plain", 415), (b'{}', "application/json", 422)):
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=raw, method="POST",
                                         headers={"Content-Type":content_type,"X-API-Key":TOKEN})
            with self.assertRaises(urllib.error.HTTPError) as caught:
                OPENER.open(req,timeout=5)
            with caught.exception as response:
                self.assertEqual(response.code,expected)
                self.assertEqual(response.headers.get("Cache-Control"),"no-store")
                self.assertNotIn(marker,response.read().decode())

    def test_private_post_ranked_search_bounds_chunked_request_without_content_length(self):
        from http.client import HTTPConnection
        connection = HTTPConnection("127.0.0.1",self.port,timeout=5)
        try:
            path = "/v2/memory/search/ranked"
            chunks = iter((b'{"q":"',b'x'*4096,b'x'*4096,b'x'*4096,b'"}'))
            connection.request("POST",path,body=chunks,encode_chunked=True,
                               headers={"Content-Type":"application/json","X-API-Key":TOKEN})
            response = connection.getresponse()
            self.assertEqual(response.status,413)
            self.assertEqual(response.getheader("Cache-Control"),"no-store")
            self.assertEqual(json.loads(response.read()),{"detail":"Ranked search request too large"})
        finally:
            connection.close()

    def test_provider_http_failure_does_not_expose_provider_body(self):
        self.model.reply = (500, {"error":"synthetic private provider detail"})
        status, _, body = request(self.port,"/chat",method="POST",body={"message":"fixture"})
        self.assertEqual(status,502)
        self.assertEqual(body["detail"],"AI provider returned HTTP 500")
        self.assertNotIn("private provider",json.dumps(body))

    def test_owner_agent_queue_has_no_unknown_tools_and_supports_cancel(self):
        status,_,_ = request(self.port,"/agent/tasks",method="POST",body={"tool":"shell","arguments":{}})
        self.assertEqual(status,422)
        when = (datetime.now(timezone.utc)+timedelta(days=1)).isoformat()
        status,_,task = request(self.port,"/agent/tasks",method="POST",body={"tool":"clock.now","arguments":{},"due_at":when})
        self.assertEqual(status,200)
        status,_,idle = request(self.port,"/agent/tasks/run-one",method="POST")
        self.assertEqual(idle,{"status":"idle"})
        status,_,cancelled = request(self.port,f"/agent/tasks/{task['id']}",method="DELETE")
        self.assertEqual((status,cancelled["status"]),(200,"cancelled"))
        self.assertEqual(request(self.port,f"/agent/tasks/{task['id']}",method="DELETE")[0],409)
        status,_,created = request(self.port,"/agent/tasks",method="POST",body={"tool":"clock.now","arguments":{}})
        self.assertEqual(status,200)
        _,_,finished = request(self.port,"/agent/tasks/run-one",method="POST")
        self.assertEqual((finished["id"],finished["status"]),(created["id"],"succeeded"))

    def test_voice_is_disabled_and_static_app_files_are_available(self):
        status,_,capabilities = request(self.port,"/voice/capabilities")
        self.assertEqual(status,200)
        self.assertFalse(capabilities["transcription"])
        self.assertFalse(capabilities["synthesis"])
        self.assertFalse(capabilities["speaker_verification"])
        self.assertFalse(capabilities["continuous_listening"])
        self.assertEqual(request(self.port,"/voice/transcribe",method="POST",body={})[0],422)
        status,_,html = request(self.port,"/app/",auth=False)
        self.assertEqual(status,200)
        for marker in (b"voiceStart",b"speakerNotice",b"realFoldersOpen",b"linksOpen",b"linksConfirm",b"reminderPanel",b"avatarGlbCanvas",b"agentTaskList",b"memoryRefresh",b"reviewOpen",b"reviewItems",b"textStatsInput",b"ui-state.js"):
            self.assertIn(marker,html)
        for name in ("app.js","ui-state.js","voice-recorder.js","voice-pcm.js", "voice-turn-preview.js","voice-output.js", "voice-local-speech.js","memory-edit.js", "memory-manual-draft.js", "memory-links.js","memory-attachments.js","avatar-stage.js","avatar-fixture.js","avatar-glb.js", "avatar-skin.js", "avatar-skin-fixture.js", "avatar-morph.js", "avatar-morph-fixture.js","neural-map.js","neural-volume.js","folder-browser.js", "folder-graph.js","reminder-ui.js","agent-controls.js","agent-status.js","agent-notifications.js", "plan-preview.js", "plan-runtime-ui.js", "core-readiness-ui.js", "platform-auth-ui.js","text-stats.js", "project-draft-ui.js","sw.js","styles.css"):
            status,_,content = request(self.port,"/app/"+name,auth=False)
            self.assertEqual(status,200)
            self.assertGreater(len(content),0)


class RecoveryAndReleaseBoundaryTests(unittest.TestCase):
    def test_configured_legacy_json_blocks_http_until_explicit_fixture_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            legacy = root / "data.json"
            original = b'{"legacy":"synthetic"}'
            legacy.write_bytes(original)
            env = env_for(root)
            with local_api(env) as port:
                self.assertEqual(request(port,"/memory")[0],503)
            result = subprocess.run(
                [sys.executable,"-m","memory.migrate_legacy","--apply","--backup",str(root/"backup.sqlite3")],
                cwd=REPO_ROOT,env=env,capture_output=True,text=True,timeout=10,
            )
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(legacy.read_bytes(),original)
            self.assertTrue(MemoryStore.verify_backup(root/"backup.sqlite3")["ok"])
            with local_api(env) as port:
                status,_,body = request(port,"/memory")
                self.assertEqual((status,body),(200,{"legacy":"synthetic"}))

    def test_interrupted_agent_http_requires_explicit_owner_and_preserves_terminal_state(self):
        from agent.tasks import TaskStore
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = TaskStore(root / "agent.sqlite3")
            before = datetime.now(timezone.utc) - timedelta(hours=2)
            store.schedule("clock.now", {}, before)
            claimed = store.claim_due(now=before)
            path = f"/agent/tasks/{claimed['id']}/resolve-interrupted"
            body = {"expected_started_at": claimed["started_at"], "confirm_worker_stopped": True}
            with local_api(env_for(root)) as port:
                self.assertEqual(request(port,path,method="POST",body=body,auth=False)[0],401)
                self.assertEqual(request(port,path,method="POST",body={**body,"confirm_worker_stopped":False})[0],422)
                self.assertEqual(request(port,path,method="POST",body={**body,"confirm_worker_stopped":"true"})[0],422)
                self.assertEqual(request(port,path,method="POST",body={**body,"expected_started_at":"invalid"})[0],409)
                self.assertEqual(store.get(claimed["id"])["status"],"running")
                status, headers, result = request(port,path,method="POST",body=body)
                self.assertEqual(status,200)
                self.assertEqual(headers.get("Cache-Control"),"no-store")
                self.assertEqual(result["status"],"failed")
                self.assertEqual(result["error_code"],"owner_marked_interrupted")
                self.assertEqual(request(port,path,method="POST",body=body)[0],409)
                self.assertEqual(request(port,"/agent/tasks/missing/resolve-interrupted",method="POST",body=body)[0],404)
                self.assertEqual(request(port,"/agent/tasks/run-one",method="POST")[2],{"status":"idle"})
                self.assertEqual(store.finish(claimed["id"],result={"utc":"fixture"}),result)

    def test_private_post_ranked_query_is_absent_from_default_access_log(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / "synthetic-access.log"
            marker = "synthetic-private-query-marker"
            with log.open("wb") as stream:
                with local_api(env_for(root),access_log=stream) as port:
                    path = "/v2/memory/search/ranked"
                    self.assertEqual(request(port,path,method="POST",body={"q":marker})[0],200)
                    self.assertEqual(request(port,path,method="POST",body={"q":marker*20})[0],422)
                    self.assertEqual(request(port,path,method="POST",body={"q":marker},auth=False)[0],401)
            logged = log.read_text()
            self.assertIn("POST /v2/memory/search/ranked HTTP/1.1",logged)
            self.assertNotIn(marker,logged)
            self.assertNotIn("ranked?",logged)

    def test_ranked_get_and_post_share_process_capacity_over_loopback(self):
        # A synthetic worker gate holds exactly two expensive searches in the
        # test subprocess. No production debug route or delay is introduced.
        setup = """
import os, time
from pathlib import Path
from memory.sqlite_store import MemoryStore
root = Path(os.environ["HOME"])
original = MemoryStore.ranked_search_items
def hold(self, profile, query, **kwargs):
    if query in ("fixtureget", "fixturepost"):
        (root / query).touch()
        deadline = time.monotonic() + 8
        while not (root / "release").exists():
            if time.monotonic() > deadline:
                raise RuntimeError("fixture timeout")
            time.sleep(0.01)
    return original(self, profile, query, **kwargs)
MemoryStore.ranked_search_items = hold
"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            memory = MemoryStore(root / "memory.sqlite3")
            memory.add_item("sergio","fact","fixtureget fixturepost","synthetic")
            with local_api(env_for(root), setup_code=setup) as port:
                path = "/v2/memory/search/ranked"
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                    get = pool.submit(request,port,path+"?q=fixtureget")
                    post = pool.submit(request,port,path,method="POST",body={"q":"fixturepost"})
                    try:
                        deadline = time.monotonic()+3
                        while not ((root/"fixtureget").exists() and (root/"fixturepost").exists()):
                            if time.monotonic()>deadline:
                                self.fail("Both ranked calls did not occupy capacity")
                            time.sleep(0.01)
                        for method, route, body in (("GET",path+"?q=fixture",None),("POST",path,{"q":"fixture"})):
                            status,headers,data=request(port,route,method=method,body=body)
                            self.assertEqual(status,503)
                            self.assertEqual(headers.get("Retry-After"),"2")
                            self.assertEqual(headers.get("Cache-Control"),"no-store")
                            self.assertEqual(data,{"detail":"Ranked search temporarily busy"})
                        self.assertEqual(request(port,path,method="POST",body={"q":"secret"},auth=False)[0],401)
                        self.assertEqual(request(port,"/health",auth=False)[0],200)
                    finally:
                        (root/"release").touch()
                    for future in (get,post):
                        status,_,data=future.result(timeout=5)
                        self.assertEqual(status,200)
                        self.assertEqual(len(data["items"]),1)
                self.assertEqual(request(port,path,method="POST",body={"q":"fixture"})[0],200)

    def test_ranked_wire_response_size_is_bounded_for_get_and_post(self):
        from memory.ranked_search import MAX_RANKED_RESPONSE_BYTES, ranked_json_bytes
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            memory=MemoryStore(root/"memory.sqlite3")
            omitted=memory.add_item("sergio","fact","ответ","fixture",
                                    metadata={"blob":"x"*(MAX_RANKED_RESPONSE_BYTES+100)})
            for index in range(5):
                memory.add_item("sergio","fact",f"ответ {index}","fixture",
                                metadata={"blob":"🧪\"\\\n"*10000})
            with local_api(env_for(root)) as port:
                path="/v2/memory/search/ranked"
                bodies=[]
                for method, route, body in (("GET",path+"?"+urllib.parse.urlencode({"q":"ответ","limit":100}),None),
                                              ("POST",path,{"q":"ответ","limit":100})):
                    req=urllib.request.Request(f"http://127.0.0.1:{port}{route}", method=method,
                        data=None if body is None else json.dumps(body).encode("utf-8"),
                        headers={"X-API-Key":TOKEN,"Content-Type":"application/json"})
                    with OPENER.open(req,timeout=5) as response:
                        raw=response.read()
                        self.assertEqual(len(raw),int(response.headers["Content-Length"]))
                        self.assertLessEqual(len(raw),MAX_RANKED_RESPONSE_BYTES)
                        self.assertEqual(response.headers.get("Cache-Control"),"no-store")
                        result=json.loads(raw)
                        self.assertEqual(raw,ranked_json_bytes(result))
                        self.assertTrue(result["response_truncated"])
                        self.assertFalse(result["corpus_truncated"])
                        self.assertNotIn(omitted,[x["id"] for x in result["items"]])
                        self.assertGreater(len(result["items"]),0)
                        bodies.append(raw)
                self.assertEqual(*bodies)

    def test_suggestion_owner_decision_review_and_safe_payloads_over_http(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            memory=MemoryStore(root/"memory.sqlite3")
            memory.create_profile("other","Synthetic")
            foreign=memory.create_suggestion("other","fact","Other","fixture")
            own=memory.create_suggestion("sergio","fact","Fixture","synthetic")
            with local_api(env_for(root)) as port:
                base="/v2/memory/suggestions"
                review=base+"/review"
                decision=base+"/"+own+"/decision"
                self.assertEqual(request(port,review,auth=False)[0],401)
                self.assertEqual(request(port,decision,method="POST",body={"approve":True},auth=False)[0],401)
                status,headers,data=request(port,review)
                self.assertEqual(status,200)
                self.assertEqual(headers.get("Cache-Control"),"no-store")
                self.assertEqual([x["id"] for x in data["items"]],[own])
                self.assertEqual(data["total_pending"],1)
                self.assertEqual(request(port,review+"?limit=21")[0],422)
                for approve in (True,False):
                    self.assertEqual(request(port,base+"/"+foreign+"/decision",method="POST",body={"approve":approve})[0],404)
                for value in ("synthetic-private-marker","true",1,None):
                    status,headers,result=request(port,decision,method="POST",body={"approve":value})
                    self.assertEqual(status,422)
                    self.assertEqual(headers.get("Cache-Control"),"no-store")
                    self.assertNotIn("synthetic-private-marker",json.dumps(result))
                self.assertEqual(request(port,decision,method="POST",body={"approve":True,"profile_id":"other"})[0],422)
                self.assertEqual(request(port,decision,method="POST",body={"approve":True,"padding":"x"*1500})[0],413)
                self.assertEqual(request(port,base,method="POST",body={"item_type":"fact","title":"fixture","content":"x"*70000})[0],413)
                self.assertEqual(request(port,base,method="POST",body={"item_type":"fact","title":"fixture","content":"x"*17000})[0],422)
                self.assertEqual(request(port,base,method="POST",body={"item_type":"fact","title":"fixture","content":"x","profile_id":"other"})[0],422)
                status,headers,result=request(port,decision,method="POST",body={"approve":True})
                self.assertEqual(status,200)
                self.assertEqual(headers.get("Cache-Control"),"no-store")
                self.assertEqual(result["status"],"approved")
                self.assertEqual(request(port,decision,method="POST",body={"approve":False})[0],409)
                self.assertEqual(request(port,review)[2]["total_pending"],0)
                self.assertEqual(len(memory.list_items("sergio")),1)
                self.assertEqual(memory.list_items("other"),[])
                self.assertEqual(memory.list_suggestions("other")[0]["status"],"pending")

    def test_pwa_cookie_review_workflow_uses_explicit_decisions(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            memory=MemoryStore(root/"memory.sqlite3")
            accept=memory.create_suggestion("sergio","fact","Approve","synthetic")
            reject=memory.create_suggestion("sergio","fact","Reject","synthetic")
            self.assertEqual(memory.list_items("sergio"),[])
            with local_api(env_for(root)) as port:
                _,headers,_=request(port,"/auth/session",method="POST",body={"password":PASSWORD},auth=False)
                cookies=SimpleCookie(); cookies.load(headers["Set-Cookie"])
                cookie="k01_session="+cookies["k01_session"].value
                base="/v2/memory/suggestions"
                path=base+"/review?limit=20"
                status,headers,data=request(port,path,auth=False,cookie=cookie)
                self.assertEqual(status,200)
                self.assertEqual(headers.get("Cache-Control"),"no-store")
                self.assertEqual({x["id"] for x in data["items"]},{accept,reject})
                self.assertEqual(memory.list_items("sergio"),[])
                for item,approve,state in ((accept,True,"approved"),(reject,False,"rejected")):
                    status,headers,result=request(port,base+"/"+item+"/decision",method="POST",
                        body={"approve":approve},auth=False,cookie=cookie)
                    self.assertEqual((status,result["status"]),(200,state))
                    self.assertEqual(headers.get("Cache-Control"),"no-store")
                    self.assertEqual(request(port,base+"/"+item+"/decision",method="POST",body={"approve":approve},
                                             auth=False,cookie=cookie)[0],409)
                self.assertEqual(request(port,path,auth=False,cookie=cookie)[2]["total_pending"],0)
                self.assertEqual(len(request(port,"/v2/memory",auth=False,cookie=cookie)[2]),1)
                self.assertEqual(request(port,"/auth/session",method="DELETE",auth=False,cookie=cookie)[0],200)
                self.assertEqual(request(port,path,auth=False,cookie=cookie)[0],401)

    def test_candidate_packager_refuses_non_runner_environment(self):
        if os.name != "posix":
            self.skipTest("Release shell is for Linux runner")
        result = subprocess.run(["bash","scripts/prepare_candidate.sh"],cwd=REPO_ROOT,
                                env={"PATH":os.environ.get("PATH","")},capture_output=True,text=True,timeout=5)
        self.assertNotEqual(result.returncode,0)
        self.assertIn("GitHub-hosted runner",result.stderr)


class MemoryOwnerEditHttpTests(unittest.TestCase):
    def test_owner_edit_private_complete_and_conflict(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = MemoryStore(root / "memory.sqlite3")
            store.create_profile("other","Other")
            item = store.add_item("sergio","fact","Before",{"n":9007199254740993})
            foreign = store.add_item("other","fact","Foreign","private")
            archived = store.add_item("sergio","fact","Archived","old")
            store.archive_item(archived,changed_by="sergio")
            big = store.add_item("sergio","fact","Big","x"*70000)
            route = f"/v2/memory/items/{item}/edit"
            with local_api(env_for(root)) as port:
                edit = {"title":"After","content_json":"null","expected_revision":0}
                for method,body in (("GET",None),("PATCH",edit)):
                    code,headers,_ = request(port,route,method=method,body=body,auth=False)
                    self.assertEqual(code,401)
                    self.assertEqual(headers["Cache-Control"],"no-store")
                    for target,status in ((foreign,404),(archived,409),(big,409)):
                        code,headers,_ = request(port,f"/v2/memory/items/{target}/edit",method=method,body=body)
                        self.assertEqual(code,status)
                        self.assertEqual(headers["Cache-Control"],"no-store")
                code,headers,first = request(port,route)
                self.assertEqual(code,200)
                self.assertEqual(headers["Cache-Control"],"no-store")
                self.assertEqual(first["content_json"],'{"n":9007199254740993}')
                self.assertEqual(first["revision"],0)
                for bad,expected in (({**edit,"expected_revision":True},422),
                                     ({**edit,"profile_id":"other"},422),
                                     ({**edit,"content_json":'{"x":1,"x":2}'},422),
                                     ({**edit,"content_json":"x"*70000},413)):
                    code,headers,result = request(port,route,method="PATCH",body=bad)
                    self.assertEqual(code,expected)
                    self.assertEqual(headers["Cache-Control"],"no-store")
                    self.assertNotIn("other",json.dumps(result))
                code,headers,_ = request(port,"/auth/session",method="POST",body={"password":PASSWORD},auth=False)
                self.assertEqual(code,200)
                cookies=SimpleCookie(); cookies.load(headers["Set-Cookie"])
                cookie="k01_session="+cookies["k01_session"].value
                self.assertEqual(request(port,route,auth=False,cookie=cookie)[2],first)
                code,headers,result = request(port,route,method="PATCH",body=edit,auth=False,cookie=cookie)
                self.assertEqual(code,200)
                self.assertTrue(result["changed"])
                self.assertEqual(result["revision"],1)
                self.assertEqual(result["content_json"],"null")
                self.assertEqual(headers["Cache-Control"],"no-store")
                self.assertEqual(request(port,route,method="PATCH",body=edit)[0],409)
                code,_,result = request(port,route,method="PATCH",body={**edit,"expected_revision":1})
                self.assertEqual(code,200)
                self.assertFalse(result["changed"])
                self.assertEqual(store.get_editable_item(item,"sergio")["revision"],1)
                self.assertEqual(request(port,"/auth/session",method="DELETE",auth=False,cookie=cookie)[0],200)
                self.assertEqual(request(port,route,method="PATCH",body=edit,auth=False,cookie=cookie)[0],401)
                import http.client
                conn = http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                try:
                    for raw,expected in (([b'{"title":"secret-marker","title":"duplicate","content_json":"null","expected_revision":1}'],422),
                                         ([b"x"*4096 for _ in range(17)],413)):
                        conn.request("PATCH",route,body=iter(raw),encode_chunked=True,
                                     headers={"Content-Type":"application/json","X-API-Key":TOKEN})
                        reply = conn.getresponse()
                        self.assertEqual(reply.status,expected)
                        self.assertEqual(reply.getheader("Cache-Control"),"no-store")
                        self.assertNotIn(b"secret-marker",reply.read())
                finally:
                    conn.close()
                self.assertEqual(store.get_editable_item(item,"sergio")["revision"],1)


if __name__ == "__main__":
    unittest.main()
