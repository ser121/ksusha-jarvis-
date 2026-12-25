import concurrent.futures
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from agent.tasks import TaskStore
from agent.tools import ToolRegistry
from backend import main
from memory.sqlite_store import MemoryStore


NOW = datetime(2026, 12, 25, tzinfo=timezone.utc)


class AgentTaskTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = TaskStore(self.root / "agent.sqlite3")

    def test_allowed_tools_only_and_strict_arguments(self):
        for tool, args in (
            ("shell", {"command": "ignored"}), ("clock.now", {"unexpected": True}),
            ("memory.search_count", {"query": "x", "profile_id": "other"}),
            ("memory.search_count", {"query": ""}),
        ):
            with self.subTest(tool=tool), self.assertRaises(ValueError):
                self.store.schedule(tool, args)
        self.assertEqual(self.store.list(), [])

    def test_future_due_task_waits_and_persists(self):
        task = self.store.schedule("clock.now", {}, NOW + timedelta(hours=1))
        self.assertIsNone(self.store.run_one(ToolRegistry(), now=NOW))
        reopened = TaskStore(self.store.path)
        result = reopened.run_one(ToolRegistry(), now=NOW + timedelta(hours=1))
        self.assertEqual(result["id"], task["id"])
        self.assertEqual(result["status"], "succeeded")
        self.assertIn("utc", result["result"])
        self.assertIsNone(reopened.run_one(ToolRegistry(), now=NOW + timedelta(hours=2)))

    def test_timezone_is_explicit_and_normalized(self):
        task = self.store.schedule("clock.now", {}, "2026-12-25T03:00:00+03:00")
        self.assertEqual(task["due_at"], "2026-12-25T00:00:00.000000+00:00")
        with self.assertRaises(ValueError):
            self.store.schedule("clock.now", {}, "2026-12-25T03:00:00")

    def test_concurrent_workers_claim_one_task_once(self):
        task = self.store.schedule("clock.now", {}, NOW)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(lambda _: self.store.run_one(ToolRegistry(), now=NOW), range(8)))
        completed = [item for item in outcomes if item is not None]
        self.assertEqual(len(completed), 1)
        self.assertEqual(completed[0]["id"], task["id"])
        self.assertEqual(self.store.list()[0]["status"], "succeeded")

    def test_cancel_never_runs_and_cannot_cancel_finished_task(self):
        task = self.store.schedule("clock.now", {}, NOW)
        self.assertEqual(self.store.cancel(task["id"])["status"], "cancelled")
        self.assertIsNone(self.store.run_one(ToolRegistry(), now=NOW))
        with self.assertRaises(ValueError):
            self.store.cancel(task["id"])

    def test_failed_tool_is_audited_without_raw_exception_or_retry(self):
        task = self.store.schedule("memory.search_count", {"query": "fixture"}, NOW)
        def fail(_):
            raise RuntimeError("private exception body")
        result = self.store.run_one(ToolRegistry(fail), now=NOW)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error_code"], "tool_failed")
        self.assertNotIn("private exception", str(result))
        self.assertIsNone(self.store.run_one(ToolRegistry(fail), now=NOW))

    def test_interrupted_claim_is_preserved_until_explicit_owner_resolution(self):
        scheduled = self.store.schedule("clock.now", {}, NOW)
        claimed = self.store.claim_due(now=NOW)
        reopened = TaskStore(self.store.path)
        self.assertEqual(reopened.get(scheduled["id"])["status"], "running")
        self.assertIsNone(reopened.run_one(ToolRegistry(), now=NOW + timedelta(hours=5)))
        result = reopened.resolve_interrupted(scheduled["id"], claimed["started_at"],
                    confirm_worker_stopped=True, now=NOW + timedelta(minutes=15))
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error_code"], "owner_marked_interrupted")
        self.assertEqual(result["started_at"], claimed["started_at"])
        self.assertIsNone(result["result"])
        self.assertEqual(len(reopened.list()), 1)
        self.assertIsNone(reopened.run_one(ToolRegistry(), now=NOW + timedelta(hours=6)))

    def test_interruption_refuses_unconfirmed_young_stale_missing_or_nonrunning_claim(self):
        a = self.store.schedule("clock.now", {}, NOW)
        b = self.store.schedule("clock.now", {}, NOW + timedelta(hours=1))
        claim = self.store.claim_due(now=NOW)
        old = NOW + timedelta(hours=1)
        for task_id, expected, confirm, clock in (
            (a["id"], claim["started_at"], False, old),
            (a["id"], claim["started_at"], 1, old),
            (a["id"], claim["started_at"], True, NOW + timedelta(minutes=14, seconds=59)),
            (a["id"], old.isoformat(timespec="microseconds"), True, old),
            (a["id"], NOW.isoformat(), True, old),
            (a["id"], "invalid", True, old),
            (b["id"], claim["started_at"], True, old),
        ):
            with self.subTest(expected=expected, confirm=confirm, clock=clock), self.assertRaises(ValueError):
                self.store.resolve_interrupted(task_id, expected, confirm_worker_stopped=confirm, now=clock)
        with self.assertRaises(KeyError):
            self.store.resolve_interrupted("missing", claim["started_at"], confirm_worker_stopped=True, now=old)
        self.assertEqual(self.store.get(a["id"])["status"], "running")
        self.assertEqual(self.store.get(b["id"])["status"], "queued")

    def test_late_worker_result_never_overwrites_owner_interruption(self):
        task = self.store.schedule("clock.now", {}, NOW)
        claim = self.store.claim_due(now=NOW)
        recovered = self.store.resolve_interrupted(task["id"], claim["started_at"], confirm_worker_stopped=True,
                                                   now=NOW + timedelta(hours=1))
        self.assertEqual(self.store.finish(task["id"], result={"utc": "fixture"}), recovered)
        self.assertEqual(self.store.finish(task["id"], failed=True), recovered)
        with self.assertRaises(ValueError):
            self.store.resolve_interrupted(task["id"], claim["started_at"], confirm_worker_stopped=True,
                                               now=NOW + timedelta(hours=2))
        self.assertEqual(self.store.get(task["id"]), recovered)

    def test_finish_wins_before_interruption(self):
        task = self.store.schedule("clock.now", {}, NOW)
        claim = self.store.claim_due(now=NOW)
        finished = self.store.finish(task["id"], result={"utc": "fixture"})
        with self.assertRaises(ValueError):
            self.store.resolve_interrupted(task["id"], claim["started_at"], confirm_worker_stopped=True,
                                               now=NOW + timedelta(hours=1))
        self.assertEqual(self.store.get(task["id"]), finished)

    def test_racing_finish_and_resolution_have_one_terminal_state(self):
        import threading
        for _ in range(10):
            task = self.store.schedule("clock.now", {}, NOW)
            claim = self.store.claim_due(now=NOW)
            barrier = threading.Barrier(2)
            def finish():
                barrier.wait(timeout=5)
                return self.store.finish(task["id"], result={"utc": "fixture"})
            def resolve():
                barrier.wait(timeout=5)
                try:
                    return self.store.resolve_interrupted(task["id"], claim["started_at"], confirm_worker_stopped=True,
                                                           now=NOW + timedelta(hours=1))
                except ValueError:
                    return None
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                f, r = pool.submit(finish), pool.submit(resolve)
                finished, recovered = f.result(timeout=10), r.result(timeout=10)
            final = self.store.get(task["id"])
            self.assertEqual(finished, final)
            if recovered is None:
                self.assertEqual(final["status"], "succeeded")
            else:
                self.assertEqual(final, recovered)
                self.assertEqual(final["error_code"], "owner_marked_interrupted")

    def test_concurrent_owner_resolutions_have_exactly_one_success(self):
        self.store.schedule("clock.now", {}, NOW)
        task = self.store.claim_due(now=NOW)
        def resolve(_):
            try:
                return self.store.resolve_interrupted(task["id"], task["started_at"], confirm_worker_stopped=True,
                                                     now=NOW + timedelta(minutes=16))
            except ValueError:
                return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            outcomes = list(pool.map(resolve, range(6)))
        self.assertEqual(sum(result is not None for result in outcomes), 1)
        self.assertEqual(self.store.get(task["id"])["error_code"], "owner_marked_interrupted")

    def test_memory_tool_returns_count_only(self):
        self.store.schedule("memory.search_count", {"query": "fixture"}, NOW)
        task = self.store.run_one(ToolRegistry(lambda q: 2), now=NOW)
        self.assertEqual(task["result"], {"count": 2, "limit": 100, "may_have_more": False})

    def test_queue_file_is_private_on_posix(self):
        if os.name == "posix":
            self.assertEqual(self.store.path.stat().st_mode & 0o777, 0o600)

    def test_task_store_rejects_aliasing_memory_storage(self):
        from agent.worker import open_task_store
        memory = self.root / "private.sqlite3"
        memory.write_bytes(b"synthetic original")
        alias = self.root / "alias.sqlite3"
        os.link(memory, alias)
        for candidate in (memory, alias):
            with self.assertRaises(ValueError):
                open_task_store(candidate, memory, self.root / "legacy.json")
        self.assertEqual(memory.read_bytes(), b"synthetic original")

    def test_authenticated_api_routes_use_owner_profile_only(self):
        memory = MemoryStore(self.root / "memory.sqlite3")
        memory.create_profile("other", "Synthetic other")
        memory.add_item("sergio", "fact", "Fixture", "fixture")
        memory.add_item("other", "fact", "Fixture", "fixture")
        with patch.object(main, "_memory_store", memory), patch.object(main, "AGENT_DB_PATH", str(self.store.path)):
            result = main.schedule_agent_task(main.AgentTaskRequest(tool="memory.search_count", arguments={"query":"fixture"}))
            self.assertEqual(result["status"], "queued")
            result = main.run_one_agent_task()
            self.assertEqual(result["result"]["count"], 1)
            with self.assertRaises(HTTPException) as error:
                main.schedule_agent_task(main.AgentTaskRequest(tool="shell", arguments={}))
            self.assertEqual(error.exception.status_code, 422)
        for route in main.app.routes:
            if route.path.startswith("/agent/"):
                self.assertIn(main.require_api_token, [dependency.call for dependency in route.dependant.dependencies])


if __name__ == "__main__":
    unittest.main()
