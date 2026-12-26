"""Synthetic local finite scheduler CLI: no implicit activation, replay or data access."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

from agent.local_service import automatic_worker_lock
from agent.plan_ledger import enqueue_staged_plan
from agent.plan_runtime import activate_plan,inspect_plan
from agent.plans import validate_plan_draft
from agent.queue_controls import stage_queue_controls,stage_queue_dependencies,stage_plan_ledger,stage_plan_runtime
from agent.tasks import TaskStore
from memory.recovery import export_bundle
from memory.sqlite_store import MemoryStore
from test_agent_controls import fingerprint
from test_agent_plans import plan,step,SECRET
from test_http_integration import env_for

PAST="2020-01-01T00:00:00Z"


class PlanSchedulerTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.v0,self.v2,self.v3,self.v4,self.v5=[self.root/f"agent{v}.db" for v in (0,2,3,4,5)]
        TaskStore(self.v0)
        stage_queue_controls(self.v0,self.v2);stage_queue_dependencies(self.v2,self.v3)
        stage_plan_ledger(self.v3,self.v4)
        value=plan(step("a",priority=2,due=PAST),
                   step("b",tool="memory.search_count",args={"query":SECRET},due=PAST,parents=["a"]),
                   step("c",priority=0,due=PAST),
                   step("d",priority=0,due=PAST,parents=["b"]),
                   step("future",due="2099-01-01T00:00:00Z"))
        self.pid=value["plan_id"];self.digest=validate_plan_draft(value)["intent_sha256"]
        self.mapping=enqueue_staged_plan(self.v4,value,expected_digest=self.digest,confirm=True)["task_ids"]
        stage_plan_runtime(self.v4,self.v5)
        self.source=self.root/"source.db";store=MemoryStore(self.source)
        store.add_item("sergio","fact",SECRET,"synthetic")
        bundle=self.root/"memory-copy";export_bundle(self.source,bundle,None);self.mem=bundle/"memory.sqlite3"
        self.originals={p:fingerprint(p) for p in (self.v0,self.v2,self.v3,self.v4,self.source,self.mem)}
        self.env=env_for(self.root,AGENT_DB_PATH=str(self.v3))

    def tearDown(self):
        for p,value in self.originals.items():self.assertEqual(fingerprint(p),value)

    def cli(self,*,queue=None,digest=None,ticks="1",interval="5",confirm=True,memory=True,extra=()):
        cmd=[sys.executable,"-m","agent.plan_scheduler","--queue",str(queue or self.v5),
             "--plan-id",self.pid,"--intent-sha256",digest or self.digest,
             "--interval-seconds",interval,"--max-ticks",ticks]
        if confirm:cmd.append("--confirm-local-scheduler")
        if memory:cmd.extend(("--memory-copy",str(self.mem)))
        return cmd+list(extra)

    def run_cli(self,*,env=None,**kwargs):
        return subprocess.run(self.cli(**kwargs),env=env or self.env,capture_output=True,timeout=12)

    def activate(self):
        activate_plan(self.v5,self.pid,self.digest,confirm=True)

    def states(self):
        return {row["step_id"]:row["status"] for row in inspect_plan(self.v5,self.pid,self.digest)["steps"]}

    def assert_refused(self,result):
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(result.stdout,b"")
        self.assertNotIn(SECRET.encode(),result.stderr)
        self.assertNotIn(str(self.root).encode(),result.stderr)

    def assert_report(self,result,*,ticks,succeeded,failed=0,idle=0,stopped=False):
        self.assertEqual((result.returncode,result.stderr),(0,b""))
        self.assertEqual(json.loads(result.stdout),{"plan_id":self.pid,"ticks":ticks,
            "succeeded":succeeded,"failed":failed,"idle":idle,"stopped":stopped,"execution_bounded":True})
        self.assertNotIn(SECRET.encode(),result.stdout)

    def test_refusals_do_not_create_activate_or_claim(self):
        before=fingerprint(self.v5)
        for kwargs in ({"confirm":False},{"digest":"0"*64},{"ticks":"121"},{"interval":"4"},
                       {"ticks":"120","interval":"120"},{"queue":self.v4},
                       {"queue":self.root/"missing.db"},{},{"extra":("--private="+SECRET,)}):
            self.assert_refused(self.run_cli(**kwargs))
        self.assertEqual(fingerprint(self.v5),before)
        self.assertFalse(Path(str(self.v5)+".worker.lock").exists())
        self.assertFalse((self.root/"missing.db").exists())
        self.activate();before=fingerprint(self.v5)
        self.assert_refused(self.run_cli(memory=False))
        self.assert_refused(self.run_cli(memory=False,extra=("--memory-copy",str(self.v5))))
        for key in ("SESSION_DB_PATH","AGENT_PLAN_RUNTIME_PATH","AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH",
                    "AI_REMOTE_DURABLE_BUDGET_PATH"):
            self.assert_refused(self.run_cli(env={**self.env,key:str(self.v5)}))
        self.assert_refused(self.run_cli(env={**self.env,"AGENT_PLAN_RUNTIME_PATH":str(self.mem)}))
        self.assertFalse(Path(str(self.v5)+".worker.lock").exists())
        self.assertEqual(fingerprint(self.v5),before)
        with automatic_worker_lock(self.v5):
            self.assert_refused(self.run_cli())
        self.assertEqual(fingerprint(self.v5),before)
        lock=Path(str(self.v5)+".worker.lock")
        lock.unlink()  # synthetic fixture, no process currently holds the lock
        lock.symlink_to(self.mem)
        self.assert_refused(self.run_cli())
        self.assertTrue(lock.is_symlink())
        lock.unlink()
        self.assertEqual(fingerprint(self.v5),before)

    def test_finite_two_tick_schedule_runs_without_manual_intervention(self):
        self.activate()
        self.assert_report(self.run_cli(ticks="2"),ticks=2,succeeded=2)
        self.assertEqual(self.states(),{"a":"succeeded","b":"succeeded","c":"queued","d":"queued","future":"queued"})

    def test_real_cli_sigterm_restart_due_and_dependency_gates(self):
        self.activate()
        child=subprocess.Popen(self.cli(ticks="10"),env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:
            for _ in range(100):
                if self.states()["a"]=="succeeded":break
                if child.poll() is not None:self.fail("scheduler exited early")
                time.sleep(.025)
            self.assertEqual(self.states()["a"],"succeeded")
            child.terminate()
            out,err=child.communicate(timeout=5)
            self.assert_report(subprocess.CompletedProcess([],child.returncode,out,err),
                               ticks=1,succeeded=1,stopped=True)
        finally:
            if child.poll() is None:child.kill()
            child.communicate()
        self.assertEqual(self.states(),{"a":"succeeded","b":"queued","c":"queued","d":"queued","future":"queued"})
        self.assert_report(self.run_cli(),ticks=1,succeeded=1)
        self.assertEqual(self.states()["b"],"succeeded")
        self.assert_report(self.run_cli(),ticks=1,succeeded=1)
        self.assert_report(self.run_cli(),ticks=1,succeeded=1)
        self.assert_report(self.run_cli(),ticks=1,succeeded=0,idle=1)
        self.assertEqual(self.states(),{"a":"succeeded","b":"succeeded","c":"succeeded","d":"succeeded","future":"queued"})
        with sqlite3.connect(self.v5) as db:
            report=json.loads(db.execute("SELECT result_json FROM agent_plan_execution WHERE task_id=?",
                                         (self.mapping["b"],)).fetchone()[0])
        self.assertEqual(report,{"count":1,"limit":100,"may_have_more":False})

    def test_real_kill_running_claim_no_replay_by_scheduler(self):
        self.activate();self.assert_report(self.run_cli(),ticks=1,succeeded=1)
        code="""from agent.plan_runtime import run_plan
from agent.tools import ToolRegistry
import sys,time
def block(query):
    time.sleep(120)
    return 0
run_plan(sys.argv[1],sys.argv[2],sys.argv[3],ToolRegistry(block),confirm=True)
"""
        child=subprocess.Popen([sys.executable,"-c",code,str(self.v5),self.pid,self.digest],
                               env=self.env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if self.states()["b"]=="running":break
                if child.poll() is not None:self.fail("fixture exited before claim")
                time.sleep(.025)
            self.assertEqual(self.states()["b"],"running")
            self.assert_refused(self.run_cli())
        finally:
            if child.poll() is None:child.kill()
            child.wait(timeout=5)
        before=inspect_plan(self.v5,self.pid,self.digest)["steps"][1]
        self.assert_report(self.run_cli(),ticks=1,succeeded=1)
        self.assert_report(self.run_cli(),ticks=1,succeeded=0,idle=1)
        self.assertEqual(inspect_plan(self.v5,self.pid,self.digest)["steps"][1],before)
        self.assertEqual(self.states(),{"a":"succeeded","b":"running","c":"succeeded","d":"queued","future":"queued"})


if __name__=="__main__":
    unittest.main()
