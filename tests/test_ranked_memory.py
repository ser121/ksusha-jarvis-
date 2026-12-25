import sqlite3
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend import main
from memory.sqlite_store import MemoryStore
from memory.recovery import export_bundle, verify_bundle


class RankedMemoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = MemoryStore(self.root / "memory.sqlite3")

    def test_russian_prefix_and_yo_normalization(self):
        item = self.store.add_item("sergio", "fact", "Ёлка проекта", "синтетическая запись")
        result = self.store.ranked_search_items("sergio", "ЕЛК ПРОЕКТ")
        self.assertEqual([entry["id"] for entry in result["items"]], [item])
        self.assertIn(result["engine"], ("fts5", "unicode-fallback"))
        self.assertEqual(result["indexed_count"], 1)
        self.assertFalse(result["truncated"])

    def test_title_match_ranks_above_body_and_partial_query_matches(self):
        title = self.store.add_item("sergio", "fact", "Проекты", "fixture")
        body = self.store.add_item("sergio", "fact", "Заметка", "проекты", importance=1)
        self.store.add_item("sergio", "fact", "Не связано", "fixture")
        result = self.store.ranked_search_items("sergio", "проект неизвестное")
        self.assertEqual([entry["id"] for entry in result["items"]], [title, body])

    def test_scope_and_currentness_applied_before_indexing(self):
        self.store.create_profile("other", "Other")
        self.store.create_profile("shared", "Shared", "shared")
        current = self.store.add_item("sergio", "fact", "Метка", "owner")
        self.store.add_item("other", "fact", "Метка", "other")
        shared = self.store.add_item("shared", "fact", "Метка", "shared")
        old = self.store.add_item("sergio", "fact", "Метка", "old")
        self.store.archive_item(old, changed_by="sergio")
        self.store.add_item("sergio", "fact", "Метка", "expired", valid_until="2000-01-01T00:00:00Z")
        self.store.add_item("sergio", "fact", "Метка", "invalid-validity", valid_until="not-a-date")
        self.store.create_suggestion("sergio", "fact", "Метка", "pending")
        result = self.store.ranked_search_items("sergio", "метка")
        self.assertEqual([x["id"] for x in result["items"]], [current])
        self.assertEqual(result["indexed_count"], 1)
        self.assertEqual(result["active_total"], 3)
        self.assertEqual({x["id"] for x in self.store.ranked_search_items("sergio","метка",include_shared=True)["items"]},
                         {current, shared})

    def test_query_syntax_is_literal_and_lengths_are_bounded(self):
        self.store.add_item("sergio", "fact", "Проект", "fixture")
        self.assertEqual(self.store.ranked_search_items("sergio", '"* OR NOT NEAR(')["items"], [])
        empty = self.store.ranked_search_items("sergio", "* % _")
        self.assertEqual(empty["items"], [])
        self.assertIsNone(empty["active_total"])
        for query in ("x"*257, "x"*65, " ".join(f"term{i}" for i in range(13))):
            with self.assertRaises(ValueError):
                self.store.ranked_search_items("sergio",query)
        with self.assertRaises(ValueError):
            self.store.ranked_search_items("sergio","проект",limit=101)

    def test_existing_literal_search_escapes_sql_wildcards(self):
        percent = self.store.add_item("sergio","fact","100%","fixture")
        underscore = self.store.add_item("sergio","fact","a_b","fixture")
        bang = self.store.add_item("sergio","fact","bang!","fixture")
        self.store.add_item("sergio","fact","ordinary","fixture")
        for query, expected in (("%",percent),("_",underscore),("!",bang)):
            self.assertEqual([entry["id"] for entry in self.store.search_items("sergio",query)],[expected])

    def test_candidate_budget_and_field_truncation_are_explicit(self):
        for i in range(3):
            self.store.add_item("sergio","fact",f"Проект {i}","x"*13000)
        with patch("memory.sqlite_store.MAX_RANKED_CANDIDATES",2):
            result=self.store.ranked_search_items("sergio","проект")
        self.assertEqual(result["active_total"],3)
        self.assertEqual(result["indexed_count"],2)
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["items"]),2)

    def test_no_fts_build_has_deterministic_local_fallback(self):
        item = self.store.add_item("sergio","fact","Проекты Ёлки","fixture")
        with patch("memory.ranked_search._rank_fts",side_effect=sqlite3.OperationalError("no such module: fts5")):
            result = self.store.ranked_search_items("sergio","проект елк")
        self.assertEqual(result["engine"],"unicode-fallback")
        self.assertEqual([x["id"] for x in result["items"]],[item])

    def test_ranked_api_and_backups_do_not_create_durable_index(self):
        self.store.add_item("sergio","fact","Проект","fixture")
        self.store.create_profile("other","Other")
        self.store.add_item("other","fact","Проект","other")
        with patch.object(main,"_memory_store",self.store):
            result=main.ranked_search_memory_v2("проект",10)
            self.assertEqual(len(result["items"]),1)
            with self.assertRaises(HTTPException) as error:
                main.ranked_search_memory_v2("x"*257,10)
            self.assertEqual(error.exception.status_code,422)
        snapshot=self.root/"snapshot"
        export_bundle(self.store.db_path,snapshot,None)
        self.assertEqual(verify_bundle(snapshot)["format_version"],1)
        with sqlite3.connect(self.store.db_path) as connection:
            self.assertNotIn("local_index",[row[0] for row in connection.execute("SELECT name FROM sqlite_master")])


if __name__=="__main__":
    unittest.main()
