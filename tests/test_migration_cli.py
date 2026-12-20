import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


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


if __name__ == "__main__":
    unittest.main()
