import tempfile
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

    def test_unknown_suggestion_returns_404(self):
        with self.assertRaises(HTTPException) as context:
            main.decide_memory_suggestion(
                "missing", main.MemorySuggestionDecision(approve=True),
            )
        self.assertEqual(context.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
