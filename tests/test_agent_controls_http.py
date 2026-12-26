"""Actual loopback owner HTTP tests on disposable v0/v2/v3 queues."""
import concurrent.futures
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
import json
import http.client
from pathlib import Path
import sqlite3
import tempfile
import unittest
import uuid

from agent.queue_controls import stage_queue_controls,stage_queue_dependencies
from agent.tasks import TaskStore
from test_agent_controls import fingerprint
from test_http_integration import env_for,local_api,request,PASSWORD,TOKEN
from test_memory_attachment_http import raw_post

CAP="/agent/task-controls/capabilities"
BASE="/agent/tasks/"
NOW=datetime.now(timezone.utc)-timedelta(minutes=1)
PRIVATE="synthetic private search query"


class ControlHTTPTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.v0,self.v2,self.v3=[self.root/f"agent{i}.sqlite3" for i in (0,2,3)]
        old=TaskStore(self.v0)
        self.target=old.schedule("memory.search_count",{"query":PRIVATE},NOW)
        self.pre=old.schedule("clock.now",{},NOW)
        self.reminder=old.schedule("reminder.local",{"text":"private synthetic reminder"},
                                    datetime.now(timezone.utc)+timedelta(days=1))
        self.legacy_before=fingerprint(self.v0)
        stage_queue_controls(self.v0,self.v2)
        self.v2_before=fingerprint(self.v2)
        stage_queue_dependencies(self.v2,self.v3)
        self.store=TaskStore(self.v3)
        self.target_id=self.target["id"]
        self.control_url=BASE+self.target_id+"/control"
        self.deps_url=BASE+self.target_id+"/dependencies"
        self.candidates_url=BASE+self.target_id+"/dependency-candidates"

    def api(self,path=None,setup_code=None):
        return local_api(env_for(self.root,AGENT_DB_PATH=str(path or self.v3)),setup_code=setup_code)

    def set(self,port,**kw):
        return request(port,self.control_url,method="POST",
            body={"priority":2,"paused":True,"expected_revision":0,"confirm":True,**kw})

    def deps(self,port,ids=None,**kw):
        return request(port,self.deps_url,method="POST",
            body={"predecessor_ids":[self.pre["id"]] if ids is None else ids,"expected_revision":1,"confirm":True,**kw})

    def check_meta(self,meta,graph=True):
        keys={"id","tool","due_at","status","priority","paused","control_revision"}
        if graph: keys|={"dependencies","dependency_state"}
        self.assertEqual(set(meta),keys)
        self.assertEqual(meta["id"],self.target_id)
        self.assertEqual(meta["tool"],"memory.search_count")
        self.assertNotIn(PRIVATE,json.dumps(meta))

    def test_exact_capability_legacy_refusal_and_v2_no_graph(self):
        before=fingerprint(self.v0)
        with self.api(self.v0) as port:
            self.assertEqual(request(port,CAP,auth=False)[0],401)
            self.assertEqual(request(port,CAP)[2],{
                "control_enabled":False,"control_migration_required":True,
                "dependency_enabled":False,"dependency_migration_required":True})
            for url in (self.control_url,self.candidates_url):
                self.assertEqual(request(port,url)[0],503)
            self.assertEqual(self.set(port)[0],503)
            self.assertEqual(self.deps(port)[0],503)
        self.assertEqual(fingerprint(self.v0),before)
        with self.api(self.v2) as port:
            self.assertEqual(request(port,CAP)[2],{
                "control_enabled":True,"control_migration_required":False,
                "dependency_enabled":False,"dependency_migration_required":True})
            self.check_meta(request(port,self.control_url)[2],False)
            self.assertEqual(self.deps(port)[0],503)
            self.assertEqual(request(port,self.candidates_url)[0],503)
        self.assertEqual(fingerprint(self.v2),self.v2_before)

    def test_cookie_and_explicit_cas_graph_then_separate_resume(self):
        with self.api() as port:
            self.assertEqual(request(port,CAP)[2],{
                "control_enabled":True,"control_migration_required":False,
                "dependency_enabled":True,"dependency_migration_required":False})
            for url in (self.control_url,self.candidates_url):
                code,h,_=request(port,url,auth=False)
                self.assertEqual((code,h["Cache-Control"]),(401,"no-store"))
            code,h,_=request(port,"/auth/session",method="POST",body={"password":PASSWORD},auth=False)
            self.assertEqual(code,200)
            cookie=SimpleCookie();cookie.load(h["Set-Cookie"])
            cookie=cookie["k01_session"].OutputString().split(";",1)[0]
            code,h,m=request(port,self.control_url,auth=False,cookie=cookie)
            self.assertEqual((code,h["Cache-Control"]),(200,"no-store"))
            self.check_meta(m)
            self.assertEqual(request(port,self.candidates_url)[0],409)
            code,h,m=request(port,self.control_url,method="POST",auth=False,cookie=cookie,
                body={"priority":2,"paused":True,"expected_revision":0,"confirm":True})
            self.assertEqual((code,h["Cache-Control"]),(200,"no-store"));self.check_meta(m)
            self.assertEqual((m["priority"],m["paused"],m["control_revision"]),(2,True,1))
            self.assertEqual(self.set(port)[0],409)
            self.assertEqual(self.set(port,expected_revision=1)[0],409)
            self.assertEqual(self.deps(port,[])[0],409)
            code,h,m=self.deps(port)
            self.assertEqual((code,h["Cache-Control"]),(200,"no-store"));self.check_meta(m)
            self.assertEqual((m["control_revision"],m["paused"],m["dependency_state"]),(2,True,"waiting"))
            self.assertEqual(m["dependencies"],[{"id":self.pre["id"],"status":"queued"}])
            self.assertEqual(request(port,BASE+"run-one",method="POST")[2]["id"],self.pre["id"])
            self.assertEqual(request(port,BASE+"run-one",method="POST")[2],{"status":"idle"})
            self.assertEqual(request(port,self.control_url)[2]["dependency_state"],"ready")
            code,_,m=self.set(port,paused=False,expected_revision=2)
            self.assertEqual((code,m["paused"],m["control_revision"]),(200,False,3))
            self.assertEqual(request(port,BASE+"run-one",method="POST")[2]["id"],self.target_id)
            self.assertEqual(self.set(port,expected_revision=3)[0],409)
            self.check_meta(request(port,self.control_url)[2])
        self.assertEqual(fingerprint(self.v0),self.legacy_before)
        self.assertEqual(fingerprint(self.v2),self.v2_before)

    def test_bounds_strict_types_no_secret_errors_or_changes(self):
        good={"priority":2,"paused":True,"expected_revision":0,"confirm":True}
        with self.api() as port:
            # Auth precedes actual streaming/size and unsupported content checks.
            for auth,want in ((False,401),(True,413)):
                for body,chunked in ((b"x"*4097,False),([b"x"*2048,b"x"*2049],True)):
                    code,h,_=raw_post(port,self.control_url,body,auth=auth,chunked=chunked)
                    self.assertEqual((code,h["Cache-Control"]),(want,"no-store"))
            for payload,content_type,encoding,expected in [
                (b'{"priority":0,"priority":2,"paused":true,"expected_revision":0,"confirm":true}',"application/json",None,422),
                (b'\xff',"application/json",None,422),(b'{"bad":NaN}',"application/json",None,422),
                (b'{}',"text/plain",None,415),(b'{}',"application/json","gzip",415),
                (b'['*2000,"application/json",None,422)]:
                code,h,data=raw_post(port,self.control_url,payload,content_type=content_type,encoding=encoding)
                self.assertEqual((code,h["Cache-Control"]),(expected,"no-store"));self.assertNotIn(PRIVATE,str(data))
            for override in ({"priority":True},{"priority":"2"},{"priority":3},{"priority":2.0},
                             {"paused":1},{"confirm":False},{"confirm":1},{"expected_revision":False},
                             {"expected_revision":2147483647},{"extra":PRIVATE}):
                code,h,data=request(port,self.control_url,method="POST",body={**good,**override})
                self.assertEqual((code,h["Cache-Control"]),(422,"no-store"))
                self.assertNotIn(PRIVATE,str(data))
            self.assertEqual(request(port,BASE+"INVALID/control")[0],422)
            self.assertEqual(request(port,BASE+str(uuid.uuid4())+"/control")[0],404)
            self.assertEqual(request(port,BASE+self.reminder["id"]+"/control")[0],409)
        self.assertEqual(self.store.get(self.target_id)["control_revision"],0)
        self.assertFalse(self.store.get(self.target_id)["paused"])

    def test_bounded_candidates_exact_scope_and_no_payload(self):
        for i in range(25):
            self.store.schedule("memory.search_count",{"query":f"synthetic private {i}"},NOW)
        with self.api() as port:
            self.assertEqual(self.set(port)[0],200)
            page=request(port,self.candidates_url)[2]
            self.assertEqual(set(page),{"task_id","control_revision","after","items","next_after"})
            self.assertEqual((page["task_id"],page["control_revision"],page["after"],len(page["items"])),(self.target_id,1,None,20))
            self.assertEqual(page["next_after"],page["items"][-1]["id"])
            second=request(port,self.candidates_url+"?after="+page["next_after"])[2]
            self.assertEqual(second["after"],page["next_after"])
            self.assertIsNone(second["next_after"])
            items=page["items"]+second["items"]
            self.assertEqual(len(items),26)
            ids=[x["id"] for x in items]
            self.assertEqual(ids,sorted(set(ids)))
            self.assertNotIn(self.target_id,ids);self.assertNotIn(self.reminder["id"],ids)
            for item in items:self.assertEqual(set(item),{"id","tool","status","due_at"})
            self.assertNotIn("synthetic private",str(items))
            for suffix in ("?after=bad","?limit=999","?after="+ids[0]+"&after="+ids[1]):
                code,h,_=request(port,self.candidates_url+suffix)
                self.assertEqual((code,h["Cache-Control"]),(422,"no-store"))
            self.assertEqual(self.set(port,paused=False,expected_revision=1)[0],200)
            self.assertEqual(request(port,self.candidates_url)[0],409)

    def test_dependencies_invalid_blocked_and_explicit_replacement(self):
        with self.api() as port:
            self.assertEqual(self.deps(port)[0],409)
            self.assertEqual(self.set(port)[0],200)
            for ids,expected in [([self.target_id],422),([self.pre["id"]]*2,422),(["bad"],422),
                                 ([str(uuid.uuid4()) for _ in range(9)],422),([str(uuid.uuid4())],404),
                                 ([self.reminder["id"]],409)]:
                self.assertEqual(self.deps(port,ids)[0],expected)
            self.assertEqual(self.deps(port,confirm=False)[0],422)
            self.assertEqual(self.deps(port,expected_revision=True)[0],422)
            self.assertEqual(self.deps(port,expected_revision=0)[0],409)
            self.assertEqual(self.deps(port)[0],200)
            self.assertEqual(request(port,BASE+self.pre["id"],method="DELETE")[0],200)
            self.assertEqual(request(port,self.control_url)[2]["dependency_state"],"blocked")
            self.assertEqual(self.set(port,paused=False,expected_revision=2)[0],200)
            self.assertEqual(request(port,BASE+"run-one",method="POST")[2],{"status":"idle"})
            self.assertEqual(self.deps(port,[],expected_revision=3)[0],409)
            self.assertEqual(self.set(port,expected_revision=3)[0],200)
            self.assertEqual(self.deps(port,[],expected_revision=4)[2]["paused"],True)
            self.assertEqual(request(port,BASE+"run-one",method="POST")[2],{"status":"idle"})
            self.assertEqual(self.set(port,paused=False,expected_revision=5)[0],200)
            self.assertEqual(request(port,BASE+"run-one",method="POST")[2]["id"],self.target_id)

    def test_concurrent_CAS_and_cycle_refuse(self):
        with self.api() as port:
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                codes=list(pool.map(lambda _:self.set(port)[0],range(8)))
            self.assertEqual(sorted(codes),[200]+[409]*7)
            self.assertEqual(self.deps(port)[0],200)
            url=BASE+self.pre["id"]
            self.assertEqual(request(port,url+"/control",method="POST",body={
                "priority":0,"paused":True,"expected_revision":0,"confirm":True})[0],200)
            self.assertEqual(request(port,url+"/dependencies",method="POST",body={
                "predecessor_ids":[self.target_id],"expected_revision":1,"confirm":True})[0],409)
            self.assertEqual(request(port,url+"/control")[2]["dependencies"],[])
            self.assertEqual(request(port,url+"/control")[2]["control_revision"],1)

    def test_corrupt_schema_graph_and_metadata_fail_closed(self):
        with sqlite3.connect(self.v3) as db:
            db.execute("INSERT INTO agent_dependencies VALUES(?,?)",(self.target_id,str(uuid.uuid4())))
        before=fingerprint(self.v3)
        with self.api() as port:
            for url in (CAP,self.control_url,self.candidates_url):
                code,h,_=request(port,url);self.assertEqual((code,h["Cache-Control"]),(503,"no-store"))
            self.assertEqual(self.set(port)[0],503)
            self.assertEqual(self.deps(port)[0],503)
        self.assertEqual(fingerprint(self.v3),before)
        with sqlite3.connect(self.v3) as db:
            db.execute("DELETE FROM agent_dependencies")
            db.execute("UPDATE agent_tasks_v3 SET due_at='invalid' WHERE id=?",(self.target_id,))
        with self.api() as port:
            self.assertEqual(request(port,self.control_url)[0],503)
            self.assertEqual(self.set(port)[0],503)
        with sqlite3.connect(self.v3) as db:
            db.execute("PRAGMA user_version=99")
        with self.api() as port:
            self.assertEqual(request(port,CAP)[0],503)
            self.assertEqual(self.set(port)[0],503)

    def test_incomplete_stream_times_out_without_mutation(self):
        with self.api(setup_code="import backend.main as m; m.CONTROL_REQUEST_TIMEOUT_SECONDS=0.15") as port:
            conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
            try:
                conn.putrequest("POST",self.control_url)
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
            self.assertEqual(request(port,self.control_url)[2]["control_revision"],0)
            self.assertEqual(self.set(port)[0],200)

    def test_corrupt_queued_payload_refused_without_echo(self):
        with sqlite3.connect(self.v3) as db:
            db.execute("UPDATE agent_tasks_v3 SET arguments_json=? WHERE id=?",(PRIVATE,self.target_id))
        before=fingerprint(self.v3)
        with self.api() as port:
            code,h,data=self.set(port)
            self.assertEqual((code,h["Cache-Control"]),(503,"no-store"))
            self.assertNotIn(PRIVATE,str(data))
        self.assertEqual(fingerprint(self.v3),before)


if __name__=="__main__":
    unittest.main()
