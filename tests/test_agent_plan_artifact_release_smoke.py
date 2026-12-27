"""Exercise the exact synthetic stdin artifact release gate."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from scripts import agent_plan_artifact_release_smoke as smoke

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/'scripts'/'agent_plan_artifact_release_smoke.py'


class PlanArtifactReleaseSmokeTests(unittest.TestCase):
    def test_explicit_synthetic_only(self):
        for args in ([], ['--synthetic-only','unexpected']):
            result=subprocess.run([sys.executable,'-',*args],input=SCRIPT.read_bytes(),cwd=ROOT,capture_output=True,timeout=10)
            self.assertNotEqual(result.returncode,0)
            self.assertEqual(result.stdout,b'')
            self.assertEqual(result.stderr,b'Synthetic-only smoke required\n')

    def test_exact_stdin_marker_and_unrelated_paths_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); sentinel=root/'untouched.db'; sentinel.write_bytes(b'host synthetic sentinel')
            missing=root/'not-created.db'; env={**os.environ,'TMPDIR':str(root),
                'AGENT_DB_PATH':str(sentinel),'MEMORY_DB_PATH':str(sentinel),'SESSION_DB_PATH':str(missing),
                'AI_API_KEY':'synthetic-host-key','AI_BASE_URL':'https://synthetic.invalid'}
            result=subprocess.run([sys.executable,'-','--synthetic-only'],input=SCRIPT.read_bytes(),cwd=ROOT,
                                  env=env,capture_output=True,timeout=90)
            self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace'))
            self.assertEqual(result.stdout.decode().splitlines(),[smoke.MARKER])
            self.assertEqual(result.stderr,b'')
            self.assertEqual(sentinel.read_bytes(),b'host synthetic sentinel')
            self.assertEqual(set(root.iterdir()),{sentinel})
