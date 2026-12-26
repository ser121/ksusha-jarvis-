"""Authenticated, read-only observations against isolated queues and real HTTP."""
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import uuid

from agent.local_service import write_status
from agent.owner_status import FILTERS, PAGE_SIZE
from agent.queue_controls import stage_queue_controls, stage_queue_dependencies
from agent.tasks import TaskStore, due_text
from test_agent_controls import fingerprint
from test_http_integration import env_for, local_api, request, PASSWORD

STATUS = "/agent/worker/status"
PAGE = "/agent/queue/page"
SECRET = "synthetic-private-reminder-and-query"


class OwnerStatusHTTPTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.v0, self.v2, self.v3 = [self.root / f"queue-{v}.db" for v in (0, 2, 3)]
        self.status = self.v3.with_name(self.v3.name + ".worker-status.json")
        self.old = TaskStore(self.v0)
        self.now = datetime.now(timezone.utc)
        self.past = self.now - timedelta(days=1)
        self.source = fingerprint(self.v0)
        stage_queue_controls(self.v0, self.v2)
        self.controls = fingerprint(self.v2)
        stage_queue_dependencies(self.v2, self.v3)
        self.store = TaskStore(self.v3)

    def api(self, path=None, **extra):
        return local_api(env_for(self.root, AGENT_DB_PATH=str(path or self.v3), **extra))

    def status_fixture(self, state="running", age=1):
        heartbeat = due_text(self.now - timedelta(seconds=age))
        fixture = {"format_version": 1, "worker_id": str(uuid.uuid4()),
                   "state": state, "previous_state": "none",
                   "started_at": due_text(self.now-timedelta(hours=2)), "heartbeat_at": heartbeat,
                   "last_outcome": "idle", "ticks": 2, "succeeded": 0, "failed": 1, "idle": 1}
        write_status(self.status, fixture)
        return fixture

    def test_owner_auth_no_cache_and_heartbeat_observations(self):
        original = fingerprint(self.v3)
        with self.api() as port:
            for endpoint in (STATUS, PAGE):
                c, h, body = request(port, endpoint, auth=False)
                self.assertEqual((c, h["Cache-Control"]), (401, "no-store"))
                self.assertNotIn("heartbeat", body)
            c, h, _ = request(port, "/auth/session", method="POST", body={"password": PASSWORD}, auth=False)
            jar = SimpleCookie(); jar.load(h["Set-Cookie"])
            cookie = jar["k01_session"].OutputString().split(";",1)[0]
            c, h, body = request(port, STATUS, auth=False, cookie=cookie)
            self.assertEqual((c, h["Cache-Control"], body["observation"], body["heartbeat"]),
                             (200, "no-store", "not_started", None))
            self.assertFalse(self.status.exists())
            self.assertEqual(request(port, PAGE, auth=False, cookie=cookie)[0], 200)
            for state, age, expect in [("running", 1, "running_reported"), ("running", 500, "stale"),
                                       ("running", -500, "stale"), ("stopped", 100, "stopped_reported")]:
                fixture = self.status_fixture(state, age)
                c, h, body = request(port, STATUS)
                self.assertEqual((c, h["Cache-Control"], body["observation"]), (200, "no-store", expect))
                self.assertEqual(body["heartbeat"], fixture)
                self.assertEqual(set(body), {"available", "migration_required", "schema_version",
                                              "observation", "observed_at", "heartbeat"})
                self.assertNotIn("stopped_confirmed", body)
            self.assertEqual(request(port, STATUS + "?path=secret")[0], 422)
        self.assertEqual(fingerprint(self.v3), original)
        self.assertFalse(self.v3.with_name(self.v3.name + ".worker.lock").exists())

    def test_legacy_and_missing_queue_not_created_or_migrated(self):
        for path, version, original in ((self.v0, 0, self.source), (self.v2, 2, self.controls)):
            with self.api(path) as port:
                for endpoint in (STATUS, PAGE):
                    c, h, body = request(port, endpoint)
                    self.assertEqual((c, h["Cache-Control"], body["available"], body["migration_required"], body["schema_version"]),
                                     (200, "no-store", False, True, version))
            self.assertEqual(fingerprint(path), original)
        missing = self.root / "not-created.db"
        with self.api(missing) as port:
            for endpoint in (STATUS, PAGE):
                self.assertEqual(request(port, endpoint)[0], 503)
        self.assertFalse(missing.exists())

    def test_filters_keyset_totals_old_tasks_and_no_payload(self):
        jobs = [self.store.schedule("memory.search_count", {"query": SECRET}, self.past) for _ in range(25)]
        paused, blocked, waiting, pre, bad = jobs[:5]
        for task in (paused, blocked, waiting):
            self.store.set_control(task["id"], priority=2, paused=True, expected_revision=0, confirm=True)
        for task, pred in ((blocked,bad), (waiting,pre)):
            self.store.set_dependencies(task["id"], predecessor_ids=[pred["id"]], expected_revision=1, confirm=True)
            self.store.set_control(task["id"], priority=2, paused=False, expected_revision=2, confirm=True)
        self.store.cancel(bad["id"])
        reminder = self.store.schedule("reminder.local", {"text": SECRET}, self.now+timedelta(days=2))
        original = fingerprint(self.v3)
        with self.api() as port:
            c, h, a = request(port, PAGE)
            self.assertEqual((c, h["Cache-Control"], len(a["items"]), a["filter"]), (200, "no-store", PAGE_SIZE, "all"))
            self.assertEqual(a["next_after"], "all:" + a["items"][-1]["id"])
            b = request(port, PAGE+"?after="+a["next_after"])[2]
            combined = a["items"] + b["items"]
            ids = [row["id"] for row in combined]
            self.assertEqual(ids, sorted([job["id"] for job in jobs]+[reminder["id"]]))
            self.assertEqual(b["after"], a["next_after"]); self.assertIsNone(b["next_after"])
            self.assertNotIn(SECRET, json.dumps([a,b]))
            for row in combined:
                self.assertEqual(set(row), {"id","tool","status","due_at","priority","paused","control_revision",
                                            "dependency_state","is_due"})
            self.assertEqual(set(a["totals"]), set(FILTERS))
            self.assertEqual(a["totals"], {"all":26,"queued":25,"running":0,"succeeded":0,"failed":0,"cancelled":1,
                                           "paused":1,"blocked":1,"waiting":1,"due":24,"eligible":21})
            for scope, wanted in (("paused",paused), ("blocked",blocked), ("waiting",waiting)):
                result = request(port, PAGE+"?filter="+scope)[2]
                self.assertEqual([x["id"] for x in result["items"]], [wanted["id"]])
                self.assertEqual(result["totals"], a["totals"])
            for query in ("filter=bogus", "filter=all&filter=queued", "limit=21", "after=invalid",
                          "filter=queued&after="+a["next_after"], "profile=someone"):
                c,h,body = request(port, PAGE+"?"+query)
                self.assertEqual((c,h["Cache-Control"]),(422,"no-store"))
                self.assertNotIn(query, str(body))
        self.assertEqual(fingerprint(self.v3), original)

    def test_progress_budget_and_oversized_numeric_values_fail_closed(self):
        for _ in range(120):
            self.store.schedule("clock.now", {}, self.past)
        before=fingerprint(self.v3)
        setup="import agent.owner_status as module; module.MAX_VM_STEPS=5000"
        with local_api(env_for(self.root, AGENT_DB_PATH=str(self.v3)),setup_code=setup) as port:
            # Small graph/status fits; exact aggregate across all fixture jobs exceeds.
            self.assertEqual(request(port,STATUS)[0],200)
            c,h,body=request(port,PAGE)
            self.assertEqual((c,h["Cache-Control"]),(503,"no-store"))
            self.assertNotIn("totals",body)
        self.assertEqual(fingerprint(self.v3),before)
        # Simulate CHECK bypass in a disposable queue. No huge private scalar
        # can escape as metadata, nor should it be selected into Python memory.
        db=sqlite3.connect(self.v3)
        db.execute("PRAGMA ignore_check_constraints=ON")
        first=db.execute("SELECT id FROM agent_tasks_v3 ORDER BY id LIMIT 1").fetchone()[0]
        db.execute("UPDATE agent_tasks_v3 SET priority=? WHERE id=?", (SECRET*10000, first))
        db.commit(); db.close()
        before=fingerprint(self.v3)
        with self.api() as port:
            c,h,body=request(port,PAGE)
            self.assertEqual((c,h["Cache-Control"]),(503,"no-store"))
            self.assertNotIn(SECRET,str(body))
        self.assertEqual(fingerprint(self.v3),before)

    def test_wal_refused_without_creating_sidecars_and_bad_metadata(self):
        wal = self.root / "wal.db"
        # Deliberately change only a synthetic clone; observe without repairs.
        import shutil
        shutil.copyfile(self.v3, wal); wal.chmod(0o600)
        db = sqlite3.connect(wal)
        self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        db.close()
        before = wal.read_bytes()
        with self.api(wal) as port:
            for endpoint in (STATUS, PAGE):
                c,h,body=request(port,endpoint)
                self.assertEqual((c,h["Cache-Control"]),(503,"no-store"))
        self.assertEqual(wal.read_bytes(),before)
        for suffix in ("-wal","-shm","-journal"):
            self.assertFalse(Path(str(wal)+suffix).exists())
        job=self.store.schedule("memory.search_count", {"query":SECRET}, self.past)
        db=sqlite3.connect(self.v3)
        db.execute("UPDATE agent_tasks_v3 SET due_at=? WHERE id=?", (SECRET,job["id"]))
        db.commit(); db.close()
        before=fingerprint(self.v3)
        with self.api() as port:
            c,h,body=request(port,PAGE)
            self.assertEqual((c,h["Cache-Control"]),(503,"no-store"))
            self.assertNotIn(SECRET,str(body))
        self.assertEqual(fingerprint(self.v3),before)

    def test_corruption_and_protected_alias_fail_closed(self):
        original = fingerprint(self.v3)
        with self.api() as port:
            self.status.write_text('{"private":"'+SECRET+'"}')
            self.status.chmod(0o600)
            c,h,body = request(port, STATUS)
            self.assertEqual((c,h["Cache-Control"]),(503,"no-store"))
            self.assertNotIn(SECRET,str(body))
            self.status.unlink()
            self.status.symlink_to(self.v3)
            self.assertEqual(request(port, STATUS)[0], 503)
            self.assertEqual(request(port, PAGE)[0], 503)
            self.status.unlink()
        self.assertEqual(fingerprint(self.v3), original)
        for protected in ("MEMORY_DB_PATH","MEMORY_LEGACY_JSON_PATH","SESSION_DB_PATH"):
            with self.api(**{protected:str(self.v3)}) as port:
                for endpoint in (STATUS,PAGE):
                    c,h,body=request(port,endpoint)
                    self.assertEqual((c,h["Cache-Control"]),(503,"no-store"))
                    self.assertNotIn(str(self.v3),str(body))
        invalid = self.root/"corrupt.db"; invalid.write_bytes(b"not sqlite"); invalid.chmod(0o600)
        with self.api(invalid) as port:
            self.assertEqual(request(port, STATUS)[0],503)
            self.assertEqual(request(port, PAGE)[0],503)
        self.assertEqual(fingerprint(self.v3),original)


if __name__ == "__main__":
    unittest.main()
