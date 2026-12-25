"""Static checks that release inputs stay pinned with hash verification."""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


class BuildLockTests(unittest.TestCase):
    def test_locked_wheels_and_pinned_base_are_used_by_ci_and_docker(self):
        text = (ROOT / "requirements.lock.txt").read_text(encoding="utf-8")
        records = [line.strip() for line in text.replace("\\\n", " ").splitlines()
                   if line.strip() and not line.startswith("#")]
        names = set()
        for record in records:
            spec, *hashes = record.split()
            self.assertRegex(spec, r"^[a-zA-Z0-9_-]+(?:\[[a-z]+\])?==[0-9][a-zA-Z0-9.]+$")
            self.assertTrue(hashes)
            self.assertTrue(all(re.fullmatch(r"--hash=sha256:[0-9a-f]{64}", digest) for digest in hashes))
            name = spec.split("==")[0]
            self.assertNotIn(name, names)
            names.add(name)
        self.assertIn("fastapi", names)
        self.assertIn("uvicorn[standard]", names)
        docker = (ROOT / "Dockerfile").read_text()
        self.assertRegex(docker.splitlines()[0], r"@sha256:[0-9a-f]{64}$")
        self.assertNotIn("--upgrade pip", docker)
        for path in ("Dockerfile", ".github/workflows/ci.yml", ".github/workflows/release-candidate.yml"):
            self.assertIn("--require-hashes --only-binary=:all: -r requirements.lock.txt", (ROOT / path).read_text())


if __name__ == "__main__":
    unittest.main()
