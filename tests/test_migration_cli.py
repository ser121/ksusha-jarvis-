import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from memory.sqlite_store import MemoryStore


class MigrationCliTests(unittest.TestCase):
    def test_dry_run_does_not_create_database_or_change_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "legacy.json"
            database = root / "memory.sqlite3"
            original = {"city": "Севастополь", "project": "K-01"}
            source.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable, "-m", "memory.migrate_legacy",
                    "--source", str(source), "--db", str(database),
                ],
                capture_output=True, text=True, check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("DRY RUN ONLY", result.stdout)
            self.assertFalse(database.exists())
            self.assertEqual(json.loads(source.read_text(encoding="utf-8")), original)

    def test_apply_requires_backup_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "legacy.json"
            database = root / "memory.sqlite3"
            backup = root / "before.sqlite3"
            original = {"city": "Севастополь", "project": "K-01"}
            source.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable, "-m", "memory.migrate_legacy",
                    "--source", str(source), "--db", str(database),
                    "--apply", "--backup", str(backup),
                ],
                capture_output=True, text=True, check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(database.exists())
            self.assertTrue(backup.exists())
            self.assertIn("Verified records for source checksum: 2", result.stdout)
            self.assertEqual(json.loads(source.read_text(encoding="utf-8")), original)


    def test_cli_uses_same_environment_paths_as_api(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, database, backup = root / "legacy.json", root / "volume.sqlite3", root / "backup.sqlite3"
            source.write_text('{"configured":"synthetic"}', encoding="utf-8")
            env = dict(os.environ, MEMORY_DB_PATH=str(database), MEMORY_LEGACY_JSON_PATH=str(source))
            dry = subprocess.run([sys.executable, "-m", "memory.migrate_legacy"], env=env, capture_output=True, text=True)
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertIn("DRY RUN ONLY", dry.stdout)
            self.assertFalse(database.exists())
            applied = subprocess.run(
                [sys.executable, "-m", "memory.migrate_legacy", "--apply", "--backup", str(backup)],
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(applied.returncode, 0, applied.stderr)
            self.assertTrue(backup.is_file())
            self.assertEqual(MemoryStore(database).list_items("sergio")[0]["content"], "synthetic")

    def test_missing_source_fails_without_creating_database(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, database, backup = root / "missing.json", root / "memory.sqlite3", root / "backup.sqlite3"
            result = subprocess.run(
                [sys.executable, "-m", "memory.migrate_legacy", "--source", str(source),
                 "--db", str(database), "--apply", "--backup", str(backup)],
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(database.exists())
            self.assertFalse(backup.exists())

    def test_repeat_migration_verifies_archived_records_without_recreating_them(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, database, backup = root / "legacy.json", root / "memory.sqlite3", root / "backup.sqlite3"
            source.write_text('{"archived":"synthetic"}', encoding="utf-8")
            store = MemoryStore(database)
            store.migrate_legacy_json(source)
            item = store.list_items("sergio")[0]
            store.archive_item(item["id"], changed_by="sergio")
            result = subprocess.run(
                [sys.executable, "-m", "memory.migrate_legacy", "--source", str(source),
                 "--db", str(database), "--apply", "--backup", str(backup)],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("already_migrated", result.stdout)
            self.assertEqual(store.list_items("sergio"), [])
            self.assertEqual(len(store.list_items("sergio", status="archived")), 1)


if __name__ == "__main__":
    unittest.main()
