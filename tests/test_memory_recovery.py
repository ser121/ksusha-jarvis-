import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing

from memory.recovery import DB_NAME, LEGACY_NAME, MANIFEST_NAME
from memory.sqlite_store import MemoryStore


class RecoveryCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = self.root / "source.sqlite3"
        self.legacy = self.root / "original.json"
        self.legacy.write_text(json.dumps({"demo": "Привет"}, ensure_ascii=False), encoding="utf-8")
        self.store = MemoryStore(self.db)
        self.bundle = self.root / "backup"
        self.recovered = self.root / "new-server"

    def run_cli(self, *args, ok=True):
        result = subprocess.run(
            [sys.executable, "-m", "memory.recovery", *map(str, args)],
            capture_output=True, text=True, check=False,
        )
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("verified", result.stdout)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result

    def backup(self):
        return self.run_cli("backup", "--db", self.db, "--legacy", self.legacy, "--out", self.bundle)

    @staticmethod
    def rows(path):
        tables = [
            "profiles", "memory_items", "memory_suggestions",
            "memory_item_versions", "audit_log", "migration_runs",
        ]
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            return {name: connection.execute(f"SELECT * FROM {name} ORDER BY id").fetchall() for name in tables}

    def test_round_trip_preserves_every_table_and_relocated_migration(self):
        self.store.migrate_legacy_json(self.legacy)
        self.store.create_profile("test_other", "Synthetic other")
        private = self.store.add_item("test_other", "fact", "Private", "synthetic value")
        self.store.add_item("sergio", "fact", "Archive", "old")
        archived = next(x["id"] for x in self.store.list_items("sergio") if x["title"] == "Archive")
        self.store.archive_item(archived, changed_by="sergio")
        self.store.update_item(private, title="Updated", changed_by="test_other")
        self.store.edit_owned_item(private, "test_other", expected_revision=1, title="Owner edit",
                                   content_json='{"n":9007199254740993}')
        suggestion = self.store.create_suggestion("sergio", "fact", "Rejected", "test")
        self.store.decide_suggestion(suggestion, approve=False, decided_by="sergio")
        self.store.create_suggestion("sergio", "fact", "Pending", "test")
        before = self.rows(self.db)
        legacy_before = self.legacy.read_bytes()

        result = self.backup()
        self.assertNotIn("synthetic value", result.stdout)
        self.run_cli("verify", "--bundle", self.bundle)
        self.run_cli("restore", "--bundle", self.bundle, "--out", self.recovered)
        self.assertEqual(self.rows(self.recovered / DB_NAME), before)
        self.assertEqual(self.rows(self.db), before)
        self.assertEqual((self.recovered / LEGACY_NAME).read_bytes(), legacy_before)
        self.assertEqual(self.legacy.read_bytes(), legacy_before)

        restored = MemoryStore(self.recovered / DB_NAME)
        self.assertEqual(restored.get_editable_item(private,"test_other")["revision"],2)
        self.assertEqual(restored.get_editable_item(private,"test_other")["content_json"],'{"n":9007199254740993}')
        self.assertFalse(restored.legacy_json_migration_status(self.recovered / LEGACY_NAME)["required"])
        self.assertEqual(
            restored.migrate_legacy_json(self.recovered / LEGACY_NAME),
            {"status": "already_migrated", "imported": 0},
        )
        self.assertEqual(self.rows(restored.db_path), before)
        # New content still requires a new migration.
        moved_legacy = self.recovered / LEGACY_NAME
        moved_legacy.write_text('{"different":1}', encoding="utf-8")
        self.assertTrue(restored.legacy_json_migration_status(moved_legacy)["required"])

    def test_uncheckpointed_wal_rows_are_included(self):
        with closing(sqlite3.connect(self.db)) as writer:
            writer.execute("PRAGMA journal_mode=WAL")
            self.store.add_item("sergio", "fact", "WAL", "pending checkpoint")
            self.assertGreater(Path(str(self.db) + "-wal").stat().st_size, 0)
            self.backup()
            self.assertEqual(len(self.rows(self.bundle / DB_NAME)["memory_items"]), 1)
        self.assertEqual({p.name for p in self.bundle.iterdir()}, {DB_NAME, LEGACY_NAME, MANIFEST_NAME})

    def test_tampered_snapshot_is_rejected_without_restore(self):
        self.backup()
        (self.bundle / LEGACY_NAME).write_text('{"tampered":true}', encoding="utf-8")
        self.run_cli("verify", "--bundle", self.bundle, ok=False)
        self.run_cli("restore", "--bundle", self.bundle, "--out", self.recovered, ok=False)
        self.assertFalse(self.recovered.exists())

    def test_modified_database_checksum_is_rejected(self):
        self.backup()
        with (self.bundle / DB_NAME).open("ab") as stream:
            stream.write(b"changed")
        self.run_cli("verify", "--bundle", self.bundle, ok=False)

    def test_existing_destination_is_never_overwritten(self):
        self.bundle.mkdir()
        (self.bundle / "marker").write_text("keep")
        self.run_cli("backup", "--db", self.db, "--no-legacy", "--out", self.bundle, ok=False)
        self.assertEqual((self.bundle / "marker").read_text(), "keep")
        archive = self.root / "valid"
        self.run_cli("backup", "--db", self.db, "--no-legacy", "--out", archive)
        self.run_cli("restore", "--bundle", archive, "--out", self.bundle, ok=False)
        self.assertEqual((self.bundle / "marker").read_text(), "keep")

    def test_missing_database_does_not_create_source_or_destination(self):
        absent = self.root / "missing.sqlite3"
        self.run_cli("backup", "--db", absent, "--no-legacy", "--out", self.bundle, ok=False)
        self.assertFalse(absent.exists())
        self.assertFalse(self.bundle.exists())

    def test_invalid_legacy_json_leaves_no_partial_bundle(self):
        self.legacy.write_text("not JSON")
        self.run_cli("backup", "--db", self.db, "--legacy", self.legacy, "--out", self.bundle, ok=False)
        self.assertFalse(self.bundle.exists())

    def test_legacy_omission_must_be_explicit_and_output_is_private(self):
        self.run_cli("backup", "--db", self.db, "--out", self.bundle, ok=False)
        self.assertFalse(self.bundle.exists())
        self.run_cli("backup", "--db", self.db, "--no-legacy", "--out", self.bundle)
        self.assertFalse((self.bundle / LEGACY_NAME).exists())
        self.run_cli("verify", "--bundle", self.bundle)
        if os.name == "posix":
            self.assertEqual(self.bundle.stat().st_mode & 0o777, 0o700)
            for path in self.bundle.iterdir():
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_bundle_rejects_unexpected_files_and_sidecars(self):
        self.backup()
        (self.bundle / (DB_NAME + "-wal")).touch()
        self.run_cli("verify", "--bundle", self.bundle, ok=False)


if __name__ == "__main__":
    unittest.main()
