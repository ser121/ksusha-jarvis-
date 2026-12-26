import concurrent.futures
import hashlib
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend import main
from memory.sqlite_store import MemoryStore


class MemoryStartupGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = self.root / "volume" / "memory.sqlite3"
        self.json = self.root / "volume" / "data.json"
        self.json.parent.mkdir()
        self.json.write_text('{"legacy":"synthetic"}', encoding="utf-8")
        for key, value in (
            ("MEMORY_DB_PATH", str(self.db)),
            ("MEMORY_LEGACY_JSON_PATH", str(self.json)),
            ("_memory_store", None),
        ):
            patcher = patch.object(main, key, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_api_blocks_until_configured_persistent_json_is_migrated(self):
        with self.assertRaises(HTTPException) as error:
            main.get_memory_store()
        self.assertEqual(error.exception.status_code, 503)
        self.assertIsNone(main._memory_store)
        MemoryStore(self.db).migrate_legacy_json(self.json)
        self.assertEqual(main.read_memory("legacy")["value"], "synthetic")

    def test_parallel_first_requests_cannot_bypass_migration_guard(self):
        entered = threading.Event()
        release = threading.Event()
        second_started = threading.Event()

        def blocking_guard(*args, **kwargs):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("test timed out")
            return {"required": True}

        def attempt(second=False):
            if second:
                second_started.set()
            try:
                main.get_memory_store()
            except HTTPException as error:
                return error.status_code
            return 200

        with patch.object(MemoryStore, "legacy_json_migration_status", side_effect=blocking_guard):
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(attempt)
                try:
                    self.assertTrue(entered.wait(5))
                    second = pool.submit(attempt, True)
                    self.assertTrue(second_started.wait(5))
                    with self.assertRaises(concurrent.futures.TimeoutError):
                        second.result(timeout=0.15)
                finally:
                    release.set()
                self.assertEqual(first.result(timeout=5), 503)
                self.assertEqual(second.result(timeout=5), 503)
        self.assertIsNone(main._memory_store)

    def test_invalid_configured_json_fails_closed(self):
        self.json.write_text("invalid json", encoding="utf-8")
        with self.assertRaises(HTTPException) as error:
            main.get_memory_store()
        self.assertEqual(error.exception.status_code, 503)
        self.assertIsNone(main._memory_store)

    def test_changed_source_checksum_is_rejected_before_import(self):
        store = MemoryStore(self.db)
        checksum = hashlib.sha256(self.json.read_bytes()).hexdigest()
        self.json.write_text('{"changed":true}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed"):
            store.migrate_legacy_json(self.json, expected_checksum=checksum)
        self.assertEqual(store.list_items("sergio"), [])
        self.assertTrue(store.legacy_json_migration_status(self.json)["required"])

    def test_backup_cannot_replace_existing_file(self):
        store = MemoryStore(self.db)
        target = self.root / "existing.sqlite3"
        target.write_bytes(b"keep existing backup")
        with self.assertRaises(FileExistsError):
            store.backup_to(target)
        self.assertEqual(target.read_bytes(), b"keep existing backup")


if __name__ == "__main__":
    unittest.main()
