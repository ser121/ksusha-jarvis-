import tempfile
import concurrent.futures
import sqlite3
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from backend import main
from memory.sqlite_store import MemoryStore


class MemoryEngineV2ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = MemoryStore(Path(self.temp_dir.name) / "memory.sqlite3")
        self.patch_store = patch.object(main, "_memory_store", self.store)
        self.patch_store.start()

    def tearDown(self):
        self.patch_store.stop()
        self.temp_dir.cleanup()

    def test_create_and_list_memory_uses_server_owned_sergio_profile(self):
        request = main.MemoryV2CreateRequest(
            item_type="fact", title="Тест", content={"ok": True},
        )
        result = main.create_memory_v2(request)
        self.assertEqual(result["profile"], "sergio")
        items = main.list_memory_v2()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["content"], {"ok": True})

    def test_client_cannot_select_another_profile(self):
        request = main.MemoryV2CreateRequest(
            item_type="fact", title="Private", content="Sergio only",
        )
        request_data = request.model_dump() if hasattr(request, "model_dump") else request.dict()
        request_data["profile_id"] = "yulia"
        parsed = main.MemoryV2CreateRequest(**request_data)
        result = main.create_memory_v2(parsed)
        self.assertEqual(result["profile"], "sergio")
        self.assertEqual(self.store.list_items("sergio")[0]["content"], "Sergio only")
        self.assertEqual(self.store.list_items("yulia"), [])

    def test_search_endpoint_returns_only_matching_profile_items(self):
        self.store.add_item(
            "sergio", "project", "K-01 voice assistant", {"device": "iPhone"},
        )
        self.store.create_profile("yulia", "Юля")
        self.store.add_item("yulia", "fact", "K-01 private note", "voice")
        results = main.search_memory_v2("K-01 voice", limit=10)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "K-01 voice assistant")

    def test_search_endpoint_rejects_invalid_limit(self):
        with self.assertRaises(HTTPException) as context:
            main.search_memory_v2("memory", limit=101)
        self.assertEqual(context.exception.status_code, 422)

    def test_suggestion_requires_decision_before_becoming_memory(self):
        request = main.MemorySuggestionRequest(
            item_type="preference", title="Язык", content="Русский",
        )
        suggestion = main.create_memory_suggestion(request)
        self.assertEqual(suggestion["status"], "pending_approval")
        self.assertEqual(main.list_memory_v2(), [])
        pending = main.list_memory_suggestions()
        self.assertEqual(len(pending), 1)
        result = main.decide_memory_suggestion(
            suggestion["id"], main.MemorySuggestionDecision(approve=True),
        )
        self.assertEqual(result["status"], "approved")
        self.assertEqual(main.list_memory_v2()[0]["content"], "Русский")

    def test_decision_is_owner_scoped_even_if_other_id_is_known(self):
        for profile in ("other", "shared"):
            self.store.create_profile(profile, "Synthetic", "shared" if profile == "shared" else "person")
            suggestion=self.store.create_suggestion(profile,"fact","Private","fixture")
            for approve in (True, False):
                with self.assertRaises(HTTPException) as caught:
                    main.decide_memory_suggestion(suggestion,main.MemorySuggestionDecision(approve=approve))
                self.assertEqual(caught.exception.status_code,404)
            self.assertEqual(self.store.list_suggestions(profile)[0]["status"],"pending")
            self.assertEqual(self.store.list_items(profile),[])
            with sqlite3.connect(self.store.db_path) as connection:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM audit_log WHERE entity_id=?",(suggestion,)).fetchone()[0],0)

    def test_strict_decision_and_concurrent_single_audit_and_item(self):
        suggestion=self.store.create_suggestion("sergio","fact","Fixture","synthetic")
        for value in (1, "true", None):
            with self.assertRaises(ValueError):
                self.store.decide_suggestion(suggestion,approve=value,decided_by="sergio")
        def decide(approve):
            try:
                return self.store.decide_suggestion(suggestion,approve=approve,decided_by="sergio")
            except ValueError:
                return "conflict"
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            outcomes=list(pool.map(decide,[True]*8))
        self.assertEqual(outcomes.count("conflict"),7)
        items=self.store.list_items("sergio")
        self.assertEqual(len(items),1)
        self.assertIn(items[0]["id"],outcomes)
        with sqlite3.connect(self.store.db_path) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM audit_log WHERE entity_id=?",(suggestion,)).fetchone()[0],1)

    def test_approval_rejection_race_does_not_create_inconsistent_item(self):
        import threading
        for _ in range(5):
            suggestion=self.store.create_suggestion("sergio","fact","Fixture","race")
            barrier=threading.Barrier(2)
            def decide(approve):
                barrier.wait(timeout=5)
                try:
                    self.store.decide_suggestion(suggestion,approve=approve,decided_by="sergio")
                    return True
                except ValueError:
                    return False
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(sum(pool.map(decide,(True,False))),1)
            with sqlite3.connect(self.store.db_path) as connection:
                status,result_id=connection.execute("SELECT status,result_memory_item_id FROM memory_suggestions WHERE id=?",(suggestion,)).fetchone()
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM audit_log WHERE entity_id=?",(suggestion,)).fetchone()[0],1)
                if status=="approved":
                    self.assertIsNotNone(result_id)
                    self.assertEqual(connection.execute("SELECT COUNT(*) FROM memory_items WHERE id=?",(result_id,)).fetchone()[0],1)
                else:
                    self.assertEqual(status,"rejected")
                    self.assertIsNone(result_id)

    def test_bounded_review_preserves_whole_content_and_owner_scope(self):
        from memory.sqlite_store import MAX_SUGGESTION_REVIEW_RESPONSE_BYTES
        from memory.ranked_search import ranked_json_bytes
        self.store.create_profile("other","Synthetic")
        self.store.create_suggestion("other","fact","Other","fixture")
        large=self.store.create_suggestion("sergio","fact","Legacy","fixture")
        malformed=self.store.create_suggestion("sergio","fact","Legacy invalid","fixture")
        # Simulate previously stored data, not a bypass of new creation limits.
        with sqlite3.connect(self.store.db_path) as connection:
            connection.execute("UPDATE memory_suggestions SET content_json=? WHERE id=?",(json.dumps("x"*40000),large))
            connection.execute("UPDATE memory_suggestions SET content_json=? WHERE id=?",("{invalid",malformed))
        for index in range(20):
            self.store.create_suggestion("sergio","fact",f"Fixture {index}","🧪"*4000)
        review=self.store.review_suggestions("sergio")
        self.assertEqual(review["total_pending"],22)
        self.assertEqual(review["omitted_oversized"],1)
        self.assertEqual(review["omitted_invalid"],1)
        self.assertTrue(review["truncated"])
        self.assertGreater(len(review["items"]),0)
        self.assertLess(len(review["items"]),20)
        self.assertTrue(all(x["profile_id"]=="sergio" and x["content"]=="🧪"*4000 and x["status"]=="pending" for x in review["items"]))
        self.assertLessEqual(len(ranked_json_bytes(review)),MAX_SUGGESTION_REVIEW_RESPONSE_BYTES)
        with self.assertRaises(ValueError):
            self.store.create_suggestion("sergio","fact","oversize","🧪"*5000)
        with self.assertRaises(ValueError):
            self.store.create_suggestion("sergio","fact","nan",float("nan"))
        self.assertEqual(self.store.review_suggestions("sergio")["total_pending"],22)
        self.assertEqual(self.store.list_items("sergio"),[])
        for unreviewable in (large,malformed):
            with self.assertRaises(ValueError):
                self.store.decide_suggestion(unreviewable,approve=True,decided_by="sergio")
            self.assertIsNone(self.store.decide_suggestion(unreviewable,approve=False,decided_by="sergio"))
        self.assertEqual(self.store.review_suggestions("sergio")["total_pending"],20)

    def test_unknown_suggestion_returns_404(self):
        with self.assertRaises(HTTPException) as context:
            main.decide_memory_suggestion(
                "missing", main.MemorySuggestionDecision(approve=True),
            )
        self.assertEqual(context.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
