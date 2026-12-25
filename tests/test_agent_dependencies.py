"""Synthetic local dependency DAG tests; no new tools, provider, or deployment."""
import concurrent.futures
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
import uuid

from agent.backup import verify_agent_backup
from agent.queue_controls import stage_queue_controls,stage_queue_dependencies
from agent.tasks import TaskStore
from agent.tools import ToolRegistry
from agent.dependency_graph import MAX_EDGES,MAX_PREDECESSORS,read_graph
from memory.recovery import export_bundle,restore_bundle,verify_bundle
from memory.sqlite_store import MemoryStore
from memory.folders import create_folder_staging
from memory.links import create_link_staging
from memory.attachments import create_attachment_staging
from test_agent_controls import fingerprint

NOW=datetime(2026,12,25,12,tzinfo=timezone.utc)

class DependencyTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.legacy=self.root/"legacy.sqlite3";self.v2=self.root/"v2.sqlite3";self.v3=self.root/"v3.sqlite3"
        self.old=TaskStore(self.legacy)
        self.seed=self.old.schedule("clock.now",{},NOW,now=NOW)
        self.legacy_before=fingerprint(self.legacy)
        stage_queue_controls(self.legacy,self.v2)
        self.controls=TaskStore(self.v2)
        self.controls.set_control(self.seed["id"],priority=1,paused=True,expected_revision=0,confirm=True)
        self.v2_before=fingerprint(self.v2)
        stage_queue_dependencies(self.v2,self.v3)
        self.q=TaskStore(self.v3)

    def task(self,*,tool="clock.now",due=NOW):
        args={} if tool=="clock.now" else {"query":"synthetic"} if tool=="memory.search_count" else {"text":"Synthetic"}
        return self.q.schedule(tool,args,due,now=NOW-timedelta(minutes=1))

    def control(self,t,priority=0,paused=True):
        return self.q.set_control(t["id"],priority=priority,paused=paused,expected_revision=t["control_revision"],confirm=True)

    def deps(self,t,predecessors,**kwargs):
        return self.q.set_dependencies(t["id"],predecessor_ids=[p["id"] for p in predecessors],
            expected_revision=kwargs.pop("expected_revision",t["control_revision"]),confirm=kwargs.pop("confirm",True),**kwargs)

    def test_explicit_v3_staging_and_prior_queues_unchanged(self):
        self.assertEqual(self.old.dependency_capability(),{"enabled":False,"migration_required":True})
        self.assertEqual(self.controls.dependency_capability(),{"enabled":False,"migration_required":True})
        self.assertEqual(self.q.dependency_capability(),{"enabled":True,"migration_required":False})
        self.assertTrue(self.q.control_capability()["enabled"])
        self.assertEqual(self.q.get(self.seed["id"]),{**self.controls.get(self.seed["id"]),"dependencies":[],"dependency_state":"ready"})
        self.assertEqual(self.v3.stat().st_mode & 0o777,0o600)
        # A stale V2 writer's SQL cannot target the renamed writable table.
        with sqlite3.connect(self.v3) as db:
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("UPDATE agent_tasks_v2 SET status='running' WHERE status='queued'")
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("UPDATE agent_tasks SET status='running' WHERE status='queued'")
        for store in (self.old,self.controls):
            with self.assertRaises(ValueError):
                store.set_dependencies(self.seed["id"],predecessor_ids=[],expected_revision=1,confirm=True)
        for source,target in ((self.v2,self.v2),(self.v2,self.v3),(self.legacy,self.root/"wrong"),(self.v3,self.root/"v4")):
            with self.assertRaises((ValueError,FileExistsError)):
                stage_queue_dependencies(source,target)
        self.assertEqual(fingerprint(self.legacy),self.legacy_before)
        self.assertEqual(fingerprint(self.v2),self.v2_before)

    def test_dag_claims_predecessors_before_high_priority_dependent(self):
        # Even aged high priority dependent waits on two lower-priority predecessors.
        target=self.control(self.task(due=NOW-timedelta(hours=2)),2)
        one=self.task();two=self.task(tool="memory.search_count")
        target=self.deps(target,[one,two])
        self.assertEqual(target["dependency_state"],"waiting")
        self.assertEqual(target["control_revision"],2)
        self.assertEqual({d["id"] for d in target["dependencies"]},{one["id"],two["id"]})
        target=self.control(target,2,False)
        claimed=self.q.claim_due(now=NOW)
        self.assertIn(claimed["id"],(one["id"],two["id"]))
        claimed2=self.q.claim_due(now=NOW)
        self.assertNotEqual(claimed["id"],claimed2["id"])
        self.assertIn(claimed2["id"],(one["id"],two["id"]))
        self.assertIsNone(self.q.claim_due(now=NOW))
        self.q.finish(claimed["id"],result={"synthetic":True})
        self.assertIsNone(self.q.claim_due(now=NOW))
        self.q.finish(claimed2["id"],result={"synthetic":True})
        self.assertEqual(self.q.get(target["id"])["dependency_state"],"ready")
        self.assertEqual(self.q.run_one(ToolRegistry(),now=NOW)["id"],target["id"])
        self.assertIsNone(self.q.claim_due(now=NOW))

    def test_future_and_failed_cancelled_block_without_auto_retry(self):
        target=self.control(self.task(),2)
        later=self.task(due=NOW+timedelta(hours=1))
        failure=self.task(tool="memory.search_count")
        target=self.control(self.deps(target,[later,failure]),2,False)
        self.assertEqual(self.q.run_one(ToolRegistry(lambda q:(_ for _ in ()).throw(RuntimeError("synthetic"))),now=NOW)["status"],"failed")
        self.assertEqual(self.q.get(target["id"])["dependency_state"],"blocked")
        self.assertIsNone(self.q.claim_due(now=NOW))
        self.q.cancel(later["id"])
        self.assertIsNone(self.q.claim_due(now=NOW+timedelta(hours=2)))
        self.assertEqual(self.q.get(target["id"])["dependency_state"],"blocked")
        # No retry or implicit bypass; deliberate paused CAS replacement required.
        with self.assertRaises(ValueError):self.deps(target,[])
        unblocked=self.deps(self.control(target,2),[])
        self.assertIsNone(self.q.claim_due(now=NOW))
        self.control(unblocked,2,False)
        self.assertEqual(self.q.run_one(ToolRegistry(),now=NOW)["id"],target["id"])
        self.assertEqual(self.q.get(failure["id"])["status"],"failed")

    def test_invalid_inputs_missing_reminder_and_cycles_rollback(self):
        a,b,c=[self.control(self.task()) for _ in range(3)]
        a=self.deps(a,[b]);b=self.deps(b,[c])
        before=self.q.list()
        for target,predecessors,extra,exc in (
            (c,[a],{},ValueError),(a,[a],{},ValueError),(a,[b,b],{},ValueError),
            (a,[b],{},ValueError),(a,[c],{"expected_revision":0},ValueError),
            (a,[c],{"confirm":1},ValueError),(a,[{"id":"x"}],{},ValueError),
            (a,[{"id":str(uuid.uuid4())}],{},KeyError)):
            with self.subTest(target=target["id"],extra=extra),self.assertRaises(exc):
                self.deps(target,predecessors,**extra)
        self.assertEqual(self.q.list(),before)
        reminder=self.task(tool="reminder.local",due=NOW+timedelta(minutes=1))
        with self.assertRaises(ValueError):self.deps(a,[reminder])
        with self.assertRaises(ValueError):self.deps(reminder,[a])
        with self.assertRaises(ValueError):self.deps(a,[{"id":str(uuid.uuid4())} for _ in range(MAX_PREDECESSORS+1)])
        self.assertEqual(self.q.get(a["id"]),a)

    def test_paused_dependency_edit_races_resume_and_concurrent_claim(self):
        target=self.control(self.task(),2);pred=self.control(self.task())
        barrier=threading.Barrier(2)
        def attach():
            barrier.wait(timeout=5)
            try:return self.deps(target,[pred])
            except ValueError:return None
        def resume():
            barrier.wait(timeout=5)
            try:return self.control(target,2,False)
            except ValueError:return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            p,c=pool.submit(attach),pool.submit(resume)
            a,b=p.result(timeout=10),c.result(timeout=10)
        self.assertNotEqual(a is None,b is None)
        current=self.q.get(target["id"])
        if b is not None:
            current=self.deps(self.control(current,2),[pred])
        self.control(current,2,False)
        self.assertIsNone(self.q.claim_due(now=NOW))
        self.control(pred,0,False)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            claims=list(pool.map(lambda _:self.q.claim_due(now=NOW),range(8)))
        self.assertEqual([x["id"] for x in claims if x is not None],[pred["id"]])
        self.q.finish(pred["id"],result={"ok":True})
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            claims=list(pool.map(lambda _:self.q.claim_due(now=NOW),range(8)))
        self.assertEqual([x["id"] for x in claims if x is not None],[target["id"]])

    def test_dependency_limit_and_corrupt_graph_fail_closed(self):
        target=self.control(self.task());pred=self.control(self.task())
        target=self.deps(target,[pred])
        other=self.control(self.task())
        with patch("agent.tasks.MAX_EDGES",1):
            with self.assertRaises(ValueError):self.deps(other,[pred])
        self.assertEqual(self.q.get(other["id"])["dependencies"],[])
        with sqlite3.connect(self.v3) as db:
            db.execute("INSERT INTO agent_dependencies(task_id,predecessor_id) VALUES(?,?)",(pred["id"],target["id"]))
        with self.assertRaises(ValueError):self.q.claim_due(now=NOW)
        with self.assertRaises(ValueError):verify_agent_backup(self.v3)
        with self.assertRaises(ValueError):self.q.list()

    def test_orphan_and_unsupported_endpoint_cannot_claim(self):
        target=self.control(self.task())
        self.control(target,0,False)
        with sqlite3.connect(self.v3) as db:
            # Raw corrupted DB with foreign_keys off cannot be trusted.
            db.execute("INSERT INTO agent_dependencies(task_id,predecessor_id) VALUES(?,?)",
                       (target["id"],str(uuid.uuid4())))
        with self.assertRaises(ValueError):self.q.claim_due(now=NOW)
        with self.assertRaises(ValueError):verify_agent_backup(self.v3)
        with sqlite3.connect(self.v3) as db:
            self.assertEqual(db.execute("SELECT status FROM agent_tasks_v3 WHERE id=?",(target["id"],)).fetchone()[0],"queued")

    def test_backup_manifest_v4_exact_memory_v4_agent_v3_recovery(self):
        memory=self.root/"memory.sqlite3";m2=self.root/"memory2";m3=self.root/"memory3";m4=self.root/"memory4"
        MemoryStore(memory)
        create_folder_staging(memory,m2);create_link_staging(m2,m3);create_attachment_staging(m3,m4)
        t=self.control(self.task(),2);p=self.control(self.task())
        t=self.control(self.deps(t,[p]),2,False)
        before=self.q.list()
        bundle=self.root/"bundle";report=export_bundle(m4,bundle,None,self.v3)
        self.assertEqual(report["format_version"],4)
        self.assertEqual(report["agent_schema_version"],3)
        self.assertEqual(report["agent_dependencies"],{"edge_count":1,"dependent_tasks":1,"queued_waiting":1,"queued_blocked":0})
        old=export_bundle(memory,self.root/"old",None,self.v2)
        self.assertEqual(old["format_version"],3)
        self.assertEqual(verify_bundle(self.root/"old"),old)
        self.assertEqual(restore_bundle(bundle,self.root/"restored"),report)
        restored=TaskStore(self.root/"restored"/"agent.sqlite3")
        self.assertEqual(restored.list(),before)
        self.assertIsNone(restored.claim_due(now=NOW))
        restored.set_control(p["id"],priority=0,paused=False,expected_revision=p["control_revision"],confirm=True)
        self.assertEqual(restored.run_one(ToolRegistry(),now=NOW)["id"],p["id"])
        self.assertEqual(restored.run_one(ToolRegistry(),now=NOW)["id"],t["id"])
        self.assertEqual(self.q.list(),before)
        self.assertEqual(fingerprint(self.legacy),self.legacy_before)
        self.assertEqual(fingerprint(self.v2),self.v2_before)
        manifest=bundle/"manifest.json"
        for invalid in ({**report,"format_version":3},
                        {**report,"agent_dependencies":{**report["agent_dependencies"],"edge_count":True}},
                        {**report,"agent_dependencies":{**report["agent_dependencies"],"queued_waiting":0}}):
            manifest.write_text(json.dumps(invalid))
            with self.assertRaises(ValueError):verify_bundle(bundle)

    def test_actual_http_list_and_run_one_respect_dependencies_and_reject_unconfirmed_mutation(self):
        from test_http_integration import env_for,local_api,request
        t=self.control(self.task(),2);p=self.control(self.task())
        t=self.control(self.deps(t,[p]),2,False)
        with local_api(env_for(self.root,AGENT_DB_PATH=str(self.v3))) as port:
            self.assertEqual(request(port,"/agent/tasks",auth=False)[0],401)
            code,_,tasks=request(port,"/agent/tasks")
            self.assertEqual(code,200)
            self.assertEqual(next(x for x in tasks if x["id"]==t["id"])["dependency_state"],"waiting")
            self.assertEqual(request(port,"/agent/tasks/run-one",method="POST")[2],{"status":"idle"})
            self.assertEqual(request(port,"/agent/tasks/"+t["id"]+"/dependencies",method="POST",body={})[0],422)
            self.assertEqual(self.q.get(t["id"])["dependencies"],[{"id":p["id"],"status":"queued"}])
            self.assertEqual(request(port,"/agent/tasks",method="POST",body={"tool":"clock.now","arguments":{},"predecessor_ids":[p["id"]]})[0],422)
            self.control(p,0,False)
            self.assertEqual(request(port,"/agent/tasks/run-one",method="POST")[2]["id"],p["id"])
            self.assertEqual(request(port,"/agent/tasks/run-one",method="POST")[2]["id"],t["id"])

    def test_graph_schema_guard_and_staging_failure(self):
        failed=self.root/"failed.sqlite3"
        with patch("agent.queue_controls.install_dependencies",side_effect=RuntimeError("synthetic")):
            with self.assertRaises(RuntimeError):stage_queue_dependencies(self.v2,failed)
        self.assertFalse(failed.exists())
        self.assertEqual(fingerprint(self.v2),self.v2_before)
        with sqlite3.connect(self.v3) as db:
            db.execute("PRAGMA user_version=2")
        with self.assertRaises(ValueError):TaskStore(self.v3)
        with self.assertRaises(ValueError):verify_agent_backup(self.v3)


    def test_graph_materialization_bounds_real_rows_and_predecessors(self):
        # Build a bounded synthetic corruption fixture directly, never run it.
        with sqlite3.connect(self.v3) as db:
            tasks=[str(uuid.uuid4()) for _ in range(140)]
            now=NOW.isoformat(timespec="microseconds")
            db.executemany("INSERT INTO agent_tasks_v3(id,tool,arguments_json,due_at,status,created_at) VALUES(?,'clock.now','{}',?,'queued',?)",
                           [(task,now,now) for task in tasks])
            db.executemany("INSERT INTO agent_dependencies(task_id,predecessor_id) VALUES(?,?)",
                           [(tasks[0],pred) for pred in tasks[1:MAX_PREDECESSORS+2]])
        with self.assertRaisesRegex(ValueError,"predecessor limit"):
            self.q.claim_due(now=NOW)
        with sqlite3.connect(self.v3) as db:
            db.execute("DELETE FROM agent_dependencies")
            edges=[(t,p) for t in tasks[8:] for p in tasks[:8]]
            self.assertGreater(len(edges),MAX_EDGES)
            db.executemany("INSERT INTO agent_dependencies(task_id,predecessor_id) VALUES(?,?)",edges)
        with self.assertRaisesRegex(ValueError,"edge limit"):
            self.q.claim_due(now=NOW)
        with self.assertRaises(ValueError):verify_agent_backup(self.v3)
