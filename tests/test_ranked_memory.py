import sqlite3
import concurrent.futures
import threading
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend import main
from memory.sqlite_store import MemoryStore
from memory.recovery import export_bundle, verify_bundle, restore_bundle
from memory.ranked_search import MAX_RANKED_RESPONSE_BYTES, ranked_json_bytes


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

    def test_full_row_sql_budget_omits_large_metadata_and_keeps_rank(self):
        big = self.store.add_item("sergio", "fact", "Проект", "fixture",
                                  metadata={"large": "x" * (MAX_RANKED_RESPONSE_BYTES + 100)})
        first = self.store.add_item("sergio", "fact", "Проект заметка", "fixture")
        second = self.store.add_item("sergio", "fact", "Заметка", "проект")
        with patch("memory.sqlite_store.MAX_RANKED_RESPONSE_BYTES", MAX_RANKED_RESPONSE_BYTES * 4):
            unrestricted = self.store.ranked_search_items("sergio", "проект")
        with patch.object(self.store, "_item_from_row", wraps=self.store._item_from_row) as decode:
            result = self.store.ranked_search_items("sergio", "проект")
            self.assertNotIn(big, [call.args[0]["id"] for call in decode.call_args_list])
        self.assertEqual(result["items"], [x for x in unrestricted["items"] if x["id"] != big])
        self.assertEqual({x["id"] for x in result["items"]},{first, second})
        self.assertEqual(result["indexed_count"],3)
        self.assertFalse(result["corpus_truncated"])
        self.assertTrue(result["response_truncated"])
        self.assertTrue(result["truncated"])
        self.assertLessEqual(len(ranked_json_bytes(result)),MAX_RANKED_RESPONSE_BYTES)
        # Snapshot restores the original large record, not a pruned copy.
        bundle, restored = self.root/"bundle", self.root/"restored"
        export_bundle(self.store.db_path,bundle,None)
        restore_bundle(bundle,restored)
        restored_store=MemoryStore(restored/"memory.sqlite3")
        self.assertEqual(restored_store.ranked_search_items("sergio","проект"),result)
        self.assertTrue(any(x["id"]==big and len(x["metadata"]["large"])>MAX_RANKED_RESPONSE_BYTES
                            for x in restored_store.list_items("sergio")))

    def test_aggregate_wire_budget_preserves_complete_unicode_json_objects(self):
        for i in range(8):
            self.store.add_item("sergio","fact",f"Проект {i}","fixture",
                                metadata={"blob": ("🧪é\"\\\n" * 8000)})
        with patch("memory.sqlite_store.MAX_RANKED_RESPONSE_BYTES", MAX_RANKED_RESPONSE_BYTES * 8):
            full = self.store.ranked_search_items("sergio","проект")
        result=self.store.ranked_search_items("sergio","проект")
        self.assertTrue(result["response_truncated"])
        self.assertFalse(result["corpus_truncated"])
        self.assertGreater(len(result["items"]),0)
        self.assertLess(len(result["items"]),8)
        self.assertEqual(result["items"],full["items"][:len(result["items"])])
        self.assertLessEqual(len(ranked_json_bytes(result)),MAX_RANKED_RESPONSE_BYTES)

    def test_wire_escaping_can_exceed_raw_row_budget_without_partial_result(self):
        item = self.store.add_item("sergio","fact","Проект "+('"'*300),"fixture")
        base = self.store.ranked_search_items("sergio","проект")
        with sqlite3.connect(self.store.db_path) as db:
            row=db.execute("SELECT * FROM memory_items WHERE id=?",(item,)).fetchone()
            raw_size=sum(len(value.encode("utf-8")) for value in row if isinstance(value,str))
        budget=raw_size+50
        self.assertGreater(len(ranked_json_bytes(base)),budget)
        with patch("memory.sqlite_store.MAX_RANKED_RESPONSE_BYTES",budget):
            with patch.object(self.store,"_item_from_row",wraps=self.store._item_from_row) as decode:
                result=self.store.ranked_search_items("sergio","проект")
                self.assertEqual(decode.call_count,1)
        self.assertEqual(result["items"],[])
        self.assertTrue(result["response_truncated"])
        self.assertFalse(result["corpus_truncated"])
        self.assertLessEqual(len(ranked_json_bytes(result)),budget)

    def test_no_fts_build_has_deterministic_local_fallback(self):
        item = self.store.add_item("sergio","fact","Проекты Ёлки","fixture")
        with patch("memory.ranked_search._rank_fts",side_effect=sqlite3.OperationalError("no such module: fts5")):
            result = self.store.ranked_search_items("sergio","проект елк")
        self.assertEqual(result["engine"],"unicode-fallback")
        self.assertEqual([x["id"] for x in result["items"]],[item])

    def test_ranked_gate_bounds_concurrent_calls_and_recovers(self):
        entered = threading.Barrier(main.MAX_CONCURRENT_RANKED_SEARCHES + 1)
        release = threading.Event()
        original = self.store.ranked_search_items
        self.store.add_item("sergio", "fact", "Проект", "fixture")
        def hold(*args, **kwargs):
            entered.wait(timeout=5)
            if not release.wait(5):
                raise RuntimeError("fixture timeout")
            return original(*args, **kwargs)
        with patch.object(main, "_memory_store", self.store), patch.object(self.store, "ranked_search_items", side_effect=hold) as search:
            with concurrent.futures.ThreadPoolExecutor(max_workers=main.MAX_CONCURRENT_RANKED_SEARCHES) as workers:
                futures = [workers.submit(main.ranked_search_memory_v2, "проект", 20)
                           for _ in range(main.MAX_CONCURRENT_RANKED_SEARCHES)]
                try:
                    entered.wait(timeout=5)
                    with self.assertRaises(HTTPException) as busy:
                        main.ranked_search_memory_v2("synthetic-private-marker", 20)
                    self.assertEqual(busy.exception.status_code, 503)
                    self.assertEqual(busy.exception.headers["Retry-After"], "2")
                    self.assertEqual(busy.exception.headers["Cache-Control"], "no-store")
                    self.assertNotIn("synthetic-private-marker", busy.exception.detail)
                    self.assertEqual(search.call_count, main.MAX_CONCURRENT_RANKED_SEARCHES)
                finally:
                    release.set()
                for future in futures:
                    self.assertEqual(len(future.result(timeout=5)["items"]), 1)
        with patch.object(main, "_memory_store", self.store):
            self.assertEqual(len(main.ranked_search_memory_v2("проект", 20)["items"]), 1)

    def test_ranked_gate_releases_all_slots_on_validation_and_storage_exceptions(self):
        for exc in (ValueError("Invalid fixture"), RuntimeError("fixture storage failure"), HTTPException(503,"Unavailable")):
            with patch.object(main, "get_memory_store", side_effect=exc):
                for _ in range(main.MAX_CONCURRENT_RANKED_SEARCHES+1):
                    with self.assertRaises((HTTPException,RuntimeError)):
                        main.ranked_search_memory_v2("fixture",20)
            # If any slot leaked, acquiring all slots would fail.
            acquired = []
            try:
                for _ in range(main.MAX_CONCURRENT_RANKED_SEARCHES):
                    self.assertTrue(main._ranked_search_slots.acquire(blocking=False))
                    acquired.append(True)
            finally:
                for _ in acquired:
                    main._ranked_search_slots.release()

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
