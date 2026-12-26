"""Exact stdin-compatible synthetic release smoke, no host configuration inheritance."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import agent_plan_runtime_api_release_smoke as smoke

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/"scripts"/"agent_plan_runtime_api_release_smoke.py"


class PlanRuntimeAPIReleaseSmokeTests(unittest.TestCase):
    def test_synthetic_only_required(self):
        for args in ([],["--port","80"],["--synthetic-only","extra"]):
            result=subprocess.run([sys.executable,"-",*args],input=SCRIPT.read_bytes(),cwd=ROOT,
                                  capture_output=True,timeout=10)
            self.assertNotEqual(result.returncode,0)
            self.assertNotIn(smoke.MARKER.encode(),result.stdout)
            self.assertIn(b"Synthetic-only smoke required",result.stderr)

    def test_actual_stdin_smoke_ignores_host_paths_provider_credentials_and_proxy(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);sentinel=root/"do-not-touch.db";sentinel.write_bytes(b"synthetic host sentinel")
            missing=root/"do-not-create.db"
            private="synthetic-host-credential-not-for-smoke"
            env={**os.environ,"AGENT_DB_PATH":str(sentinel),"MEMORY_DB_PATH":str(sentinel),
                 "MEMORY_LEGACY_JSON_PATH":str(sentinel),"SESSION_DB_PATH":str(sentinel),
                 "AGENT_PLAN_RUNTIME_MODE":"confirmed","AGENT_PLAN_RUNTIME_PATH":str(sentinel),
                 "AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH":str(sentinel),
                 "AI_REMOTE_DURABLE_BUDGET_PATH":str(missing),
                 "APP_API_TOKEN":private,"APP_SESSION_SECRET":private,"K01_LOGIN_PASSWORD":private,
                 "AI_API_KEY":private,"AI_BASE_URL":"https://synthetic.invalid","AI_MODEL":"synthetic-model",
                 "AI_OPENAI_ALLOW_REMOTE":"true","AI_OPENAI_ALLOW_PAYG":"true",
                 "VOICE_PROVIDER":"yandex","VOICE_YANDEX_API_KEY":private,
                 "HTTP_PROXY":"http://synthetic.invalid:1","HTTPS_PROXY":"http://synthetic.invalid:1",
                 "TMPDIR":str(root)}
            result=subprocess.run([sys.executable,"-","--synthetic-only"],input=SCRIPT.read_bytes(),cwd=ROOT,
                                  env=env,capture_output=True,timeout=90)
            self.assertEqual(result.returncode,0,result.stderr.decode("utf-8",errors="replace"))
            self.assertEqual(result.stdout.decode().splitlines(),[smoke.MARKER,smoke.REPORT_MARKER])
            self.assertEqual(result.stderr,b"")
            self.assertNotIn(private.encode(),result.stdout)
            self.assertNotIn(smoke.SECRET.encode(),result.stdout)
            self.assertEqual(sentinel.read_bytes(),b"synthetic host sentinel")
            self.assertFalse(missing.exists())
            self.assertEqual(set(root.iterdir()),{sentinel})


if __name__=="__main__":
    unittest.main()
