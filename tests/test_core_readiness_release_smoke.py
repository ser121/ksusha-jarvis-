"""Synthetic-only stdin container smoke and parent env isolation."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from scripts import core_readiness_release_smoke as smoke

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/'scripts'/'core_readiness_release_smoke.py'


class CoreReadinessReleaseSmoke(unittest.TestCase):
    def test_synthetic_only_required(self):
        for args in ([], ['--port','80'], ['--synthetic-only','unexpected']):
            result=subprocess.run([sys.executable,'-',*args],input=SCRIPT.read_bytes(),cwd=ROOT,
                                  capture_output=True,timeout=10)
            self.assertNotEqual(result.returncode,0)
            self.assertNotIn(smoke.MARKER.encode(),result.stdout)
            self.assertIn(b'Synthetic-only smoke required',result.stderr)

    def test_actual_stdin_ignores_host_secrets_and_store_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); sentinel=root/'synthetic-host.db'; sentinel.write_bytes(b'host sentinel')
            missing=root/'not-created.db'; private='synthetic-inherited-secret'
            env={**os.environ,'TMPDIR':str(root),'HOME':str(root),'MEMORY_DB_PATH':str(sentinel),
                 'MEMORY_LEGACY_JSON_PATH':str(sentinel),'AGENT_DB_PATH':str(sentinel),
                 'SESSION_DB_PATH':str(sentinel),'AI_REMOTE_DURABLE_BUDGET_PATH':str(missing),
                 'AI_PROVIDER':'yandex','AI_API_KEY':private,'AI_BASE_URL':'https://synthetic.invalid',
                 'AI_MODEL':private,'APP_API_TOKEN':private,'AI_OPENAI_FORWARD_MEMORY':'true',
                 'AI_REMOTE_MAX_ATTEMPTS':'1','AI_REMOTE_WINDOW_SECONDS':'1',
                 'HTTP_PROXY':'http://synthetic.invalid:1','HTTPS_PROXY':'http://synthetic.invalid:1'}
            result=subprocess.run([sys.executable,'-','--synthetic-only'],input=SCRIPT.read_bytes(),
                                  cwd=ROOT,env=env,capture_output=True,timeout=90)
            self.assertEqual(result.returncode,0,result.stderr.decode('utf-8',errors='replace'))
            self.assertEqual(result.stdout.decode().splitlines(),[smoke.MARKER])
            self.assertEqual(result.stderr,b'')
            self.assertNotIn(private.encode(),result.stdout)
            self.assertEqual(sentinel.read_bytes(),b'host sentinel')
            self.assertFalse(missing.exists())
            self.assertEqual(set(root.iterdir()),{sentinel})


if __name__=='__main__':
    unittest.main()
