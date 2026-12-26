"""Stable owner terminal report, isolated staged v5 only."""
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import uuid

from agent.plan_ledger import enqueue_staged_plan
from agent.plan_runtime import (activate_plan,inspect_plan,plan_terminal_report,run_plan,
    resolve_interrupted,RuntimeConflict,TRIGGERS)
from agent.plans import validate_plan_draft
from agent.queue_controls import stage_queue_controls,stage_queue_dependencies,stage_plan_ledger,stage_plan_runtime
from agent.tasks import TaskStore
from agent.tools import ToolRegistry
from memory.recovery import export_bundle,restore_bundle
from memory.sqlite_store import MemoryStore
from test_agent_controls import fingerprint
from test_agent_plans import plan,step,SECRET
from test_http_integration import env_for,local_api,request
from test_memory_attachment_http import raw_post

REPORT="/agent/plan-runtime/report"
STATUS="/agent/plan-runtime/status"
NOW=datetime(2027,1,16,tzinfo=timezone.utc)
PAST="2020-01-01T00:00:00Z"


class PlanRuntimeReportTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.v0,self.v2,self.v3,self.v4,self.v5=[self.root/f"agent{v}.db" for v in (0,2,3,4,5)]
        TaskStore(self.v0)
        stage_queue_controls(self.v0,self.v2);stage_queue_dependencies(self.v2,self.v3)
        stage_plan_ledger(self.v3,self.v4)
        data=plan(step("a",priority=2,due=PAST),step("aa",priority=2,due=PAST),
                  step("b",tool="memory.search_count",args={"query":SECRET+" fail"},priority=1,due=PAST,parents=["a"]),
                  step("c",tool="memory.search_count",args={"query":SECRET+" interrupt"},priority=0,due=PAST,parents=["a"]),
                  step("d",priority=0,due=PAST,parents=["b"]),step("e",due="2099-01-01T00:00:00Z"))
        self.pid=data["plan_id"];self.digest=validate_plan_draft(data)["intent_sha256"]
        self.mapping=enqueue_staged_plan(self.v4,data,expected_digest=self.digest,confirm=True)["task_ids"]
        other=plan(step("other",due=PAST));other["plan_id"]=str(uuid.uuid4())
        self.other=(other["plan_id"],validate_plan_draft(other)["intent_sha256"])
        enqueue_staged_plan(self.v4,other,expected_digest=self.other[1],confirm=True)
        wide=plan(*(step("s"+str(i),due=PAST) for i in range(8)));wide["plan_id"]=str(uuid.uuid4())
        self.wide=(wide["plan_id"],validate_plan_draft(wide)["intent_sha256"])
        enqueue_staged_plan(self.v4,wide,expected_digest=self.wide[1],confirm=True)
        stage_plan_runtime(self.v4,self.v5)
        self.originals=[fingerprint(p) for p in (self.v0,self.v2,self.v3,self.v4)]
        self.payload={"plan_id":self.pid,"intent_sha256":self.digest}

    def report(self,path=None,identity=None):
        return plan_terminal_report(path or self.v5,*(identity or (self.pid,self.digest)))

    def api(self,mode="observe",path=None,**extra):
        return local_api(env_for(self.root,AGENT_DB_PATH=str(self.v3),
            AGENT_PLAN_RUNTIME_MODE=mode,AGENT_PLAN_RUNTIME_PATH=str(path or self.v5),**extra))

    def post(self,port,url=REPORT,**changes):
        return request(port,url,method="POST",body={**self.payload,**changes})

    def activate(self,identity=None):
        activate_plan(self.v5,*(identity or (self.pid,self.digest)),confirm=True,now=NOW)

    def complete_three(self):
        self.activate()
        def fail(query):
            raise RuntimeError(SECRET)
        result=run_plan(self.v5,self.pid,self.digest,ToolRegistry(fail),confirm=True,max_ticks=3,now=NOW)
        self.assertEqual([(x["task_id"],x["status"]) for x in result["events"]],
                         [(self.mapping["a"],"succeeded"),(self.mapping["aa"],"succeeded"),(self.mapping["b"],"failed")])

    def interrupt(self):
        def stop(query):raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            run_plan(self.v5,self.pid,self.digest,ToolRegistry(stop),confirm=True,now=NOW)

    def test_terminal_scope_stable_ids_counts_and_unresolved_running_omitted(self):
        before=fingerprint(self.v5)
        self.assertEqual(self.report(),{"plan_id":self.pid,"activated_at":None,"events":[],
            "counts":{"tool_succeeded":0,"tool_failed":0,"interruption_resolved":0}})
        self.assertEqual(fingerprint(self.v5),before)
        self.assertFalse(Path(str(self.v5)+".worker.lock").exists())
        self.complete_three();self.interrupt()
        self.activate(self.other)
        run_plan(self.v5,*self.other,ToolRegistry(),confirm=True,now=NOW)
        before=fingerprint(self.v5)
        report=self.report()
        self.assertEqual([x["step_id"] for x in report["events"]],["a","aa","b"])
        self.assertEqual(report["counts"],{"tool_succeeded":2,"tool_failed":1,"interruption_resolved":0})
        for row in report["events"]:
            self.assertEqual(set(row),{"event_id","step_id","task_id","status","outcome","started_at","finished_at","tool_attempt_finished"})
            self.assertEqual(row["event_id"],row["task_id"]+":"+row["outcome"])
            self.assertEqual(row["task_id"],self.mapping[row["step_id"]])
            self.assertTrue(row["tool_attempt_finished"])
        self.assertNotIn(SECRET,json.dumps(report))
        self.assertNotIn(self.mapping["c"],json.dumps(report))
        self.assertNotIn(self.mapping["d"],json.dumps(report))
        self.assertNotIn(self.mapping["e"],json.dumps(report))
        self.assertEqual(self.report(),report)
        self.assertEqual(len(self.report(identity=self.other)["events"]),1)
        self.assertEqual(fingerprint(self.v5),before)
        self.assertEqual([fingerprint(p) for p in (self.v0,self.v2,self.v3,self.v4)],self.originals)

    def test_explicit_interruption_resolution_not_tool_completion_and_restore(self):
        self.complete_three();self.interrupt()
        running=next(x for x in inspect_plan(self.v5,self.pid,self.digest)["steps"] if x["step_id"]=="c")
        before=self.report()
        resolve_interrupted(self.v5,self.pid,self.digest,running["task_id"],running["started_at"],
                            confirm_worker_stopped=True,now=NOW+timedelta(minutes=16))
        after=self.report()
        self.assertEqual(after["events"][:3],before["events"])
        resolved=after["events"][-1]
        self.assertEqual((resolved["event_id"],resolved["status"],resolved["outcome"],resolved["tool_attempt_finished"]),
                         (self.mapping["c"]+":interruption_resolved","failed","interruption_resolved",False))
        self.assertEqual(resolved["started_at"],running["started_at"])
        self.assertNotEqual(resolved["finished_at"],resolved["started_at"])
        self.assertEqual(after["counts"],{"tool_succeeded":2,"tool_failed":1,"interruption_resolved":1})
        mem=self.root/"memory.db";MemoryStore(mem)
        bundle=self.root/"bundle";export_bundle(mem,bundle,None,self.v5)
        restored=self.root/"restored";restore_bundle(bundle,restored)
        target=restored/"agent.sqlite3";before_bytes=fingerprint(target)
        self.assertEqual(self.report(target),after)
        self.assertEqual(fingerprint(target),before_bytes)

    def test_maximum_eight_events_stable_order(self):
        self.activate(self.wide)
        self.assertEqual(run_plan(self.v5,*self.wide,ToolRegistry(),confirm=True,max_ticks=8,now=NOW)["executed"],8)
        before=fingerprint(self.v5);report=self.report(identity=self.wide)
        self.assertEqual(len(report["events"]),8)
        self.assertEqual([e["step_id"] for e in report["events"]],["s"+str(i) for i in range(8)])
        self.assertEqual(len({e["event_id"] for e in report["events"]}),8)
        self.assertEqual(report["counts"],{"tool_succeeded":8,"tool_failed":0,"interruption_resolved":0})
        self.assertEqual(fingerprint(self.v5),before)

    def test_http_owner_auth_modes_no_store_exact_digest_and_no_writes(self):
        self.complete_three();self.interrupt();before=fingerprint(self.v5)
        expected=self.report()
        with self.api("disabled") as port:
            c,h,body=self.post(port)
            self.assertEqual((c,h["Cache-Control"]),(503,"no-store"))
        for mode in ("observe","confirmed"):
            with self.api(mode) as port:
                c,h,body=request(port,REPORT,method="POST",body=self.payload,auth=False)
                self.assertEqual((c,h["Cache-Control"]),(401,"no-store"))
                c,h,body=self.post(port)
                self.assertEqual((c,h["Cache-Control"],body),(200,"no-store",expected))
                self.assertNotIn(SECRET,json.dumps(body))
                self.assertEqual(self.post(port,intent_sha256="0"*64)[0],409)
                c,h,body=self.post(port,STATUS)
                self.assertEqual((c,h["Cache-Control"],set(body)),(200,"no-store",{"plan_id","activated_at","steps"}))
                self.assertEqual(next(x for x in body["steps"] if x["step_id"]=="c")["status"],"running")
                self.assertEqual(self.post(port)[2],expected)
        self.assertEqual(fingerprint(self.v5),before)

    def test_http_bounds_auth_before_stream_alias_corruption_and_private_errors(self):
        before=fingerprint(self.v5)
        with self.api() as port:
            for auth,want in ((False,401),(True,413)):
                for body,chunked in ((b"x"*1025,False),([b"x"*512,b"x"*513],True)):
                    c,h,_=raw_post(port,REPORT,body,auth=auth,chunked=chunked)
                    self.assertEqual((c,h["Cache-Control"]),(want,"no-store"))
            self.assertEqual(self.post(port,extra=SECRET)[0],422)
            self.assertEqual(self.post(port,confirm_run_one=True)[0],422)
            self.assertEqual(request(port,REPORT+"?after=x",method="POST",body=self.payload)[0],422)
            c,h,body=raw_post(port,REPORT,b'{"plan_id":"one","plan_id":"two"}')
            self.assertEqual((c,h["Cache-Control"]),(422,"no-store"))
        self.assertEqual(fingerprint(self.v5),before)
        self.assertFalse(Path(str(self.v5)+".worker.lock").exists())
        missing=self.root/"missing.db"
        with self.api(path=missing) as port:self.assertEqual(self.post(port)[0],503)
        self.assertFalse(missing.exists())
        for key in ("MEMORY_DB_PATH","SESSION_DB_PATH","AI_REMOTE_DURABLE_BUDGET_PATH"):
            with self.api(**{key:str(self.v5)}) as port:
                c,h,body=self.post(port)
                self.assertEqual((c,h["Cache-Control"]),(503,"no-store"))
                self.assertNotIn(str(self.v5),str(body))
        self.assertEqual(fingerprint(self.v5),before)
        self.complete_three()
        # Restore the exact trigger after deliberate synthetic tampering;
        # the semantic verifier must reject malformed terminal results.
        with sqlite3.connect(self.v5) as db:
            db.execute("DROP TRIGGER agent_plan_execution_transition")
            db.execute("UPDATE agent_plan_execution SET result_json=? WHERE task_id=?",('{"utc":"invalid"}',self.mapping["a"]))
            db.execute(TRIGGERS["agent_plan_execution_transition"])
        with self.assertRaises(ValueError):self.report()
        before=fingerprint(self.v5)
        with self.api() as port:
            c,h,body=self.post(port)
            self.assertEqual((c,h["Cache-Control"]),(503,"no-store"))
            self.assertNotIn("invalid",str(body));self.assertNotIn(SECRET,str(body))
        self.assertEqual(fingerprint(self.v5),before)


if __name__=="__main__":
    unittest.main()
