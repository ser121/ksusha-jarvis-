"""Release allowlist contract, synthetic path/byte failures."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from scripts import verify_runtime_image as audit
from scripts.release_smoke import RUNTIME_ASSETS

ROOT = Path(__file__).resolve().parents[1]
DIRS = ("agent", "app", "backend", "memory", "voice")


class RuntimeImageTests(unittest.TestCase):
    def test_explicit_allowlist_matches_shipped_modules_and_assets(self):
        manifest = (ROOT / "scripts/runtime-files.txt").read_text().splitlines()
        expected = ["requirements.lock.txt"]
        expected += ["app/" + asset for asset in RUNTIME_ASSETS]
        for name in ("agent", "backend", "memory", "voice"):
            expected.extend(x.relative_to(ROOT).as_posix() for x in (ROOT / name).glob("*.py"))
        self.assertEqual(audit.allowed(manifest), sorted(expected))
        lines = (ROOT / ".dockerignore").read_text().splitlines()
        self.assertEqual(lines[1:], ["**", "!Dockerfile", "!.dockerignore",
                                    *["!" + x + "/" for x in DIRS],
                                    *[x + "/**" for x in DIRS],
                                    *["!" + x for x in manifest]])
        script = (ROOT / "scripts/prepare_candidate.sh").read_text()
        self.assertIn('git archive "$commit" -- Dockerfile .dockerignore "${runtime_files[@]}"', script)
        self.assertIn("k01-build-canary.js", script)
        self.assertIn("k01_build_canary.py", script)
        self.assertLess(script.index("--verify-image"), script.index('d volume create'))

    def test_exact_hashes_and_extra_missing_changed_symlink_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in DIRS:
                (root / name).mkdir()
            paths = ["agent/tasks.py", "app/index.html", "backend/main.py",
                     "memory/storage.py", "requirements.lock.txt", "voice/service.py"]
            contents = b"synthetic"
            hashes = {}
            for name in paths:
                (root / name).write_bytes(contents)
                hashes[name] = hashlib.sha256(contents).hexdigest()
            self.assertEqual(audit.verify(root, hashes), len(paths))
            extra = root / "app/not-allowed.js"
            extra.write_bytes(contents)
            with self.assertRaises(ValueError):
                audit.verify(root, hashes)
            extra.unlink()
            path = root / "app/index.html"
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                audit.verify(root, hashes)
            path.unlink()
            with self.assertRaises(ValueError):
                audit.verify(root, hashes)
            path.symlink_to(root / "requirements.lock.txt")
            with self.assertRaises(ValueError):
                audit.verify(root, hashes)

    def test_reject_invalid_manifest(self):
        for entries in ([], ["../secret", "requirements.lock.txt"], ["requirements.lock.txt"] * 2,
                        ["requirements.lock.txt", "agent/tasks.py"], ["app/private.json", "requirements.lock.txt"]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                audit.allowed(entries)


if __name__ == "__main__":
    unittest.main()
