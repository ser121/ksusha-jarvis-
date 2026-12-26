"""Keep the unified project documentation's relative links intact."""
from pathlib import Path
import re
import unittest


class DocumentationTests(unittest.TestCase):
    def test_relative_markdown_links_resolve(self):
        root = Path(__file__).resolve().parents[1]
        documents = [root / "README.md", *(root / "docs").glob("*.md")]
        broken = []
        for path in documents:
            text = path.read_text(encoding="utf-8")
            for match in re.finditer(r"\[[^\]\n]+\]\(([^\s)]+)\)", text):
                target = match.group(1).split("#", 1)[0]
                if not target or "://" in target or target.startswith("mailto:"):
                    continue
                if not (path.parent / target).exists():
                    broken.append((str(path.relative_to(root)), target))
        self.assertEqual(broken, [])


if __name__ == "__main__":
    unittest.main()
