"""Run the actual release smoke script before/after an isolated API restart."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_http_integration import env_for, local_api, REPO_ROOT
from scripts.release_smoke import PASSWORD


class ReleaseSmokeTests(unittest.TestCase):
    def test_expanded_smoke_before_and_after(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            env = env_for(root, K01_LOGIN_PASSWORD=PASSWORD)
            for phase in ("before", "after"):
                with local_api(env) as port:
                    result = subprocess.run(
                        [sys.executable, "scripts/release_smoke.py", "--port", str(port),
                         "--phase", phase],
                        cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=30,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(f"K-01 loopback smoke ({phase}): OK", result.stdout)
