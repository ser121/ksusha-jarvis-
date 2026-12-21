import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from backend import main
from memory.sqlite_store import MemoryStore


class LegacyMemoryApiSQLiteTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = MemoryStore(Path(self.temp_dir.name) / "memory.sqlite3")
        self.store_patch = patch.object(main, "_memory_store", self.store)
        self.store_patch.start()

    def tearDown(self):
        self.store_patch.stop()
        self.temp_dir.cleanup()

    def test_create_read_and_list_use_sqlite(self):
        result = main.create_memory(main.MemoryRequest(key="project", value="K-01"))
        self.assertEqual(result["status"], "saved")
        self.assertEqual(main.read_memory("project"), {"key": "project", "value": "K-01"})
        self.assertEqual(main.list_memory(), {"project": "K-01"})

    def test_create_updates_existing_key_and_preserves_version(self):
        main.create_memory(main.MemoryRequest(key="project", value="first"))
        main.create_memory(main.MemoryRequest(key="project", value="second"))
        self.assertEqual(main.read_memory("project")["value"], "second")
        items = self.store.list_items("sergio")
        self.assertEqual(len(items), 1)
        with self.store.db_path.open("rb") as _:
            pass
        import sqlite3
        with sqlite3.connect(self.store.db_path) as connection:
            versions = connection.execute(
                "SELECT COUNT(*) FROM memory_item_versions"
            ).fetchone()[0]
        self.assertEqual(versions, 1)

    def test_delete_archives_instead_of_physically_deleting(self):
        main.create_memory(main.MemoryRequest(key="project", value="K-01"))
        result = main.remove_memory("project")
        self.assertEqual(result, {"status": "deleted", "key": "project"})
        self.assertEqual(main.list_memory(), {})
        self.assertEqual(self.store.list_items("sergio"), [])
        self.assertEqual(len(self.store.list_items("sergio", status="archived")), 1)

    def test_missing_key_returns_404_for_read_and_delete(self):
        with self.assertRaises(HTTPException) as read_error:
            main.read_memory("missing")
        self.assertEqual(read_error.exception.status_code, 404)
        with self.assertRaises(HTTPException) as delete_error:
            main.remove_memory("missing")
        self.assertEqual(delete_error.exception.status_code, 404)

    def test_unicode_keys_and_values_are_preserved(self):
        main.create_memory(main.MemoryRequest(key="Ксюша", value="Привет, Серджо"))
        self.assertEqual(main.read_memory("Ксюша")["value"], "Привет, Серджо")


if __name__ == "__main__":
    unittest.main()
