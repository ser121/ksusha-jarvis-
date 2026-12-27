"""Only synthetic local queue data; no external tools, services or worker install."""
import concurrent.futures
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

from agent.backup import verify_agent_backup
from agent.queue_controls import stage_queue_controls
from agent.queue_schema import CREATE_LEGACY, CREATE_DUE_INDEX
from agent.tasks import TaskStore
from agent.tools import ToolRegistry
from memory.recovery import export_bundle, restore_bundle, verify_bundle
from memory.sqlite_store import MemoryStore

NOW = datetime(2026,12,25,12,tzinfo=timezone.utc)

def fingerprint(path):
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
            (path,Path(str(path)+"-wal"),Path(str(path)+"-journal")) if p.exists() and (p==path or p.stat().st_size)}


class AgentControlTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.legacy=self.root/"legacy.sqlite3"
        self.v2=self.root/"staged.sqlite3"
        # Construct SQL exactly as the prior worker did (IF NOT EXISTS).
        with sqlite3.connect(self.legacy) as db:
            db.execute(CREATE_LEGACY.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS",1))
            db.execute(CREATE_DUE_INDEX.replace("CREATE INDEX", "CREATE INDEX IF NOT EXISTS",1))
        self.old=TaskStore(self.legacy)
        self.seed=self.old.schedule("clock.now",{},NOW,now=NOW)
        self.original=fingerprint(self.legacy)
        stage_queue_controls(self.legacy,self.v2)
        self.q=TaskStore(self.v2)

    def update(self,task,priority=0,paused=False,revision=0,confirm=True):
        return self.q.set_control(task["id"],priority=priority,paused=paused,
                                  expected_revision=revision,confirm=confirm)

    def test_explicit_new_staging_and_legacy_refusal(self):
        self.assertEqual(self.old.control_capability(),{"enabled":False,"migration_required":True})
        self.assertEqual(self.q.control_capability(),{"enabled":True,"migration_required":False})
        self.assertEqual(self.q.get(self.seed["id"]),{**self.seed,"priority":0,"paused":False,"control_revision":0})
        self.assertEqual(fingerprint(self.legacy),self.original)
        self.assertEqual(self.v2.stat().st_mode & 0o777,0o600)
        with self.assertRaises(ValueError):
            self.old.set_control(self.seed["id"],priority=2,paused=True,expected_revision=0,confirm=True)
        for src,dest in ((self.legacy,self.legacy),(self.legacy,self.v2),(self.v2,self.root/"v3")):
            with self.assertRaises((ValueError,FileExistsError)):
                stage_queue_controls(src,dest)
        sidecar=self.root/"orphan.sqlite3-wal"
        sidecar.write_bytes(b"synthetic existing sidecar")
        with self.assertRaises(ValueError):
            stage_queue_controls(self.legacy,self.root/"orphan.sqlite3")
        self.assertEqual(sidecar.read_bytes(),b"synthetic existing sidecar")
        self.assertEqual(fingerprint(self.legacy),self.original)

    def test_older_binary_cannot_write_or_claim_control_queue(self):
        self.update(self.seed,2,True)
        before=self.q.list()
        with sqlite3.connect(self.v2) as db:
            # Simulate the legacy SQL paths directly; compatibility view is
            # read-only, including queued task claims, not a bypass.
            for sql in ("UPDATE agent_tasks SET status='running' WHERE status='queued'",
                        "UPDATE agent_tasks SET status='cancelled' WHERE status='queued'",
                        "INSERT INTO agent_tasks(id,tool,arguments_json,due_at,status,created_at) VALUES('x','clock.now','{}','x','queued','x')"):
                with self.assertRaises(sqlite3.DatabaseError):
                    db.execute(sql)
        self.assertEqual(self.q.list(),before)
        self.assertIsNone(self.q.claim_due(now=NOW))

    def test_priorities_due_times_and_one_hour_aging(self):
        self.update(self.seed,1)
        high=self.q.schedule("clock.now",{},NOW,now=NOW)
        self.update(high,2)
        future=self.q.schedule("clock.now",{},NOW+timedelta(minutes=1),now=NOW)
        self.update(future,2)
        old=self.q.schedule("clock.now",{},NOW-timedelta(hours=2),now=NOW-timedelta(hours=2))
        for expected in (old,high,self.seed):
            self.assertEqual(self.q.run_one(ToolRegistry(),now=NOW)["id"],expected["id"])
        self.assertIsNone(self.q.claim_due(now=NOW))
        self.assertEqual(self.q.claim_due(now=NOW+timedelta(minutes=1))["id"],future["id"])

    def test_pause_resume_cas_and_terminal_guards(self):
        paused=self.update(self.seed,2,True)
        self.assertEqual((paused["paused"],paused["priority"],paused["control_revision"]),(True,2,1))
        self.assertIsNone(TaskStore(self.v2).claim_due(now=NOW))
        for arguments in (dict(priority=2,paused=False,revision=0),dict(priority=2,paused=True,revision=1),
                          dict(priority=True,paused=False,revision=1),dict(priority=3,paused=False,revision=1),
                          dict(priority=0,paused=0,revision=1),dict(priority=0,paused=False,revision=True),
                          dict(priority=0,paused=False,revision=1,confirm=1)):
            with self.assertRaises(ValueError):self.update(self.seed,**arguments)
        with self.assertRaises(KeyError):self.update({"id":"missing"})
        resumed=self.update(self.seed,2,False,1)
        self.assertEqual(resumed["control_revision"],2)
        running=self.q.claim_due(now=NOW)
        self.assertEqual(running["id"],self.seed["id"])
        with self.assertRaises(ValueError):self.update(self.seed,0,True,2)
        done=self.q.finish(running["id"],result={"synthetic":True})
        self.assertEqual(done["control_revision"],2)
        with self.assertRaises(ValueError):self.update(self.seed,0,False,2)

    def test_cancel_paused_and_reminders_remain_unpaused(self):
        self.update(self.seed,2,True)
        cancelled=self.q.cancel(self.seed["id"])
        self.assertEqual((cancelled["status"],cancelled["paused"],cancelled["control_revision"]),("cancelled",False,2))
        high=self.q.schedule("clock.now",{},NOW,now=NOW)
        self.update(high,2)
        r=self.q.schedule("reminder.local",{"text":"Synthetic"},NOW,now=NOW-timedelta(minutes=1))
        with self.assertRaises(ValueError):self.update(r,0,True)
        with self.assertRaises(ValueError):self.update(r,2,False)
        self.assertEqual(self.q.list_reminders(now=NOW)["due_queued"],1)
        self.assertEqual(self.q.run_one(ToolRegistry(),now=NOW)["id"],r["id"])
        self.assertEqual(self.q.run_one(ToolRegistry(),now=NOW)["id"],high["id"])

    def test_claim_vs_pause_and_concurrent_cas(self):
        barrier=threading.Barrier(2)
        def pause():
            barrier.wait(timeout=5)
            try:return self.update(self.seed,1,True)
            except ValueError:return None
        def claim():
            barrier.wait(timeout=5)
            return self.q.claim_due(now=NOW)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            p,c=pool.submit(pause),pool.submit(claim)
            paused,claimed=p.result(timeout=10),c.result(timeout=10)
        self.assertNotEqual(paused is None,claimed is None)
        second=self.q.schedule("clock.now",{},NOW,now=NOW)
        def update(_):
            try:return self.update(second,2,True)
            except ValueError:return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(update,range(8)))
        self.assertEqual(sum(r is not None for r in results),1)
        self.assertEqual(self.q.get(second["id"])["control_revision"],1)
        self.update(second,2,False,1)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda _: self.q.claim_due(now=NOW),range(8)))
        self.assertEqual([r["id"] for r in results if r is not None],[second["id"]])

    def test_restore_exact_control_state_and_legacy_manifest_still_valid(self):
        self.update(self.seed,2,True)
        memory=self.root/"memory.sqlite3"
        MemoryStore(memory)
        old=export_bundle(memory,self.root/"old",None,self.legacy)
        self.assertEqual(old["format_version"],2)
        self.assertEqual(verify_bundle(self.root/"old"),old)
        before=self.q.list()
        bundle=self.root/"backup";report=export_bundle(memory,bundle,None,self.v2)
        self.assertEqual(report["format_version"],3)
        self.assertEqual(report["agent_schema_version"],2)
        self.assertEqual(report["agent_controls"],{"priority_counts":{"0":0,"1":0,"2":1},"paused_count":1})
        restore_bundle(bundle,self.root/"restored")
        restored=TaskStore(self.root/"restored"/"agent.sqlite3")
        self.assertEqual(restored.list(),before)
        self.assertIsNone(restored.run_one(ToolRegistry(),now=NOW))
        restored.set_control(self.seed["id"],priority=2,paused=False,expected_revision=1,confirm=True)
        self.assertEqual(restored.run_one(ToolRegistry(),now=NOW)["id"],self.seed["id"])
        self.assertEqual(self.q.list(),before)
        self.assertEqual(fingerprint(self.legacy),self.original)
        manifest=bundle/"manifest.json"
        manifest.write_text(json.dumps({**report,"format_version":2}))
        with self.assertRaises(ValueError):verify_bundle(bundle)
        manifest.write_text(json.dumps({**report,"agent_controls":{**report["agent_controls"],"paused_count":True}}))
        with self.assertRaises(ValueError):verify_bundle(bundle)

    def test_schema_or_control_tampering_refused(self):
        with sqlite3.connect(self.v2) as db:
            db.execute("PRAGMA ignore_check_constraints=ON")
            db.execute("UPDATE agent_tasks_v2 SET priority=9")
        with self.assertRaises(ValueError):verify_agent_backup(self.v2)
        with self.assertRaises(ValueError):self.q.claim_due(now=NOW)
        with sqlite3.connect(self.v2) as db:
            db.execute("DROP VIEW agent_tasks")
            db.execute("CREATE VIEW agent_tasks AS SELECT * FROM agent_tasks_v2")
        with self.assertRaises(ValueError):TaskStore(self.v2)
        with self.assertRaises(ValueError):verify_agent_backup(self.v2)

    def test_failure_during_staging_does_not_replace_source(self):
        failed=self.root/"failed.sqlite3"
        with patch("agent.queue_controls.install_controls",side_effect=RuntimeError("synthetic DDL failure")):
            with self.assertRaises(RuntimeError):stage_queue_controls(self.legacy,failed)
        self.assertFalse(failed.exists())
        self.assertEqual(fingerprint(self.legacy),self.original)


    def test_existing_http_and_explicit_runner_honor_confirmed_staged_control(self):
        from test_http_integration import env_for, local_api, request
        self.update(self.seed,2,True)
        with local_api(env_for(self.root, AGENT_DB_PATH=str(self.v2))) as port:
            self.assertEqual(request(port,"/agent/tasks",auth=False)[0],401)
            code,_,tasks=request(port,"/agent/tasks")
            self.assertEqual(code,200)
            self.assertEqual(tasks,[self.q.get(self.seed["id"])])
            self.assertEqual(request(port,"/agent/tasks/run-one",method="POST")[2],{"status":"idle"})
            self.assertEqual(request(port,"/agent/tasks",method="POST",
                body={"tool":"clock.now","arguments":{},"priority":2})[0],422)
            url="/agent/tasks/"+self.seed["id"]+"/control"
            body={"priority":1,"paused":False,"expected_revision":1,"confirm":True}
            self.assertEqual(request(port,url,method="POST",body=body,auth=False)[0],401)
            self.assertEqual(request(port,url,method="POST",body={**body,"expected_revision":0})[0],409)
            self.assertEqual(self.q.get(self.seed["id"])["control_revision"],1)
            code,_,meta=request(port,url,method="POST",body=body)
            self.assertEqual((code,meta["priority"],meta["paused"],meta["control_revision"]),(200,1,False,2))
            result=request(port,"/agent/tasks/run-one",method="POST")[2]
            self.assertEqual((result["id"],result["status"],result["control_revision"]),(self.seed["id"],"succeeded",2))
        self.assertEqual(fingerprint(self.legacy),self.original)
