"""Run the actual release smoke script before/after an isolated API restart."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_http_integration import env_for, local_api, REPO_ROOT
from scripts.release_smoke import PASSWORD, APP_ROOT, RUNTIME_ASSETS, verify_static_assets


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
                    self.assertIn(f"K-01 static assets: {len(RUNTIME_ASSETS)} exact source files verified", result.stdout)

    def test_static_asset_checks_reject_stale_or_missing_runtime_file(self):
        def answer(port, path):
            name = "index.html" if path == "/app/" else path.rsplit("/", 1)[-1]
            return 200, {}, (APP_ROOT / name).read_bytes()
        with patch("scripts.release_smoke.request", side_effect=answer) as remote:
            verify_static_assets(8000)
            paths = [call.args[1] for call in remote.call_args_list]
            self.assertIn("/app/neural-volume.js", paths)
            self.assertIn("/app/sw.js", paths)
            self.assertEqual(len(paths), len(RUNTIME_ASSETS))

        for status, content in ((200,b"stale renderer"),(404,b"not found"),(302,b"redirect")):
            def bad(port, path):
                if path == "/app/neural-volume.js":
                    return status, {}, content
                return answer(port,path)
            with self.subTest(status=status), patch("scripts.release_smoke.request", side_effect=bad):
                with self.assertRaisesRegex(RuntimeError, r"runtime asset neural-volume.js"):
                    verify_static_assets(8000)
