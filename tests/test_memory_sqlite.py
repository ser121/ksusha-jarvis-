import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from memory.sqlite_store import MemoryStore


class SQLiteMemoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.db_path = self.root / "memory.sqlite3"
        self.store = MemoryStore(self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_database_initializes_default_profile(self):
        with sqlite3.connect(self.db_path) as connection:
            row = connection.execute(
                "SELECT id, profile_type FROM profiles WHERE id = 'sergio'"
            ).fetchone()
        self.assertEqual(row, ("sergio", "person"))

    def test_search_items_matches_all_terms_and_respects_profile_and_status(self):
        target = self.store.add_item(
            "sergio", "project", "K-01 voice assistant",
            {"device": "iPhone", "stage": "prototype"}, importance=0.8,
        )
        self.store.add_item(
            "sergio", "fact", "Unrelated note", {"text": "garden project"},
        )
        self.store.create_profile("yulia", "Юля")
        self.store.add_item("yulia", "fact", "K-01 private note", {"text": "voice"})

        results = self.store.search_items("sergio", "K-01 voice")
        self.assertEqual([item["id"] for item in results], [target])
        self.assertEqual(results[0]["content"]["device"], "iPhone")

        self.store.archive_item(target, changed_by="sergio", reason="test")
        self.assertEqual(self.store.search_items("sergio", "K-01 voice"), [])

    def test_search_items_is_case_insensitive_for_cyrillic(self):
        item_id = self.store.add_item(
            "sergio", "fact", "Любимая КСЮША",
            {"greeting": "ПРИВЕТ МИР"}, key="Привет",
        )
        results = self.store.search_items("sergio", "ксюша привет")
        self.assertEqual([item["id"] for item in results], [item_id])
        results = self.store.search_items("sergio", "ПРИВЕТ МИР")
        self.assertEqual([item["id"] for item in results], [item_id])

    def test_search_items_validates_limit_and_empty_query(self):
        self.assertEqual(self.store.search_items("sergio", "   "), [])
        with self.assertRaises(ValueError):
            self.store.search_items("sergio", "memory", limit=101)

    def test_create_and_list_item_preserves_unicode_json(self):
        item_id = self.store.add_item(
            "sergio", "fact", "Язык", {"value": "Привет, Ксюша"},
            key="language", importance=0.8,
        )
        items = self.store.list_items("sergio")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], item_id)
        self.assertEqual(items[0]["content"], {"value": "Привет, Ксюша"})
        self.assertEqual(items[0]["metadata"], {})

    def test_profiles_are_isolated_and_shared_is_opt_in(self):
        with sqlite3.connect(self.db_path) as connection:
            connection.execute(
                """
                INSERT INTO profiles (id, display_name, profile_type, created_at, updated_at)
                VALUES ('yulia', 'Юля', 'person', 'now', 'now')
                """
            )
            connection.execute(
                """
                INSERT INTO profiles (id, display_name, profile_type, created_at, updated_at)
                VALUES ('shared', 'Общее', 'shared', 'now', 'now')
                """
            )
        self.store.add_item("sergio", "fact", "Личное", "S")
        self.store.add_item("yulia", "fact", "Личное", "Y")
        self.store.add_item("shared", "fact", "Общее", "Both")
        self.assertEqual(
            [x["content"] for x in self.store.list_items("sergio")], ["S"]
        )
        self.assertEqual(
            [x["content"] for x in self.store.list_items("yulia")], ["Y"]
        )
        self.assertEqual(
            {x["content"] for x in self.store.list_items("sergio", include_shared=True)},
            {"S", "Both"},
        )

    def test_unknown_profile_and_invalid_type_are_rejected(self):
        with self.assertRaises(ValueError):
            self.store.add_item("missing", "fact", "Title", "value")
        with self.assertRaises(ValueError):
            self.store.add_item("sergio", "secret", "Title", "value")

    def test_pending_suggestion_is_not_in_memory_items(self):
        suggestion_id = self.store.create_suggestion(
            "sergio", "preference", "Предпочтение", "Русский язык"
        )
        self.assertEqual(len(self.store.list_suggestions("sergio")), 1)
        self.assertEqual(self.store.list_items("sergio"), [])
        self.assertIsNone(
            self.store.decide_suggestion(
                suggestion_id, approve=False, decided_by="sergio"
            )
        )
        self.assertEqual(self.store.list_items("sergio"), [])
        self.assertEqual(self.store.list_suggestions("sergio", "rejected")[0]["status"], "rejected")

    def test_approved_suggestion_becomes_memory_item_atomically(self):
        suggestion_id = self.store.create_suggestion(
            "sergio", "preference", "Предпочтение", {"language": "ru"}
        )
        item_id = self.store.decide_suggestion(
            suggestion_id, approve=True, decided_by="sergio"
        )
        self.assertTrue(item_id)
        self.assertEqual(self.store.list_items("sergio")[0]["id"], item_id)
        self.assertEqual(self.store.list_suggestions("sergio"), [])
        self.assertEqual(self.store.list_suggestions("sergio", "approved")[0]["result_memory_item_id"], item_id)

    def test_suggestion_cannot_be_decided_twice(self):
        suggestion_id = self.store.create_suggestion(
            "sergio", "fact", "Fact", "value"
        )
        self.store.decide_suggestion(
            suggestion_id, approve=False, decided_by="sergio"
        )
        with self.assertRaises(ValueError):
            self.store.decide_suggestion(
                suggestion_id, approve=True, decided_by="sergio"
            )
        self.assertEqual(self.store.list_items("sergio"), [])

    def test_migration_imports_unicode_and_is_idempotent(self):
        legacy = self.root / "legacy.json"
        original = {"project": "Ксюша — Джарвис", "count": 3}
        legacy.write_text(
            json.dumps(original, ensure_ascii=False), encoding="utf-8"
        )
        first = self.store.migrate_legacy_json(legacy)
        second = self.store.migrate_legacy_json(legacy)
        self.assertEqual(first, {"status": "completed", "imported": 2})
        self.assertEqual(second, {"status": "already_migrated", "imported": 0})
        self.assertEqual(len(self.store.list_items("sergio")), 2)
        self.assertEqual(
            legacy.read_text(encoding="utf-8"),
            json.dumps(original, ensure_ascii=False),
        )

    def test_empty_legacy_file_imports_zero_items(self):
        legacy = self.root / "empty.json"
        legacy.write_text("{}", encoding="utf-8")
        result = self.store.migrate_legacy_json(legacy)
        self.assertEqual(result, {"status": "completed", "imported": 0})
        self.assertEqual(self.store.list_items("sergio"), [])

    def test_invalid_legacy_json_does_not_change_database(self):
        legacy = self.root / "broken.json"
        legacy.write_text("{broken", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.store.migrate_legacy_json(legacy)
        self.assertEqual(self.store.list_items("sergio"), [])

    def test_non_object_legacy_json_is_rejected(self):
        legacy = self.root / "array.json"
        legacy.write_text("[]", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.store.migrate_legacy_json(legacy)

    def test_failed_migration_rolls_back_everything(self):
        legacy = self.root / "legacy.json"
        legacy.write_text('{"valid": "value"}', encoding="utf-8")
        with sqlite3.connect(self.db_path) as connection:
            connection.execute(
                """
                CREATE TRIGGER reject_legacy_insert
                BEFORE INSERT ON memory_items
                BEGIN
                    SELECT RAISE(ABORT, 'forced test failure');
                END;
                """
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.migrate_legacy_json(legacy)
        with sqlite3.connect(self.db_path) as connection:
            profiles = connection.execute(
                "SELECT COUNT(*) FROM profiles WHERE id = 'sergio'"
            ).fetchone()[0]
            runs = connection.execute(
                "SELECT COUNT(*) FROM migration_runs"
            ).fetchone()[0]
        self.assertEqual(profiles, 1)
        self.assertEqual(runs, 0)
        self.assertEqual(legacy.read_text(encoding="utf-8"), '{"valid": "value"}')

    def test_backup_can_be_opened_and_contains_memory(self):
        self.store.add_item("sergio", "fact", "Backup", "works")
        backup_path = self.root / "backup.sqlite3"
        self.store.backup_to(backup_path)
        with sqlite3.connect(backup_path) as connection:
            count = connection.execute(
                "SELECT COUNT(*) FROM memory_items"
            ).fetchone()[0]
        self.assertEqual(count, 1)

    def test_backup_can_restore_memory_into_a_new_database(self):
        self.store.add_item("sergio", "fact", "Restore", {"safe": True})
        backup_path = self.root / "backup.sqlite3"
        self.store.backup_to(backup_path)
        restored = MemoryStore(self.root / "restored.sqlite3")
        with sqlite3.connect(backup_path) as source, sqlite3.connect(restored.db_path) as target:
            source.backup(target)
        self.assertEqual(restored.list_items("sergio")[0]["content"], {"safe": True})

    def test_invalid_confidence_and_importance_are_rejected(self):
        for field, value in (("confidence", 1.1), ("importance", -0.1)):
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    self.store.add_item("sergio", "fact", "Invalid", "x", **{field: value})

    def test_update_rejects_out_of_range_importance_without_changing_item(self):
        item_id = self.store.add_item("sergio", "fact", "Stable", "value", importance=0.5)
        with self.assertRaises(ValueError):
            self.store.update_item(item_id, changed_by="sergio", importance=2)
        self.assertEqual(self.store.list_items("sergio")[0]["importance"], 0.5)

    def test_rejected_suggestion_is_audited(self):
        suggestion_id = self.store.create_suggestion("sergio", "fact", "No", "value")
        self.store.decide_suggestion(suggestion_id, approve=False, decided_by="sergio")
        with sqlite3.connect(self.db_path) as connection:
            action = connection.execute(
                "SELECT action FROM audit_log WHERE entity_id = ?", (suggestion_id,)
            ).fetchone()[0]
        self.assertEqual(action, "reject")


    def test_create_profile_validates_and_creates_profile(self):
        self.store.create_profile("yulia", "Юля")
        with sqlite3.connect(self.db_path) as connection:
            row = connection.execute(
                "SELECT display_name, profile_type FROM profiles WHERE id = 'yulia'"
            ).fetchone()
        self.assertEqual(row, ("Юля", "person"))
        with self.assertRaises(ValueError):
            self.store.create_profile("bad", "Bad", "admin")

    def test_update_item_preserves_previous_version(self):
        item_id = self.store.add_item("sergio", "fact", "Старое", {"v": 1})
        version = self.store.update_item(
            item_id, changed_by="sergio", title="Новое",
            content={"v": 2}, change_reason="Проверенное уточнение",
        )
        self.assertEqual(version, 1)
        item = self.store.list_items("sergio")[0]
        self.assertEqual(item["title"], "Новое")
        self.assertEqual(item["content"], {"v": 2})
        with sqlite3.connect(self.db_path) as connection:
            snapshot = connection.execute(
                "SELECT snapshot_json FROM memory_item_versions WHERE memory_item_id = ?",
                (item_id,),
            ).fetchone()[0]
        self.assertEqual(json.loads(snapshot)["content"], {"v": 1})
        with self.assertRaises(KeyError):
            self.store.update_item("missing", changed_by="sergio", title="Нет")

    def test_archive_item_hides_from_active_list_but_keeps_archived(self):
        item_id = self.store.add_item("sergio", "fact", "Архив", "value")
        self.store.archive_item(item_id, changed_by="sergio", reason="Устарело")
        self.assertEqual(self.store.list_items("sergio"), [])
        archived = self.store.list_items("sergio", status="archived")
        self.assertEqual(archived[0]["id"], item_id)
        with self.assertRaises(KeyError):
            self.store.archive_item(item_id, changed_by="sergio")


if __name__ == "__main__":
    unittest.main()
