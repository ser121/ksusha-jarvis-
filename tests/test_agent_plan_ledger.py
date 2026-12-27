"""Offline v4 atomic plan ledger, immutable intent and exact backup gates."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

from agent.backup import verify_agent_backup
from agent.plan_ledger import enqueue_staged_plan, verify_plan_ledger, PlanLedgerConflict, TRIGGERS
from agent.plans import validate_plan_draft
from agent.queue_controls import stage_queue_controls,stage_queue_dependencies,stage_plan_ledger
from agent.tasks import TaskStore
from agent.tools import ToolRegistry
from memory.recovery import export_bundle,restore_bundle,verify_bundle
from memory.sqlite_store import MemoryStore
from test_agent_controls import fingerprint
from test_agent_plans import sample,step,SECRET
from test_http_integration import env_for,local_api,request

NOW=datetime(2026,12,25,tzinfo=timezone.utc)


def enqueue(path,data,**extra):
    options={"expected_digest":validate_plan_draft(data)["intent_sha256"],"confirm":True,**extra}
    return enqueue_staged_plan(path,data,**options)


class PlanLedgerTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.v0,self.v2,self.v3,self.v4=[self.root/f"agent{v}.db" for v in (0,2,3,4)]
        source=TaskStore(self.v0)
        source.schedule("clock.now",{},NOW);source.run_one(ToolRegistry(),now=NOW)
        source.schedule("memory.search_count",{"query":SECRET},NOW)
        self.source0=fingerprint(self.v0)
        stage_queue_controls(self.v0,self.v2);self.source2=fingerprint(self.v2)
        stage_queue_dependencies(self.v2,self.v3);self.source3=fingerprint(self.v3)
        self.old=TaskStore(self.v3);self.report=stage_plan_ledger(self.v3,self.v4)

    def test_stage_preserves_earlier_queues_and_runtime_refuses_successor(self):
        self.assertEqual(self.report["schema_version"],4)
        self.assertEqual(self.report["plans"],{"plan_count":0,"step_count":0,"intent_format_version":1})
        with sqlite3.connect(self.v3) as old,sqlite3.connect(self.v4) as new:
            self.assertEqual(old.execute("SELECT * FROM agent_tasks_v3 ORDER BY id").fetchall(),
                             new.execute("SELECT * FROM agent_tasks_v4 ORDER BY id").fetchall())
        before=fingerprint(self.v4)
        with self.assertRaises(ValueError):TaskStore(self.v4)
        self.old.path=self.v4
        with self.assertRaises(sqlite3.Error):self.old.schedule("clock.now",{},NOW)
        with sqlite3.connect(self.v4) as db:
            with self.assertRaises(sqlite3.Error):db.execute("UPDATE agent_tasks SET status='failed'")
        with local_api(env_for(self.root,AGENT_DB_PATH=str(self.v4))) as port:
            for endpoint in ("/agent/tasks","/agent/worker/status","/agent/queue/page","/agent/notifications/page"):
                self.assertEqual(request(port,endpoint)[0],503)
            self.assertEqual(request(port,"/agent/plans/enqueue",method="POST",body=sample())[0],404)
        self.assertEqual(fingerprint(self.v4),before)
        self.assertEqual(fingerprint(self.v0),self.source0)
        self.assertEqual(fingerprint(self.v2),self.source2)
        self.assertEqual(fingerprint(self.v3),self.source3)

    def test_exact_intent_retry_no_duplicates_and_conflict_variants(self):
        data=sample();first=enqueue(self.v4,data)
        self.assertEqual((first["status"],first["paused"],first["execution_enabled"]),("staged_enqueued",True,False))
        self.assertNotIn(SECRET,json.dumps(first));before=fingerprint(self.v4)
        equivalent=validate_plan_draft(data)["draft"];equivalent["steps"].reverse()
        self.assertEqual(enqueue(self.v4,equivalent),{**first,"status":"already_staged"})
        self.assertEqual(fingerprint(self.v4),before);mapping=first["task_ids"]
        with sqlite3.connect(self.v4) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM agent_plan_intents").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT count(*) FROM agent_plan_steps").fetchone()[0],3)
            for tid in mapping.values():
                self.assertEqual(db.execute("SELECT status,paused,started_at,result_json FROM agent_tasks_v4 WHERE id=?",(tid,)).fetchone(),
                                 ("queued",1,None,None))
            self.assertEqual(set(db.execute("SELECT task_id,predecessor_id FROM agent_dependencies_v4")),
                             {(mapping["z"],mapping["a"]),(mapping["z"],mapping["b"]),(mapping["b"],mapping["a"])})
        for key,new in (("priority",2),("due_at","2027-01-15T05:00:01Z"),
                        ("arguments",{"query":"different"}),("predecessor_ids",["b"])):
            changed=sample();changed["steps"][0][key]=new
            with self.assertRaises(PlanLedgerConflict):enqueue(self.v4,changed)
            self.assertEqual(fingerprint(self.v4),before)
        changed=sample();changed["steps"].append(step("extra"))
        with self.assertRaises(PlanLedgerConflict):enqueue(self.v4,changed)
        for kwargs in ({"confirm":False},{"confirm":1},{"expected_digest":"0"*64}):
            with self.assertRaises(PlanLedgerConflict):enqueue(self.v4,data,**kwargs)
        self.assertEqual(fingerprint(self.v4),before)

    def test_concurrent_retries_and_atomic_rollback_limits(self):
        before=fingerprint(self.v4);calls=0
        def fail_final(db):
            nonlocal calls
            calls+=1
            if calls==2:raise ValueError("synthetic post-insert validation failure")
            return verify_plan_ledger(db)
        with patch("agent.plan_ledger.verify_plan_ledger",side_effect=fail_final):
            with self.assertRaises(ValueError):enqueue(self.v4,sample())
        self.assertEqual(calls,2);self.assertEqual(fingerprint(self.v4),before)
        with patch("agent.plan_ledger.MAX_EDGES",2):
            with self.assertRaises(PlanLedgerConflict):enqueue(self.v4,sample())
        self.assertEqual(fingerprint(self.v4),before)
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes=list(pool.map(lambda _:enqueue(self.v4,sample()),range(4)))
        self.assertEqual(sum(x["status"]=="staged_enqueued" for x in outcomes),1)
        self.assertEqual(sum(x["status"]=="already_staged" for x in outcomes),3)
        self.assertTrue(all(x["task_ids"]==outcomes[0]["task_ids"] for x in outcomes))
        before=fingerprint(self.v4);other=sample();other["plan_id"]=str(uuid.uuid4())
        with patch("agent.plan_ledger.MAX_PLANS",1):
            with self.assertRaises(PlanLedgerConflict):enqueue(self.v4,other)
        self.assertEqual(fingerprint(self.v4),before)

    def test_immutable_replace_guards_and_semantic_corruption(self):
        enqueue(self.v4,sample());before=fingerprint(self.v4)
        with sqlite3.connect(self.v4) as db:
            for sql in ("UPDATE agent_plan_intents SET intent_sha256='broken'",
                        "DELETE FROM agent_plan_intents",
                        "INSERT OR REPLACE INTO agent_plan_intents SELECT * FROM agent_plan_intents",
                        "UPDATE agent_plan_steps SET step_id='broken'",
                        "DELETE FROM agent_plan_steps",
                        "INSERT OR REPLACE INTO agent_plan_steps SELECT * FROM agent_plan_steps"):
                with self.assertRaises(sqlite3.IntegrityError):db.execute(sql)
        self.assertEqual(fingerprint(self.v4),before)
        with sqlite3.connect(self.v4) as db:
            db.execute("UPDATE agent_tasks_v4 SET paused=0 WHERE id IN (SELECT task_id FROM agent_plan_steps)")
        with self.assertRaises(ValueError):verify_agent_backup(self.v4)
        with self.assertRaises(ValueError):enqueue(self.v4,sample())
        with sqlite3.connect(self.v4) as db:
            db.execute("UPDATE agent_tasks_v4 SET paused=1 WHERE id IN (SELECT task_id FROM agent_plan_steps)")
            db.execute("DROP TRIGGER agent_plan_intents_no_update")
            db.execute("UPDATE agent_plan_intents SET intent_sha256=?",("0"*64,))
            db.execute(TRIGGERS["agent_plan_intents_no_update"])
        with self.assertRaises(ValueError):verify_agent_backup(self.v4)
        with self.assertRaises(ValueError):enqueue(self.v4,sample())

    def test_manifest_v5_exact_restore_replay_and_rehashed_corruption(self):
        outcome=enqueue(self.v4,sample())
        memory=self.root/"memory.db";MemoryStore(memory)
        bundle=self.root/"bundle";report=export_bundle(memory,bundle,None,self.v4)
        self.assertEqual((report["format_version"],report["agent_schema_version"]),(5,4))
        self.assertEqual(report["agent_plans"],{"plan_count":1,"step_count":3,"intent_format_version":1})
        self.assertNotIn(SECRET,json.dumps(report))
        restored=self.root/"restored";self.assertEqual(restore_bundle(bundle,restored),report)
        self.assertEqual(enqueue(restored/"agent.sqlite3",sample()),{**outcome,"status":"already_staged"})
        with self.assertRaises(ValueError):TaskStore(restored/"agent.sqlite3")
        with self.assertRaises(FileExistsError):restore_bundle(bundle,restored)
        manifest=bundle/"manifest.json"
        for invalid in ({**report,"format_version":4},{**report,"agent_schema_version":3},
                        {**report,"agent_plans":{**report["agent_plans"],"step_count":True}},
                        {**report,"agent_plans":{**report["agent_plans"],"step_count":999}},
                        {**report,"unexpected":"field"}):
            manifest.write_text(json.dumps(invalid))
            with self.assertRaises(ValueError):verify_bundle(bundle)
        for bad in (b'{"format_version":5,'+json.dumps(report).encode()[1:],
                    b'{"agent_plans":null,'+json.dumps(report).encode()[1:],
                    b'{"format_version":NaN}'+b' '*(64*1024)):
            manifest.write_bytes(bad)
            with self.assertRaises(ValueError):verify_bundle(bundle)
        old=export_bundle(memory,self.root/"old",None,self.v3)
        self.assertEqual(old["format_version"],4);self.assertNotIn("agent_plans",old)
        self.assertEqual(verify_bundle(self.root/"old"),old)
        (self.root/"old"/"manifest.json").write_text(json.dumps({**old,"agent_plans":report["agent_plans"]}))
        with self.assertRaises(ValueError):verify_bundle(self.root/"old")
        with sqlite3.connect(bundle/"agent.sqlite3") as db:db.execute("DELETE FROM agent_dependencies_v4")
        report["files"]["agent.sqlite3"]=hashlib.sha256((bundle/"agent.sqlite3").read_bytes()).hexdigest()
        manifest.write_text(json.dumps(report))
        with self.assertRaises(ValueError):restore_bundle(bundle,self.root/"bad-restore")
        self.assertFalse((self.root/"bad-restore").exists())

    def test_local_cli_offline_confirmation_and_path_guards(self):
        data=sample();raw=json.dumps(data).encode();digest=validate_plan_draft(data)["intent_sha256"]
        command=[sys.executable,"-m","agent.plan_ledger","--queue",str(self.v4),"--intent-sha256",digest]
        env=env_for(self.root,AGENT_DB_PATH=str(self.v3));before=fingerprint(self.v4)
        refused=subprocess.run(command,input=raw,env=env,capture_output=True)
        self.assertNotEqual(refused.returncode,0);self.assertEqual(fingerprint(self.v4),before)
        success=subprocess.run(command+["--confirm-staged-plan-enqueue"],input=raw,env=env,capture_output=True,check=True)
        self.assertEqual(json.loads(success.stdout)["status"],"staged_enqueued")
        self.assertNotIn(SECRET.encode(),success.stdout);before=fingerprint(self.v4)
        alias=self.root/"alias";alias.symlink_to(self.v4)
        with self.assertRaises(ValueError):enqueue(alias,data)
        with self.assertRaises(ValueError):enqueue(self.v4,data,protected=(self.v4,))
        with patch("backend.config.AGENT_DB_PATH",self.v4):
            with self.assertRaises(ValueError):enqueue(self.v4,data)
        for path in (self.v0,self.v2,self.v3,self.root/"missing"):
            with self.assertRaises((ValueError,OSError)):enqueue(path,data)
        self.assertEqual(fingerprint(self.v4),before)
        self.assertFalse((self.root/"missing").exists())
        with self.assertRaises(FileExistsError):stage_plan_ledger(self.v3,self.v4)
        unsafe=self.root/"unsafe";unsafe.mkdir();unsafe.chmod(0o777)
        with self.assertRaises(ValueError):stage_plan_ledger(self.v3,unsafe/"new.db")
        self.assertFalse((unsafe/"new.db").exists())
        runtime_target=self.root/"runtime.db"
        with patch("backend.config.AGENT_DB_PATH",runtime_target):
            with self.assertRaises(ValueError):stage_plan_ledger(self.v3,runtime_target)
        self.assertFalse(runtime_target.exists())
        self.assertEqual(fingerprint(self.v3),self.source3)


if __name__=="__main__":
    unittest.main()
