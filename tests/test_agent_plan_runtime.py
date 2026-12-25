"""Actual isolated staged v5 execution, immutable intent and crash/recovery."""
from datetime import datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from agent.backup import verify_agent_backup
from agent.plan_ledger import enqueue_staged_plan
from agent.plan_runtime import (activate_plan,inspect_plan,run_plan,resolve_interrupted,
    offline_memory_registry,RuntimeConflict,TRIGGERS)
from agent.plans import validate_plan_draft
from agent.queue_controls import stage_queue_controls,stage_queue_dependencies,stage_plan_ledger,stage_plan_runtime
from agent.tasks import TaskStore
from agent.tools import ToolRegistry
from memory.recovery import export_bundle,restore_bundle,verify_bundle
from memory.sqlite_store import MemoryStore
from test_agent_controls import fingerprint
from test_agent_plans import plan,step,sample,SECRET
from test_http_integration import env_for,local_api,request

NOW=datetime(2027,1,16,tzinfo=timezone.utc)


class PlanRuntimeTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.v0,self.v2,self.v3,self.v4,self.v5=[self.root/f"agent{v}.db" for v in (0,2,3,4,5)]
        old=TaskStore(self.v0);old.schedule("clock.now",{},NOW)
        stage_queue_controls(self.v0,self.v2);stage_queue_dependencies(self.v2,self.v3)
        self.before=[fingerprint(p) for p in (self.v0,self.v2,self.v3)]
        self.prepare(sample(),self.v4,self.v5)

    def prepare(self,data,v4,v5):
        stage_plan_ledger(self.v3,v4)
        self.pid=data["plan_id"];self.digest=validate_plan_draft(data)["intent_sha256"]
        self.mapping=enqueue_staged_plan(v4,data,expected_digest=self.digest,confirm=True)["task_ids"]
        self.v4before=fingerprint(v4)
        report=stage_plan_runtime(v4,v5)
        self.assertEqual(report["schema_version"],5)
        self.assertEqual(report["runtime"],{"activated_plan_count":0,"execution_counts":{"queued":0,"running":0,"succeeded":0,"failed":0}})
        return report

    def activate(self,path=None,**kw):
        return activate_plan(path or self.v5,self.pid,self.digest,**{"confirm":True,"now":NOW,**kw})

    def run_steps(self,registry=None,path=None,**kw):
        return run_plan(path or self.v5,self.pid,self.digest,registry or ToolRegistry(),
                        **{"confirm":True,"max_ticks":8,"now":NOW,**kw})

    def inspect(self,path=None):
        return inspect_plan(path or self.v5,self.pid,self.digest)

    def test_explicit_activation_then_bounded_run_and_immutable_sources(self):
        before=fingerprint(self.v5)
        self.assertTrue(all(x["status"]=="not_activated" for x in self.inspect()["steps"]))
        with self.assertRaises(RuntimeConflict):self.run_steps()
        with self.assertRaises(RuntimeConflict):self.activate(confirm=False)
        with self.assertRaises(RuntimeConflict):activate_plan(self.v5,self.pid,"0"*64,confirm=True,now=NOW)
        self.assertFalse(Path(str(self.v5)+".worker.lock").exists())
        self.assertEqual(fingerprint(self.v5),before)
        self.assertEqual(self.activate()["status"],"activated")
        activated=fingerprint(self.v5)
        self.assertEqual(self.activate()["status"],"already_activated")
        with self.assertRaises(RuntimeConflict):self.run_steps(confirm=False)
        self.assertEqual(fingerprint(self.v5),activated)
        # One tick, then the dependent next clock, then memory count.
        self.assertEqual(self.run_steps(max_ticks=1)["events"],[{"task_id":self.mapping["a"],"status":"succeeded"}])
        self.assertEqual(self.run_steps(max_ticks=1)["events"],[{"task_id":self.mapping["b"],"status":"succeeded"}])
        before=fingerprint(self.v5)
        with self.assertRaises(RuntimeConflict):self.run_steps()
        self.assertEqual(fingerprint(self.v5),before) # missing explicit source never claims
        calls=[]
        result=self.run_steps(ToolRegistry(lambda q:calls.append(q) or 3))
        self.assertEqual(calls,[SECRET])
        self.assertEqual(result["events"],[{"task_id":self.mapping["z"],"status":"succeeded"}])
        self.assertNotIn(SECRET,json.dumps(result))
        self.assertEqual(self.run_steps()["executed"],0)
        self.assertEqual(verify_agent_backup(self.v5)["runtime"]["execution_counts"],
                         {"queued":0,"running":0,"succeeded":3,"failed":0})
        with sqlite3.connect(self.v5) as db:
            self.assertEqual(json.loads(db.execute("SELECT result_json FROM agent_plan_execution WHERE task_id=?",
                (self.mapping["z"],)).fetchone()[0]),{"count":3,"limit":100,"may_have_more":False})
            self.assertEqual(db.execute("SELECT count(*) FROM agent_tasks_v5 WHERE status='queued'").fetchone()[0],4)
            self.assertEqual(db.execute("SELECT count(*) FROM agent_plan_execution").fetchone()[0],3)
            with self.assertRaises(sqlite3.IntegrityError):db.execute("UPDATE agent_tasks_v5 SET priority=0")
            with self.assertRaises(sqlite3.IntegrityError):db.execute("DELETE FROM agent_plan_execution")
        self.assertEqual([fingerprint(p) for p in (self.v0,self.v2,self.v3)],self.before)
        self.assertEqual(fingerprint(self.v4),self.v4before)

    def test_due_gate_and_separate_explicit_resume(self):
        activation=datetime(2027,1,14,tzinfo=timezone.utc)
        self.activate(now=activation)
        self.assertEqual(self.run_steps(now=activation)["executed"],0)
        first_due=datetime(2027,1,15,7,tzinfo=timezone.utc)
        self.assertEqual(self.run_steps(now=first_due)["events"],[{"task_id":self.mapping["a"],"status":"succeeded"}])
        self.assertEqual(self.run_steps(now=first_due)["executed"],0)
        second_due=first_due+timedelta(hours=1,minutes=30)
        with self.assertRaises(RuntimeConflict):self.run_steps(ToolRegistry(lambda _:1),now=second_due,confirm=False)
        self.assertEqual(self.run_steps(ToolRegistry(lambda _:1),now=second_due)["events"],
            [{"task_id":self.mapping["b"],"status":"succeeded"},{"task_id":self.mapping["z"],"status":"succeeded"}])

    def test_failed_predecessor_blocks_dependent_but_independent_completes(self):
        v4,v5=self.root/"alternate4",self.root/"alternate5"
        self.prepare(plan(step("a",tool="memory.search_count",args={"query":SECRET}),
                          step("b"),step("c",parents=["a"])),v4,v5)
        self.activate(v5)
        registry=ToolRegistry(lambda _:(_ for _ in ()).throw(RuntimeError(SECRET)))
        result=self.run_steps(registry,v5)
        self.assertEqual([(x["task_id"],x["status"]) for x in result["events"]],
                         [(self.mapping["a"],"failed"),(self.mapping["b"],"succeeded")])
        self.assertNotIn(SECRET,json.dumps(result))
        self.assertEqual({x["step_id"]:x["status"] for x in self.inspect(v5)["steps"]},
                         {"a":"failed","b":"succeeded","c":"queued"})
        self.assertEqual(self.run_steps(registry,v5)["executed"],0)
        self.assertEqual(fingerprint(v4),self.v4before)

    def test_real_kill_running_claim_no_retry_and_explicit_recovery_after_restore(self):
        self.activate();self.run_steps(max_ticks=2)
        marker=self.root/"entered"
        code="""from agent.plan_runtime import run_plan
from agent.tools import ToolRegistry
from datetime import datetime
from pathlib import Path
import sys,time
def block(query):
    Path(sys.argv[5]).write_text('entered')
    time.sleep(120)
    return 0
run_plan(sys.argv[1],sys.argv[2],sys.argv[3],ToolRegistry(block),confirm=True,now=datetime.fromisoformat(sys.argv[4]))
"""
        child=subprocess.Popen([sys.executable,"-c",code,str(self.v5),self.pid,self.digest,NOW.isoformat(),str(marker)],
                               env=env_for(self.root,AGENT_DB_PATH=str(self.v3)),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if marker.exists():break
                if child.poll() is not None:self.fail("Synthetic worker exited before claim")
                time.sleep(.025)
            self.assertTrue(marker.exists())
            with self.assertRaises(ValueError):self.run_steps(ToolRegistry(lambda _:0))
        finally:
            if child.poll() is None:child.kill()
            child.wait(timeout=5)
        running=next(x for x in self.inspect()["steps"] if x["step_id"]=="z")
        self.assertEqual(running["status"],"running")
        self.assertEqual(self.run_steps(ToolRegistry(lambda _:self.fail("must not retry")))["executed"],0)
        mem=self.root/"memory.db";MemoryStore(mem)
        bundle=self.root/"bundle";report=export_bundle(mem,bundle,None,self.v5)
        self.assertEqual((report["format_version"],report["agent_schema_version"]),(6,5))
        self.assertEqual(report["agent_plan_runtime"]["execution_counts"]["running"],1)
        self.assertNotIn(SECRET,json.dumps(report))
        restored=self.root/"restored";self.assertEqual(restore_bundle(bundle,restored),report)
        dest=restored/"agent.sqlite3";self.assertEqual(self.inspect(dest),self.inspect())
        self.assertEqual(self.run_steps(ToolRegistry(lambda _:self.fail("must not retry")),dest)["executed"],0)
        with self.assertRaises(RuntimeConflict):resolve_interrupted(dest,self.pid,self.digest,running["task_id"],running["started_at"],confirm_worker_stopped=True,now=NOW)
        with self.assertRaises(RuntimeConflict):resolve_interrupted(dest,self.pid,self.digest,running["task_id"],running["started_at"],now=NOW+timedelta(minutes=16))
        resolved=resolve_interrupted(dest,self.pid,self.digest,running["task_id"],running["started_at"],confirm_worker_stopped=True,now=NOW+timedelta(minutes=16))
        self.assertEqual(resolved,{"task_id":running["task_id"],"status":"failed","retry_scheduled":False})
        self.assertEqual(self.run_steps(path=dest,now=NOW+timedelta(minutes=16))["executed"],0)
        self.assertEqual(next(x for x in self.inspect()["steps"] if x["step_id"]=="z")["status"],"running")

    def test_cli_memory_copy_owner_scope_and_no_payload_output(self):
        v4,v5=self.root/"past4",self.root/"past5"
        self.prepare(plan(step("a",tool="memory.search_count",args={"query":"synthetic %"},due="2020-01-01T00:00:00Z")),v4,v5)
        source=self.root/"source-memory.db";store=MemoryStore(source)
        store.create_profile("other","Other")
        store.add_item("sergio","fact","synthetic %","x")
        store.add_item("sergio","fact","synthetic ordinary","x")
        store.add_item("other","fact","synthetic %","x")
        archived=store.add_item("sergio","fact","synthetic % archived","x")
        store.archive_item(archived,changed_by="sergio")
        bundle=self.root/"memory-copy";export_bundle(source,bundle,None);mem=bundle/"memory.sqlite3"
        before=fingerprint(mem);source_before=fingerprint(source)
        env=env_for(self.root,AGENT_DB_PATH=str(self.v3))
        cmd=[sys.executable,"-m","agent.plan_runtime","--queue",str(v5),"--plan-id",self.pid,"--intent-sha256",self.digest]
        subprocess.run(cmd+["activate","--confirm-activation"],env=env,capture_output=True,check=True)
        refused=subprocess.run(cmd+["run","--max-ticks","8"],env=env,capture_output=True)
        self.assertNotEqual(refused.returncode,0)
        run=subprocess.run(cmd+["run","--confirm-local-run","--memory-copy",str(mem)],env=env,capture_output=True,check=True)
        self.assertNotIn(b"synthetic",run.stdout)
        with sqlite3.connect(v5) as db:
            result=json.loads(db.execute("SELECT result_json FROM agent_plan_execution").fetchone()[0])
        self.assertEqual(result,{"count":1,"limit":100,"may_have_more":False})
        self.assertEqual(fingerprint(mem),before)
        self.assertEqual(fingerprint(source),source_before)
        with patch("backend.config.MEMORY_DB_PATH",mem):
            with self.assertRaises(ValueError):offline_memory_registry(mem,v5)

    def test_old_runtime_refusal_path_guards_and_exact_manifest(self):
        before=fingerprint(self.v5)
        for path in (self.v0,self.v2,self.v3,self.v4,self.root/"missing"):
            with self.assertRaises((ValueError,OSError)):self.run_steps(path=path)
        with self.assertRaises(ValueError):TaskStore(self.v5)
        with self.assertRaises(ValueError):enqueue_staged_plan(self.v5,sample(),expected_digest=self.digest,confirm=True)
        with patch("backend.config.AGENT_DB_PATH",self.v5):
            with self.assertRaises(ValueError):self.activate()
        with local_api(env_for(self.root,AGENT_DB_PATH=str(self.v5))) as port:
            for url in ("/agent/tasks","/agent/worker/status","/agent/notifications/page"):
                self.assertEqual(request(port,url)[0],503)
        self.assertEqual(fingerprint(self.v5),before)
        self.assertFalse((self.root/"missing").exists())
        for budget in (str(self.v5),str(self.v5)+"-journal"):
            with patch.dict("os.environ",{"AI_REMOTE_DURABLE_BUDGET_PATH":budget}):
                with self.assertRaises(ValueError):self.activate()
        self.assertEqual(fingerprint(self.v5),before)
        for stage,source,suffix in ((stage_plan_ledger,self.v3,"4"),(stage_plan_runtime,self.v4,"5")):
            target=self.root/("budget-protected-"+suffix)
            for budget in (str(target),str(target)+"-wal"):
                with patch.dict("os.environ",{"AI_REMOTE_DURABLE_BUDGET_PATH":budget}):
                    with self.assertRaises(ValueError):stage(source,target)
                self.assertFalse(target.exists())
                self.assertFalse(Path(budget).exists())
        with patch.dict("os.environ",{"AI_REMOTE_DURABLE_BUDGET_PATH":str(self.v4)}):
            with self.assertRaises(ValueError):enqueue_staged_plan(self.v4,sample(),expected_digest=self.digest,confirm=True)
        self.assertEqual(fingerprint(self.v4),self.v4before)
        self.activate();self.run_steps(max_ticks=1)
        mem=self.root/"memory.db";MemoryStore(mem)
        bundle=self.root/"bundle";report=export_bundle(mem,bundle,None,self.v5)
        manifest=bundle/"manifest.json"
        for invalid in ({**report,"format_version":5},{**report,"agent_schema_version":4},
                        {**report,"agent_plan_runtime":{**report["agent_plan_runtime"],"activated_plan_count":True}}):
            manifest.write_text(json.dumps(invalid))
            with self.assertRaises(ValueError):verify_bundle(bundle)
        old=export_bundle(mem,self.root/"old",None,self.v4)
        self.assertEqual(old["format_version"],5);self.assertNotIn("agent_plan_runtime",old)
        self.assertEqual(verify_bundle(self.root/"old"),old)
        # Keep the exact trigger/schema after corrupting a terminal result,
        # then rehash. Semantic verification must still refuse it.
        with sqlite3.connect(bundle/"agent.sqlite3") as db:
            prior=db.execute("SELECT result_json FROM agent_plan_execution WHERE status='succeeded'").fetchone()[0]
            db.execute("DROP TRIGGER agent_plan_execution_transition")
            db.execute("UPDATE agent_plan_execution SET result_json=? WHERE status='succeeded'",('{"utc":"not-time"}',))
            db.execute(TRIGGERS["agent_plan_execution_transition"])
        report["files"]["agent.sqlite3"]=hashlib.sha256((bundle/"agent.sqlite3").read_bytes()).hexdigest()
        manifest.write_text(json.dumps(report))
        with self.assertRaises(ValueError):restore_bundle(bundle,self.root/"bad-restore")
        self.assertFalse((self.root/"bad-restore").exists())
        with sqlite3.connect(bundle/"agent.sqlite3") as db:
            db.execute("DROP TRIGGER agent_plan_execution_transition")
            db.execute("UPDATE agent_plan_execution SET result_json=? WHERE status='succeeded'",(prior,))
        report["files"]["agent.sqlite3"]=hashlib.sha256((bundle/"agent.sqlite3").read_bytes()).hexdigest()
        manifest.write_text(json.dumps(report))
        with self.assertRaises(ValueError):verify_bundle(bundle)


if __name__=="__main__":
    unittest.main()
