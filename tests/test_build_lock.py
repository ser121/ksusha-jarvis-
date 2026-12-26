"""Static checks that release inputs stay pinned with hash verification."""
from pathlib import Path
import re
import unittest

import yaml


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


    def test_workflows_parse_and_lock_install_commands_are_strings(self):
        # BaseLoader uses strings for keys, including GitHub Actions' YAML
        # 1.2 "on" (PyYAML SafeLoader would apply its YAML 1.1 bool rule).
        workflows = sorted((ROOT / ".github/workflows").glob("*.yml"))
        self.assertTrue(workflows)
        install = "--require-hashes --only-binary=:all: -r requirements.lock.txt"
        for path in workflows:
            with self.subTest(workflow=path.name):
                workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
                self.assertIsInstance(workflow["on"], dict)
                self.assertEqual(workflow["permissions"], {"contents": "read"})
                for job in workflow["jobs"].values():
                    for step in job["steps"]:
                        if "run" in step:
                            self.assertIsInstance(step["run"], str)
                if path.name in {"ci.yml", "release-candidate.yml"}:
                    commands = [step["run"] for job in workflow["jobs"].values()
                                for step in job["steps"] if "run" in step]
                    self.assertTrue(any(install in command for command in commands))


if __name__ == "__main__":
    unittest.main()
