"""Owner-scoped editing using the existing SQLite version/audit transaction."""
import concurrent.futures
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from memory.sqlite_store import MemoryEditConflict, MemoryStore, MAX_EDIT_CONTENT_BYTES


class OwnerMemoryEditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "memory.sqlite3"
        self.store = MemoryStore(self.path)
        self.store.create_profile("other", "Other")
        self.store.create_profile("shared", "Shared", "shared")
        self.item = self.store.add_item(
            "sergio", "fact", "Исходное", {"large": 9007199254740993}, key="fixture",
            source_type="fixture", source_ref="source", confidence=0.8, importance=0.4,
            valid_until="2099-01-01T00:00:00Z", metadata={"fixture": True},
        )

    def read(self):
        return self.store.get_editable_item(self.item,"sergio")

    def edit(self, revision=0, title="Новое", raw='{"new":null}'):
        return self.store.edit_owned_item(self.item,"sergio",expected_revision=revision,
                                          title=title,content_json=raw)

    def history(self):
        with sqlite3.connect(self.path) as connection:
            versions = connection.execute(
                "SELECT version_number,snapshot_json,changed_by FROM memory_item_versions WHERE memory_item_id=? ORDER BY version_number",
                (self.item,),
            ).fetchall()
            audits = connection.execute(
                "SELECT action,details_json FROM audit_log WHERE entity_id=? AND action='update'", (self.item,),
            ).fetchall()
        return versions, audits

    def test_exact_content_and_previous_version_immutable_fields(self):
        before = self.read()
        original = self.store.list_items("sergio")[0]
        self.assertIn("9007199254740993", before["content_json"])
        self.assertEqual(before["revision"], 0)
        raw = '{ "n":9007199254740995,"empty":null }'
        result = self.edit(raw=raw)
        self.assertEqual(result["revision"], 1)
        self.assertTrue(result["changed"])
        self.assertEqual(self.read()["content_json"], raw)
        after = self.store.list_items("sergio")[0]
        for field in original.keys() - {"title", "content", "updated_at"}:
            self.assertEqual(after[field], original[field])
        versions, audits = self.history()
        self.assertEqual(len(versions), 1)
        self.assertEqual(len(audits), 1)
        version, snapshot, actor = versions[0]
        self.assertEqual((version,actor), (1,"sergio"))
        self.assertEqual(json.loads(snapshot), {**original,"content_json":before["content_json"]})
        self.assertEqual(json.loads(audits[0][1]), {"reason":"owner edit","version":1})

    def test_noop_retry_and_stale_even_when_clock_is_identical(self):
        initial = self.read()
        self.assertFalse(self.edit(title=initial["title"],raw=initial["content_json"])["changed"])
        self.assertEqual(self.history(), ([], []))
        with patch("memory.sqlite_store.utc_now",return_value=initial["updated_at"]):
            first = self.edit()
            self.assertEqual(first["updated_at"],initial["updated_at"])
            with self.assertRaises(MemoryEditConflict):
                self.edit()
            self.assertFalse(self.edit(revision=1)["changed"])
        self.assertEqual(tuple(map(len,self.history())),(1,1))

    def test_concurrent_edits_have_one_winner(self):
        barrier = threading.Barrier(2)
        def run(title):
            barrier.wait(timeout=3)
            try:
                return self.edit(title=title)["title"]
            except MemoryEditConflict:
                return None
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(run,["First","Second"]))
        self.assertEqual(outcomes.count(None), 1)
        self.assertEqual(self.read()["title"], next(x for x in outcomes if x is not None))
        self.assertEqual(tuple(map(len,self.history())),(1,1))

    def test_foreign_shared_archived_and_trusted_helpers(self):
        for profile in ("other","shared"):
            foreign = self.store.add_item(profile,"fact","Foreign","private")
            with self.assertRaises(KeyError):
                self.store.get_editable_item(foreign,"sergio")
            with self.assertRaises(KeyError):
                self.store.edit_owned_item(foreign,"sergio",expected_revision=0,title="No",content_json="null")
            with self.assertRaises(KeyError):
                self.store.update_item(foreign,changed_by="sergio",title="No")
            with self.assertRaises(KeyError):
                self.store.archive_item(foreign,changed_by="sergio")
            self.assertEqual(self.store.list_items(profile)[0]["title"],"Foreign")
        self.store.archive_item(self.item,changed_by="sergio")
        with self.assertRaises(MemoryEditConflict):
            self.read()
        with self.assertRaises(MemoryEditConflict):
            self.edit()
        self.assertEqual(self.history(),([],[]))

    def test_legacy_and_trusted_write_invalidate_revision(self):
        self.store.upsert_legacy_item("sergio","fixture","legacy")
        self.assertEqual(self.read()["revision"],1)
        with self.assertRaises(MemoryEditConflict):
            self.edit()
        self.store.update_item(self.item,changed_by="sergio",title="Trusted")
        self.assertEqual(self.read()["revision"],2)
        self.assertEqual(self.edit(revision=2)["revision"],3)
        self.assertEqual([x[0] for x in self.history()[0]],[1,2,3])

    def test_invalid_or_oversized_content_does_not_change_item(self):
        before = self.read()
        for raw in ('{"x":1,"x":2}',"NaN","1e999",'{"x":"\\ud800"}','"', '"'+("я"*MAX_EDIT_CONTENT_BYTES)+'"'):
            with self.subTest(raw=raw[:30]), self.assertRaises(ValueError):
                self.edit(raw=raw)
        with self.assertRaises(ValueError):
            self.edit(revision=True)
        with self.assertRaises(ValueError):
            self.edit(title=" ")
        self.assertEqual(self.read(),before)
        self.assertEqual(self.history(),([],[]))

    def test_oversized_or_invalid_existing_row_is_not_editable(self):
        for raw in ('"'+("x"*MAX_EDIT_CONTENT_BYTES)+'"', '{"a":1,"a":2}', '"'+("x"*70000)+'"'):
            with sqlite3.connect(self.path) as connection:
                connection.execute("UPDATE memory_items SET content_json=? WHERE id=?",(raw,self.item))
            with self.assertRaises(MemoryEditConflict):
                self.read()
            with self.assertRaises(MemoryEditConflict):
                self.edit()
            with sqlite3.connect(self.path) as connection:
                self.assertEqual(connection.execute("SELECT content_json FROM memory_items WHERE id=?",(self.item,)).fetchone()[0],raw)
            self.assertEqual(self.history(),([],[]))

    def test_audit_failure_rolls_back_item_and_version(self):
        before = self.read()
        with sqlite3.connect(self.path) as connection:
            connection.execute("""CREATE TRIGGER fixture_fail_audit BEFORE INSERT ON audit_log
                WHEN NEW.action='update' BEGIN SELECT RAISE(ABORT,'fixture error'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.edit()
        self.assertEqual(self.read(),before)
        self.assertEqual(self.history(),([],[]))
