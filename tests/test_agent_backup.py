import os
from pathlib import Path
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from agent.tasks import TaskStore
from agent.tools import ToolRegistry
from backend.sessions import SessionStore
from memory.recovery import export_bundle, restore_bundle, verify_bundle
from memory.sqlite_store import MemoryStore

NOW = datetime(2026,12,25,tzinfo=timezone.utc)


class AgentBackupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.memory = self.root / "source-memory.sqlite3"
        self.agent = self.root / "source-agent.sqlite3"
        self.bundle = self.root / "snapshot"
        self.restore = self.root / "recovered"
        MemoryStore(self.memory).add_item("sergio","fact","Synthetic","test")
        self.tasks = TaskStore(self.agent)

    def test_roundtrip_all_statuses_and_no_automatic_execution(self):
        self.tasks.schedule("clock.now",{},NOW)
        self.tasks.run_one(ToolRegistry(),now=NOW)
        waiting=self.tasks.schedule("clock.now",{},NOW)
        self.tasks.schedule("clock.now",{},NOW)
        self.tasks.claim_due(now=NOW)
        cancelled=self.tasks.schedule("clock.now",{},NOW)
        self.tasks.cancel(cancelled["id"])
        pending=self.tasks.schedule("memory.search_count",{"query":"synthetic-private"},NOW)
        claimed=self.tasks.claim_due(now=NOW)
        self.tasks.finish(claimed["id"],failed=True)
        before=self.tasks.list()
        report=export_bundle(self.memory,self.bundle,None,self.agent)
        self.assertEqual(report["format_version"],2)
        self.assertEqual(sum(report["agent_status_counts"].values()),len(before))
        self.assertNotIn("synthetic-private",json.dumps(report))
        restore_bundle(self.bundle,self.restore)
        restored=TaskStore(self.restore/"agent.sqlite3")
        self.assertEqual(restored.list(), before)
        self.assertEqual(self.tasks.list(),before)
        self.assertGreater(report["agent_status_counts"]["running"],0)

    def test_restored_running_task_requires_owner_decision_and_preserves_original(self):
        self.tasks.schedule("clock.now", {}, NOW)
        claimed = self.tasks.claim_due(now=NOW)
        export_bundle(self.memory, self.bundle, None, self.agent)
        restore_bundle(self.bundle, self.restore)
        restored = TaskStore(self.restore / "agent.sqlite3")
        later = NOW + timedelta(hours=1)
        self.assertIsNone(restored.run_one(ToolRegistry(), now=later))
        recovered = restored.resolve_interrupted(claimed["id"], claimed["started_at"],
                                                 confirm_worker_stopped=True, now=later)
        self.assertEqual(recovered["error_code"], "owner_marked_interrupted")
        self.assertEqual(self.tasks.get(claimed["id"])["status"], "running")
        self.assertIsNone(restored.run_one(ToolRegistry(), now=later))
        report = export_bundle(self.memory, self.root / "resolved", None, restored.path)
        self.assertEqual(report["agent_status_counts"]["failed"], 1)

    def test_cli_enables_optional_agent_snapshot(self):
        self.tasks.schedule("clock.now",{},NOW)
        result=subprocess.run([sys.executable,"-m","memory.recovery","backup","--db",str(self.memory),"--agent",str(self.agent),"--no-legacy","--out",str(self.bundle)],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(verify_bundle(self.bundle)["agent_status_counts"]["queued"],1)

    def test_tampered_agent_rejected(self):
        export_bundle(self.memory,self.bundle,None,self.agent)
        with (self.bundle/"agent.sqlite3").open("ab") as stream: stream.write(b"changed")
        with self.assertRaisesRegex(ValueError,"checksum"):
            restore_bundle(self.bundle,self.restore)
        self.assertFalse(self.restore.exists())

    def test_session_allowlist_is_never_an_agent_backup(self):
        sessions=self.root/"sessions.sqlite3"
        SessionStore(sessions).register("fixture-token",200,100)
        with self.assertRaises(ValueError):
            export_bundle(self.memory,self.bundle,None,sessions)
        self.assertFalse(self.bundle.exists())

    def test_memory_snapshot_rejects_unexpected_tables(self):
        with sqlite3.connect(self.memory) as connection:
            connection.execute("CREATE TABLE unrelated_secret_table (value TEXT)")
        with self.assertRaisesRegex(ValueError,"unrecognized tables"):
            export_bundle(self.memory,self.bundle,None)
        self.assertFalse(self.bundle.exists())

    def test_agent_snapshot_rejects_same_file_and_missing_file(self):
        for candidate in (self.memory, self.root/"missing.sqlite3"):
            with self.assertRaises(ValueError):
                export_bundle(self.memory,self.bundle,None,candidate)
            self.assertFalse(self.bundle.exists())


if __name__=="__main__":
    unittest.main()
