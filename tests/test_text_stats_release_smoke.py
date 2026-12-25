"""Exact stdin gate for the standalone utility; no production state."""
from pathlib import Path
import subprocess
import sys
import unittest
from scripts import text_stats_release_smoke as smoke

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/'scripts'/'text_stats_release_smoke.py'


class TextStatsReleaseSmokeTests(unittest.TestCase):
    def test_exact_stdin_marker(self):
        result=subprocess.run([sys.executable,'-','--synthetic-only'],input=SCRIPT.read_bytes(),cwd=ROOT,
                              capture_output=True,timeout=45)
        self.assertEqual(result.returncode,0,result.stderr.decode(errors='replace'))
        self.assertEqual(result.stdout.decode().splitlines(),[smoke.MARKER]);self.assertEqual(result.stderr,b'')
    def test_synthetic_flag_required(self):
        result=subprocess.run([sys.executable,'-'],input=SCRIPT.read_bytes(),cwd=ROOT,capture_output=True,timeout=10)
        self.assertNotEqual(result.returncode,0);self.assertEqual(result.stdout,b'')
        self.assertEqual(result.stderr,b'Synthetic-only smoke required\n')
