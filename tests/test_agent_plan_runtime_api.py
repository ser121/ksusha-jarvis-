"""Actual owner HTTP bridge to separate staged v5 copy; no live data or provider."""
from datetime import datetime,timezone
from http.cookies import SimpleCookie
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from agent.plan_ledger import enqueue_staged_plan
from agent.plan_runtime import activate_plan,run_plan,inspect_plan
from agent.plans import validate_plan_draft
from agent.queue_controls import stage_queue_controls,stage_queue_dependencies,stage_plan_ledger,stage_plan_runtime
from agent.tasks import TaskStore
from agent.tools import ToolRegistry
from memory.recovery import export_bundle
from memory.sqlite_store import MemoryStore
from test_agent_controls import fingerprint
from test_agent_plans import plan,step,SECRET
from test_http_integration import env_for,local_api,request,PASSWORD
from test_memory_attachment_http import raw_post

BASE="/agent/plan-runtime/"
CAP=BASE+"capabilities";STATUS=BASE+"status";ACT=BASE+"activate";RUN=BASE+"run-one"
PAST="2020-01-01T00:00:00Z"


class PlanRuntimeAPITests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.v0,self.v2,self.v3,self.v4,self.v5=[self.root/f"agent{v}.db" for v in (0,2,3,4,5)]
        old=TaskStore(self.v0);old.schedule("clock.now",{},datetime(2026,1,1,tzinfo=timezone.utc))
        stage_queue_controls(self.v0,self.v2);stage_queue_dependencies(self.v2,self.v3)
        stage_plan_ledger(self.v3,self.v4)
        data=plan(step("a",due=PAST),step("b",tool="memory.search_count",args={"query":SECRET},due=PAST,parents=["a"]),
                  step("c",due="2099-01-01T00:00:00Z",parents=["b"]))
        self.pid=data["plan_id"];self.digest=validate_plan_draft(data)["intent_sha256"]
        self.mapping=enqueue_staged_plan(self.v4,data,expected_digest=self.digest,confirm=True)["task_ids"]
        stage_plan_runtime(self.v4,self.v5)
        self.originals=[fingerprint(p) for p in (self.v0,self.v2,self.v3,self.v4)]
        self.payload={"plan_id":self.pid,"intent_sha256":self.digest}

    def api(self,mode="confirmed",path=None,memory_copy="",setup_code=None,**extra):
        config={"AGENT_DB_PATH":str(self.v3),"AGENT_PLAN_RUNTIME_MODE":mode,
                "AGENT_PLAN_RUNTIME_PATH":str(self.v5 if path is None else path),
                "AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH":str(memory_copy),**extra}
        return local_api(env_for(self.root,**config),setup_code=setup_code)

    def post(self,port,url,**changes):
        body=dict(self.payload)
        if url==ACT:body["confirm_activation"]=True
        if url==RUN:body["confirm_run_one"]=True
        body.update(changes)
        return request(port,url,method="POST",body=body)

    def memory_copy(self):
        source=self.root/"source-memory.db";store=MemoryStore(source)
        store.add_item("sergio","fact",SECRET,"fixture")
        store.create_profile("other","Other")
        store.add_item("other","fact",SECRET,"excluded")
        bundle=self.root/"memory-copy";export_bundle(source,bundle,None)
        return bundle/"memory.sqlite3"

    def test_default_off_and_invalid_mode_never_open_or_create_copy(self):
        missing=self.root/"missing.db"
        # If any path preflight were attempted in disabled mode this would fail.
        setup="import backend.plan_runtime_api as m; m._standalone=lambda *a,**k: (_ for _ in ()).throw(AssertionError('unexpected runtime access'))"
        for mode,expected in (("disabled","disabled"),("unknown-secret-mode","invalid")):
            with self.api(mode,path=missing,setup_code=setup) as port:
                c,h,body=request(port,CAP)
                self.assertEqual((c,h["Cache-Control"]),(200,"no-store"))
                self.assertEqual(body,{"mode":expected,"enabled":False,"available":False,"schema_version":None,
                                       "execution_enabled":False,"memory_count_available":False,"max_run_ticks":0})
                for endpoint in (STATUS,ACT,RUN):
                    c,h,_=self.post(port,endpoint);self.assertEqual((c,h["Cache-Control"]),(503,"no-store"))
        self.assertFalse(missing.exists())
        self.assertFalse(Path(str(missing)+".worker.lock").exists())
        # No mode/path variables at all: default is equally disabled.
        with local_api(env_for(self.root,AGENT_PLAN_RUNTIME_PATH=str(missing))) as port:
            self.assertEqual(request(port,CAP)[2]["mode"],"disabled")
            self.assertEqual(self.post(port,ACT)[0],503)
        self.assertFalse(missing.exists())

    def test_observe_mode_auth_cookie_exact_metadata_and_refuses_mutation(self):
        before=fingerprint(self.v5)
        with self.api("observe") as port:
            for endpoint in (CAP,STATUS,ACT,RUN):
                c,h,body=request(port,endpoint,method="GET" if endpoint==CAP else "POST",
                                 body=None if endpoint==CAP else self.payload,auth=False)
                self.assertEqual((c,h["Cache-Control"]),(401,"no-store"));self.assertNotIn(SECRET,str(body))
            c,h,_=request(port,"/auth/session",method="POST",body={"password":PASSWORD},auth=False)
            jar=SimpleCookie();jar.load(h["Set-Cookie"]);cookie=jar["k01_session"].OutputString().split(";",1)[0]
            c,h,body=request(port,CAP,auth=False,cookie=cookie)
            self.assertEqual((c,h["Cache-Control"],body["available"],body["execution_enabled"]),(200,"no-store",True,False))
            c,h,body=request(port,STATUS,method="POST",body=self.payload,auth=False,cookie=cookie)
            self.assertEqual((c,h["Cache-Control"]),(200,"no-store"))
            self.assertEqual(set(body),{"plan_id","activated_at","steps"})
            self.assertIsNone(body["activated_at"])
            self.assertTrue(all(x["status"]=="not_activated" for x in body["steps"]))
            self.assertNotIn(SECRET,json.dumps(body))
            for endpoint in (ACT,RUN):
                c,h,_=self.post(port,endpoint);self.assertEqual((c,h["Cache-Control"]),(403,"no-store"))
            self.assertEqual(self.post(port,STATUS,intent_sha256="0"*64)[0],409)
        self.assertEqual(fingerprint(self.v5),before)
        self.assertFalse(Path(str(self.v5)+".worker.lock").exists())

    def test_exact_confirmation_one_local_step_due_dependency_and_memory_copy(self):
        before=fingerprint(self.v5)
        with self.api() as port:
            self.assertEqual(request(port,CAP)[2],{"mode":"confirmed","enabled":True,"available":True,
                "schema_version":5,"execution_enabled":True,"memory_count_available":False,"max_run_ticks":1})
            self.assertEqual(self.post(port,RUN)[0],409) # no activation
            for key,val in (("confirm_activation",False),("confirm_activation",1),("confirm_activation","true"),("intent_sha256","x")):
                self.assertEqual(self.post(port,ACT,**{key:val})[0],422)
            self.assertEqual(self.post(port,ACT,intent_sha256="0"*64)[0],409)
            self.assertEqual(self.post(port,ACT,path="secret")[0],422)
            self.assertEqual(request(port,ACT,method="POST",body=self.payload)[0],422)
            self.assertEqual(fingerprint(self.v5),before)
            self.assertFalse(Path(str(self.v5)+".worker.lock").exists())
            c,h,body=self.post(port,ACT)
            self.assertEqual((c,h["Cache-Control"],body["status"]),(200,"no-store","activated"))
            self.assertEqual(self.post(port,ACT)[2]["status"],"already_activated")
            # Endpoint-specific confirmation cannot be reused.
            self.assertEqual(request(port,RUN,method="POST",body={**self.payload,"confirm_activation":True})[0],422)
            c,h,body=self.post(port,RUN)
            self.assertEqual((c,h["Cache-Control"],body["executed"]),(200,"no-store",1))
            self.assertEqual(body["events"],[{"task_id":self.mapping["a"],"status":"succeeded"}])
            self.assertNotIn(SECRET,json.dumps(body))
            after=fingerprint(self.v5)
            self.assertEqual(self.post(port,RUN)[0],409) # no memory source, no claim
            self.assertEqual(fingerprint(self.v5),after)
            states={x["step_id"]:x["status"] for x in self.post(port,STATUS)[2]["steps"]}
            self.assertEqual(states,{"a":"succeeded","b":"queued","c":"queued"})
        copy=self.memory_copy();memory_before=fingerprint(copy)
        with self.api(memory_copy=copy) as port:
            self.assertTrue(request(port,CAP)[2]["memory_count_available"])
            c,h,body=self.post(port,RUN)
            self.assertEqual((c,h["Cache-Control"],body["executed"]),(200,"no-store",1))
            self.assertEqual(body["events"],[{"task_id":self.mapping["b"],"status":"succeeded"}])
            self.assertNotIn(SECRET,json.dumps(body));self.assertNotIn("result",json.dumps(body))
            self.assertEqual(self.post(port,RUN)[2]["executed"],0) # future due C
            steps=self.post(port,STATUS)[2]["steps"]
            self.assertEqual({x["step_id"]:x["status"] for x in steps},{"a":"succeeded","b":"succeeded","c":"queued"})
            self.assertNotIn(SECRET,json.dumps(steps))
        with sqlite3.connect(self.v5) as db:
            count=json.loads(db.execute("SELECT result_json FROM agent_plan_execution WHERE task_id=?",(self.mapping["b"],)).fetchone()[0])
            self.assertEqual(count,{"count":1,"limit":100,"may_have_more":False})
        self.assertEqual(fingerprint(copy),memory_before)
        self.assertEqual([fingerprint(p) for p in (self.v0,self.v2,self.v3,self.v4)],self.originals)

    def test_running_claim_not_retried_by_api(self):
        activate_plan(self.v5,self.pid,self.digest,confirm=True)
        run_plan(self.v5,self.pid,self.digest,ToolRegistry(),confirm=True)
        def interrupt(_):
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            run_plan(self.v5,self.pid,self.digest,ToolRegistry(interrupt),confirm=True)
        before=fingerprint(self.v5)
        copy=self.memory_copy()
        with self.api(memory_copy=copy) as port:
            states={x["step_id"]:x["status"] for x in self.post(port,STATUS)[2]["steps"]}
            self.assertEqual(states,{"a":"succeeded","b":"running","c":"queued"})
            self.assertEqual(self.post(port,RUN)[2]["executed"],0)
        self.assertEqual(fingerprint(self.v5),before)

    def test_aliases_missing_invalid_copy_and_bounded_gate_refused(self):
        before=fingerprint(self.v5)
        for key in ("AGENT_DB_PATH","MEMORY_DB_PATH","MEMORY_LEGACY_JSON_PATH","SESSION_DB_PATH","AI_REMOTE_DURABLE_BUDGET_PATH"):
            with self.api(**{key:str(self.v5)}) as port:
                c,h,body=request(port,CAP)
                self.assertEqual((c,h["Cache-Control"],body["available"]),(200,"no-store",False))
                self.assertEqual(self.post(port,STATUS)[0],503)
                self.assertNotIn(str(self.v5),str(body))
        for path,mem in ((self.root/"missing.db",""),(self.v4,""),(self.v5,self.v5),(self.v5,self.root/"missing-memory.db")):
            with self.api(path=path,memory_copy=mem) as port:
                self.assertFalse(request(port,CAP)[2]["available"]);self.assertEqual(self.post(port,ACT)[0],503)
        self.assertFalse((self.root/"missing.db").exists())
        self.assertFalse((self.root/"missing-memory.db").exists())
        # A legitimate SQLite copy cannot occupy an ordinary worker's companion.
        companion=self.root/"ordinary.db.worker.lock"
        import shutil
        shutil.copyfile(self.v5,companion);companion.chmod(0o600)
        companion_before=fingerprint(companion)
        with self.api(path=companion,AGENT_DB_PATH=str(self.root/"ordinary.db")) as port:
            self.assertFalse(request(port,CAP)[2]["available"]);self.assertEqual(self.post(port,ACT)[0],503)
        self.assertEqual(fingerprint(companion),companion_before)
        with self.api(AI_REMOTE_DURABLE_BUDGET_PATH=str(self.v5)+"-journal") as port:
            self.assertFalse(request(port,CAP)[2]["available"])
        self.assertFalse(Path(str(self.v5)+"-journal").exists())
        status=Path(str(self.v5)+".worker-status.json");status.write_text("{}");status.chmod(0o600)
        with self.api() as port:
            self.assertFalse(request(port,CAP)[2]["available"]);self.assertEqual(self.post(port,ACT)[0],503)
        status.unlink()
        copy=self.memory_copy();sidecar=Path(str(copy)+"-journal");sidecar.touch(mode=0o600)
        with self.api(memory_copy=copy) as port:
            self.assertFalse(request(port,CAP)[2]["available"])
        sidecar.unlink()
        with self.api(setup_code="import backend.plan_runtime_api as m; m.MAX_COPY_BYTES=1") as port:
            self.assertFalse(request(port,CAP)[2]["available"])
        with self.api(setup_code="import backend.plan_runtime_api as m; m._gate.acquire()") as port:
            self.assertEqual(request(port,CAP)[0],503)
            self.assertEqual(self.post(port,ACT)[0],503)
        self.assertEqual(fingerprint(self.v5),before)
        self.assertFalse(Path(str(self.v5)+".worker.lock").exists())

    def test_reciprocal_budget_staging_reserves_disabled_copy_names(self):
        from backend import config,core_budget
        runtime=self.root/"not-yet-runtime.db";memory=self.root/"not-yet-copy.db"
        with patch.multiple(config,AGENT_PLAN_RUNTIME_MODE="disabled",
                            AGENT_PLAN_RUNTIME_PATH=str(runtime),
                            AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH=str(memory)):
            protected=core_budget.configured_protected_paths()
            for path in (runtime,memory):
                for suffix in ("","-wal","-shm","-journal",".worker.lock",".worker-status.json"):
                    candidate=Path(str(path)+suffix)
                    self.assertIn(candidate,protected)
                    with self.assertRaises(core_budget.BudgetUnavailable):
                        core_budget.stage_new(candidate,1,protected)
                    self.assertFalse(candidate.exists())
        with patch.multiple(config,AGENT_PLAN_RUNTIME_PATH="",AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH=""):
            protected=core_budget.configured_protected_paths()
            self.assertNotIn(runtime,protected);self.assertNotIn(memory,protected)

    def test_post_identity_not_in_access_log_and_no_private_payload(self):
        log=self.root/"access.log"
        with log.open("wb") as stream:
            config=env_for(self.root,AGENT_DB_PATH=str(self.v3),AGENT_PLAN_RUNTIME_MODE="observe",
                           AGENT_PLAN_RUNTIME_PATH=str(self.v5))
            with local_api(config,access_log=stream) as port:
                self.assertEqual(self.post(port,STATUS)[0],200)
                self.assertEqual(self.post(port,STATUS,intent_sha256="0"*64)[0],409)
        logged=log.read_text(errors="replace")
        self.assertIn("POST "+STATUS,logged)
        for private in (SECRET,self.pid,self.digest):
            self.assertNotIn(private,logged)

    def test_strict_wire_bounds_and_auth_before_stream(self):
        before=fingerprint(self.v5)
        with self.api() as port:
            for auth,want in ((False,401),(True,413)):
                for body,chunked in ((b"x"*1025,False),([b"x"*512,b"x"*513],True)):
                    c,h,_=raw_post(port,ACT,body,auth=auth,chunked=chunked)
                    self.assertEqual((c,h["Cache-Control"]),(want,"no-store"))
            for body,content_type,encoding,expected in [
                (b'{"x":1,"x":2}',"application/json",None,422),
                (b'{"x":"\\ud800"}',"application/json",None,422),
                (b'{"x":NaN}',"application/json",None,422),
                (b'\xff',"application/json",None,422),
                (b'{}',"text/plain",None,415),
                (b'{}',"application/json","gzip",415)]:
                c,h,body=raw_post(port,ACT,body,content_type=content_type,encoding=encoding)
                self.assertEqual((c,h["Cache-Control"]),(expected,"no-store"))
            self.assertEqual(self.post(port,RUN,arguments={"query":SECRET})[0],422)
            self.assertEqual(request(port,CAP+"?path=secret")[0],422)
            self.assertEqual(request(port,STATUS+"?plan_id=secret",method="POST",body=self.payload)[0],422)
        self.assertEqual(fingerprint(self.v5),before)
        self.assertFalse(Path(str(self.v5)+".worker.lock").exists())


if __name__=="__main__":
    unittest.main()
