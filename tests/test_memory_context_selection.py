from datetime import datetime, timezone
import unittest

from memory.context import MAX_CONTEXT_ITEMS, select_chat_memory


NOW = datetime(2026, 12, 25, tzinfo=timezone.utc)


def item(id, key, title, content, **kwargs):
    return {"id": id, "item_key": key, "title": title, "content": content,
            "item_type": "fact", "updated_at": "2026-12-20T00:00:00+00:00", **kwargs}


class ContextSelectionTests(unittest.TestCase):
    def test_russian_relevance_precedes_unrelated_important_record(self):
        entries = [
            item("1", "finance", "Финансы", "irrelevant", importance=1),
            item("2", "project", "Проект Ксюша", "MEMORY", importance=0.1),
        ]
        self.assertEqual(list(select_chat_memory(entries, "КСЮША", now=NOW)), ["project", "finance"])

    def test_expired_archived_and_invalid_validity_are_excluded(self):
        entries = [
            item("1", "expired", "Old", "value", valid_until="2026-01-01T00:00:00Z"),
            item("2", "archived", "Archived", "value", status="archived"),
            item("3", "bad", "Bad validity", "value", valid_until="invalid"),
            item("4", "current", "Current", "value", valid_until="2027-01-01T00:00:00Z"),
        ]
        self.assertEqual(list(select_chat_memory(entries, "", now=NOW)), ["current"])

    def test_duplicate_keys_keep_best_ranked_item(self):
        entries = [
            item("1", "project", "Ксюша", "best", importance=1),
            item("2", "project", "Other", "worse", importance=0.1),
        ]
        self.assertEqual(select_chat_memory(entries, "Ксюша", now=NOW)["project"]["content"], "best")

    def test_limit_and_invalid_values(self):
        entries = [item(str(i), str(i), "Title", "value") for i in range(90)]
        entries.append(item("bad", "bad", "Bad", float("nan"), importance=1))
        result = select_chat_memory(entries, "", now=NOW)
        self.assertEqual(len(result), MAX_CONTEXT_ITEMS)
        self.assertNotIn("bad", result)


if __name__ == "__main__":
    unittest.main()
