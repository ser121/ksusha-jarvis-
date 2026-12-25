"""Synthetic local worker lifecycle, with real subprocess stop/lock/restart."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from agent.local_service import (ServiceUnavailable, read_status, run_local_service,
                                 service_status, validate_service_interval)
from agent.queue_controls import stage_queue_controls, stage_queue_dependencies
from agent.tasks import TaskStore
from agent.tools import ToolRegistry
from agent.worker import open_task_store

REPO=Path(__file__).resolve().parents[1]
SECRET="SYNTHETIC PRIVATE FIXTURE"


@unittest.skipUnless(os.name=="posix", "worker locking requires POSIX")
class WorkerLifecycleTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        legacy=self.root/"v0.sqlite3"
        TaskStore(legacy)
        v2=self.root/"v2.sqlite3"
        self.path=self.root/"v3.sqlite3"
        stage_queue_controls(legacy,v2)
        stage_queue_dependencies(v2,self.path)
        self.store=TaskStore(self.path)
        self.protected=(self.root/"memory.sqlite3",self.root/"legacy.json",self.root/"sessions.sqlite3")
        self.status_path=self.path.with_name(self.path.name+".worker-status.json")
        self.lock_path=self.path.with_name(self.path.name+".worker.lock")
        self.processes=[]
        self.addCleanup(self.stop_processes)

    def stop_processes(self):
        for process in self.processes:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=5)

    def environment(self,path=None,**overrides):
        return {"PATH":os.environ["PATH"],"PYTHONDONTWRITEBYTECODE":"1","PYTHONUNBUFFERED":"1",
                "AGENT_DB_PATH":str(path or self.path),"MEMORY_DB_PATH":str(self.protected[0]),
                "MEMORY_LEGACY_JSON_PATH":str(self.protected[1]),"SESSION_DB_PATH":str(self.protected[2]),
                **overrides}

    def cli(self,*args,path=None,**overrides):
        return subprocess.run([sys.executable,"-m","agent.worker",*args],cwd=REPO,
                              env=self.environment(path,**overrides),capture_output=True,text=True,timeout=10)

    def launch(self):
        p=subprocess.Popen([sys.executable,"-m","agent.worker","--serve","--confirm-local-worker","--interval","5"],
                           cwd=REPO,env=self.environment(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        self.processes.append(p)
        return p

    def wait_status(self,process,predicate):
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            if process.poll() is not None:
                out,err=process.communicate()
                self.fail(f"worker stopped prematurely: {process.returncode} {out} {err}")
            snapshot=read_status(self.status_path)
            if snapshot and predicate(snapshot):
                return snapshot
            time.sleep(.025)
        self.fail("worker status deadline exceeded")

    def due(self,offset=-10):
        return datetime.now(timezone.utc)+timedelta(seconds=offset)

    def test_subprocess_lock_graceful_stop_kill_restart_queued_and_running(self):
        # Emulate an old interrupted claim without executing its tool.
        interrupted=self.store.schedule("memory.search_count",{"query":SECRET},self.due(-30))
        self.assertEqual(self.store.claim_due()["id"],interrupted["id"])
        first=self.store.schedule("clock.now",{},self.due())
        p=self.launch()
        running=self.wait_status(p,lambda s:s["state"]=="running" and s["succeeded"]==1)
        self.assertEqual(self.store.get(first["id"])["status"],"succeeded")
        self.assertEqual(self.store.get(interrupted["id"])["status"],"running")
        inode=self.lock_path.stat().st_ino
        for args in (("--serve","--confirm-local-worker"),("--poll","--ticks","1","--confirm-local-worker")):
            duplicate=self.cli(*args)
            self.assertNotEqual(duplicate.returncode,0)
            self.assertIn("already active",duplicate.stderr)
        self.assertEqual(read_status(self.status_path)["worker_id"],running["worker_id"])
        self.assertEqual(self.lock_path.stat().st_ino,inode)
        self.assertEqual(self.lock_path.stat().st_mode & 0o777,0o600)
        self.assertEqual(self.status_path.stat().st_mode & 0o777,0o600)
        # Graceful stop provides a final durable status, not a mere timeout.
        p.send_signal(signal.SIGTERM)
        out,err=p.communicate(timeout=5)
        self.assertEqual(p.returncode,0,err)
        stopped=read_status(self.status_path)
        self.assertEqual(stopped["state"],"stopped")
        self.assertEqual(stopped["ticks"],1)
        self.assertEqual(json.loads(out)["local_service"],stopped)
        self.assertNotIn(SECRET,out+err+self.status_path.read_text())
        self.assertEqual(self.lock_path.stat().st_ino,inode)
        self.assertEqual(json.loads(self.cli("--status").stdout),stopped)

        # A hard stop never creates an inferred "stopped" heartbeat. The
        # next process gets the kernel lock and handles only eligible queued.
        second=self.store.schedule("clock.now",{},self.due())
        killed=self.launch()
        before=self.wait_status(killed,lambda s:s["worker_id"]!=stopped["worker_id"] and s["succeeded"]==1)
        killed.kill();killed.communicate(timeout=5)
        self.assertEqual(read_status(self.status_path),before)
        self.assertEqual(self.store.get(second["id"])["status"],"succeeded")
        third=self.store.schedule("clock.now",{},self.due())
        restarted=self.launch()
        now=self.wait_status(restarted,lambda s:s["worker_id"]!=before["worker_id"] and s["succeeded"]==1)
        self.assertEqual(now["previous_state"],"running")
        self.assertEqual(self.store.get(third["id"])["status"],"succeeded")
        self.assertEqual(self.store.get(interrupted["id"])["status"],"running")
        restarted.terminate();restarted.communicate(timeout=5)
        self.assertEqual(restarted.returncode,0)
        self.assertEqual(self.lock_path.stat().st_ino,inode)
        # Existing interrupted-task resolution is a separate explicit action.
        self.assertNotIn(SECRET,self.status_path.read_text())

    def test_no_implicit_creation_migration_or_missing_confirm(self):
        missing=self.root/"absent.sqlite3"
        empty=self.root/"empty.sqlite3";empty.touch(mode=0o600)
        legacy=self.root/"v0.sqlite3"
        original=legacy.read_bytes()
        for path in (missing,empty,legacy):
            for args in (("--serve","--confirm-local-worker"),("--status",)):
                with self.subTest(path=path.name,args=args):
                    self.assertNotEqual(self.cli(*args,path=path).returncode,0)
                    self.assertFalse(Path(str(path)+".worker.lock").exists())
                    self.assertFalse(Path(str(path)+".worker-status.json").exists())
        self.assertFalse(missing.exists())
        self.assertEqual(empty.read_bytes(),b"")
        self.assertEqual(legacy.read_bytes(),original)
        before=self.path.read_bytes()
        denied=self.cli("--serve")
        self.assertNotEqual(denied.returncode,0)
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(json.loads(self.cli("--status").stdout),{"status":"not_started"})
        self.assertFalse(self.lock_path.exists())

    def test_alias_guard_session_and_companion_file_refusal(self):
        session=self.protected[2]
        session.write_bytes(b"synthetic session")
        session.chmod(0o600)
        alias=self.root/"alias.sqlite3"
        os.link(session,alias)
        for candidate in (session,alias):
            with self.assertRaises(ValueError):
                open_task_store(candidate,*self.protected)
        self.assertEqual(session.read_bytes(),b"synthetic session")
        # A configured path that does not exist still cannot alias the
        # companion, even before a worker would create it.
        for reverse in (self.status_path,Path(str(self.path)+"-journal")):
            denied=self.cli("--serve","--confirm-local-worker",SESSION_DB_PATH=str(reverse))
            self.assertNotEqual(denied.returncode,0)
            self.assertFalse(reverse.exists())
        with self.assertRaises(ValueError):
            open_task_store(self.path,*self.protected[:2],Path(str(self.path)+"-wal"))
        # Existing symlink/hardlink aliases cannot be opened, truncated or replaced.
        for companion in (self.lock_path,self.status_path):
            for link in (os.link,os.symlink):
                link(session,companion)
                denied=self.cli("--serve","--confirm-local-worker")
                self.assertNotEqual(denied.returncode,0)
                self.assertEqual(session.read_bytes(),b"synthetic session")
                companion.unlink()
        for candidate in (self.root/"hlink.sqlite3",self.root/"slink.sqlite3"):
            if candidate.name.startswith("h"):
                os.link(self.path,candidate)
            else:
                os.symlink(self.path,candidate)
            self.assertNotEqual(self.cli("--serve","--confirm-local-worker",path=candidate).returncode,0)
            candidate.unlink()
        self.assertFalse(self.status_path.exists())

    def test_invalid_status_lock_permissions_and_unsafe_directory_fail_closed(self):
        task=self.store.schedule("clock.now",{},self.due())
        self.status_path.write_text('{"private":"SYNTHETIC PRIVATE FIXTURE"}')
        self.status_path.chmod(0o600)
        denied=self.cli("--serve","--confirm-local-worker")
        self.assertNotEqual(denied.returncode,0)
        self.assertNotIn(SECRET,denied.stdout+denied.stderr)
        self.assertEqual(self.store.get(task["id"])["status"],"queued")
        self.assertNotEqual(self.cli("--status").returncode,0)
        self.status_path.unlink()
        self.lock_path.chmod(0o644)
        self.assertNotEqual(self.cli("--serve","--confirm-local-worker").returncode,0)
        self.lock_path.unlink()
        self.root.chmod(0o777)
        try:
            self.assertNotEqual(self.cli("--serve","--confirm-local-worker").returncode,0)
            self.assertFalse(self.status_path.exists())
        finally:
            self.root.chmod(0o700)

    def test_separate_terminal_outcomes_one_task_per_tick_and_idle_backoff(self):
        first=self.store.schedule("clock.now",{},self.due(-20))
        second=self.store.schedule("memory.search_count",{"query":SECRET},self.due(-10))
        class FakeStop:
            def __init__(self):self.waits=[]
            def is_set(self):return len(self.waits)>=4
            def wait(self,n):self.waits.append(n);return self.is_set()
        def fail(_query):raise RuntimeError(SECRET)
        stop=FakeStop()
        report=run_local_service(self.path,ToolRegistry(fail),protected=self.protected,interval_seconds=5,stop=stop)
        self.assertEqual((report["ticks"],report["succeeded"],report["failed"],report["idle"]),(4,1,1,2))
        self.assertEqual(stop.waits,[5,5,5,10])
        self.assertEqual(report["state"],"stopped")
        self.assertEqual(self.store.get(first["id"])["status"],"succeeded")
        self.assertEqual(self.store.get(second["id"])["status"],"failed")
        self.assertNotIn(SECRET,self.status_path.read_text())
        self.assertEqual(service_status(self.path,self.protected),report)

    def test_queue_and_status_errors_stop_before_additional_claims(self):
        queued=self.store.schedule("clock.now",{},self.due())
        with patch("agent.local_service.write_status",side_effect=OSError("synthetic")), \
                patch.object(TaskStore,"run_one") as claim:
            with self.assertRaises(OSError):
                run_local_service(self.path,ToolRegistry(),protected=self.protected,interval_seconds=5)
            claim.assert_not_called()
        with patch.object(TaskStore,"run_one",side_effect=sqlite3.DatabaseError(SECRET)) as claim:
            with self.assertRaisesRegex(ServiceUnavailable,"queue operation failed"):
                run_local_service(self.path,ToolRegistry(),protected=self.protected,interval_seconds=5)
            self.assertEqual(claim.call_count,1)
        error=read_status(self.status_path)
        self.assertEqual((error["state"],error["last_outcome"],error["ticks"]),("error","queue_error",0))
        self.assertEqual(self.store.get(queued["id"])["status"],"queued")
        self.assertNotIn(SECRET,self.status_path.read_text())

    def test_stop_during_task_finishes_current_tick_without_next_claim(self):
        first=self.store.schedule("clock.now",{},self.due(-20))
        second=self.store.schedule("clock.now",{},self.due(-10))
        stop=threading.Event()
        class StopRegistry(ToolRegistry):
            def execute(self,name,arguments):
                stop.set()
                return super().execute(name,arguments)
        report=run_local_service(self.path,StopRegistry(),stop=stop,protected=self.protected,interval_seconds=5)
        self.assertEqual((report["state"],report["ticks"],report["succeeded"]),("stopped",1,1))
        self.assertEqual(self.store.get(first["id"])["status"],"succeeded")
        self.assertEqual(self.store.get(second["id"])["status"],"queued")

    def test_status_reader_tolerates_concurrent_atomic_replacement(self):
        stop=threading.Event();stop.set()
        old=run_local_service(self.path,ToolRegistry(),protected=self.protected,interval_seconds=5,stop=stop)
        replacement=self.root/"status-replacement.json"
        new=dict(old,worker_id="00000000-0000-0000-0000-000000000001")
        replacement.write_text(json.dumps(new));replacement.chmod(0o600)
        actual_fstat=os.fstat
        def replace_then_stat(fd):
            os.replace(replacement,self.status_path)
            return actual_fstat(fd)
        # Reader has an open fd; the old inode becomes unlinked during
        # validation, exactly as with a concurrent atomic publication.
        with patch("agent.local_service.os.fstat",side_effect=replace_then_stat):
            self.assertEqual(read_status(self.status_path),old)
        self.assertEqual(read_status(self.status_path),new)

    def test_interval_bounds_and_reconnect_does_not_create(self):
        for value in (True,4,121,"5",5.5):
            with self.assertRaises(ValueError):
                validate_service_interval(value)
        self.path.unlink()
        with self.assertRaises(sqlite3.Error):
            self.store.run_one(ToolRegistry())
        self.assertFalse(self.path.exists())
