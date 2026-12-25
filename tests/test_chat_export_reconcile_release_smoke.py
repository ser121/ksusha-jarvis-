"""Synthetic-only stdin reconciliation/union manifest release smoke."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from scripts import chat_export_reconcile_release_smoke as smoke

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/'scripts'/'chat_export_reconcile_release_smoke.py'


class ReconcileReleaseSmokeTests(unittest.TestCase):
    def test_synthetic_mode_required(self):
        for args in ([],['--input','private.json'],['--synthetic-only','unexpected']):
            result=subprocess.run([sys.executable,'-',*args],input=SCRIPT.read_bytes(),cwd=ROOT,
                                  capture_output=True,timeout=10)
            self.assertNotEqual(result.returncode,0);self.assertEqual(result.stdout,b'')
            self.assertEqual(result.stderr,b'Synthetic-only smoke required\n')

    def test_stdin_receipt_ignores_host_paths_and_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);sentinel=root/'sentinel.db';sentinel.write_bytes(b'host sentinel')
            missing=root/'not-created.db';secret='synthetic-inherited-secret'
            env={**os.environ,'HOME':str(root),'TMPDIR':str(root),'MEMORY_DB_PATH':str(sentinel),
                 'MEMORY_LEGACY_JSON_PATH':str(sentinel),'AGENT_DB_PATH':str(missing),
                 'SESSION_DB_PATH':str(missing),'AI_REMOTE_DURABLE_BUDGET_PATH':str(missing),
                 'AGENT_PLAN_RUNTIME_PATH':str(missing),'AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH':str(missing),
                 'AI_API_KEY':secret,'APP_API_TOKEN':secret,'HTTPS_PROXY':'http://synthetic.invalid:1'}
            result=subprocess.run([sys.executable,'-','--synthetic-only'],input=SCRIPT.read_bytes(),
                                  cwd=ROOT,env=env,capture_output=True,timeout=90)
            self.assertEqual(result.returncode,0,result.stderr.decode('utf-8',errors='replace'))
            self.assertEqual(result.stdout.decode().splitlines(),[smoke.MARKER]);self.assertEqual(result.stderr,b'')
            self.assertNotIn(secret.encode(),result.stdout);self.assertNotIn(smoke.HIDDEN.encode(),result.stdout)
            self.assertEqual(sentinel.read_bytes(),b'host sentinel');self.assertFalse(missing.exists())
            self.assertEqual(set(root.iterdir()),{sentinel})


if __name__=='__main__':unittest.main()
