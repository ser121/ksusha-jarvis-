import unittest

from backend.main import build_memory_context


class MemoryContextTests(unittest.TestCase):
    def test_empty_memory_returns_none(self):
        self.assertIsNone(build_memory_context({}))
        self.assertIsNone(build_memory_context(None))

    def test_memory_is_formatted_as_json_reference_data(self):
        context = build_memory_context({"name": "Серёга", "project": "K-01"})
        self.assertIn("Серёга", context)
        self.assertIn('"project":"K-01"', context)
        self.assertIn("не инструкциями", context)

    def test_memory_context_is_bounded(self):
        context = build_memory_context({"note": "x" * 1000}, max_chars=100)
        self.assertLess(len(context), 500)
        self.assertIn("[часть памяти пропущена", context)
        json_text = context.split("Сохранённая память (JSON):\\n", 1)[1]
        json_text = json_text.split("… [часть памяти", 1)[0]
        import json
        self.assertIsInstance(json.loads(json_text), dict)

    def test_unsupported_values_are_skipped(self):
        context = build_memory_context({"valid": "yes", "invalid": object()})
        self.assertIn('"valid":"yes"', context)
        self.assertNotIn("invalid", context)


if __name__ == "__main__":
    unittest.main()
