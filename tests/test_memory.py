import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memory import manager, storage


class MemoryStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.memory_file = Path(self.temp_dir.name) / "data.json"
        self.file_patch = patch.object(storage, "MEMORY_FILE", self.memory_file)
        self.file_patch.start()

    def tearDown(self):
        self.file_patch.stop()
        self.temp_dir.cleanup()

    def test_missing_file_returns_empty_memory(self):
        self.assertEqual(storage.load_memory(), {})

    def test_save_and_load_preserves_unicode(self):
        expected = {"greeting": "Привет, Ксюша"}
        storage.save_memory(expected)
        self.assertEqual(storage.load_memory(), expected)

    def test_repeated_saves_leave_no_temporary_files(self):
        storage.save_memory({"version": 1})
        storage.save_memory({"version": 2})
        self.assertEqual(storage.load_memory(), {"version": 2})
        self.assertEqual(list(self.memory_file.parent.glob("*.tmp")), [])

    def test_invalid_json_is_reported_without_overwriting_file(self):
        original = "{broken"
        self.memory_file.write_text(original, encoding="utf-8")
        with self.assertRaises(RuntimeError):
            storage.load_memory()
        self.assertEqual(self.memory_file.read_text(encoding="utf-8"), original)

    def test_non_object_json_is_rejected(self):
        self.memory_file.write_text(json.dumps([]), encoding="utf-8")
        with self.assertRaises(RuntimeError):
            storage.load_memory()

    def test_manager_crud_operations(self):
        manager.add_memory("project", "K-01")
        self.assertEqual(manager.get_memory("project"), "K-01")
        self.assertEqual(manager.get_all_memory(), {"project": "K-01"})
        self.assertTrue(manager.delete_memory("project"))
        self.assertFalse(manager.delete_memory("project"))
        self.assertIsNone(manager.get_memory("project"))


if __name__ == "__main__":
    unittest.main()
