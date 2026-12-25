"""Standalone synthetic finite scheduler smoke, including its stdin entry guard."""
import os
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPT=Path(__file__).resolve().parents[1]/"scripts"/"agent_plan_scheduler_release_smoke.py"
MARKER=b"K-01 staged AGENT v5 finite local scheduler/stop/restart/no-replay: OK\n"


class SchedulerReleaseSmokeTests(unittest.TestCase):
    def invoke(self,args):
        # Feed exact script bytes as release candidate does; no package import.
        return subprocess.run([sys.executable,"-",*args],input=SCRIPT.read_bytes(),
            cwd=SCRIPT.parents[1],env={"PATH":os.defpath,"LANG":"C.UTF-8","PYTHONDONTWRITEBYTECODE":"1"},
            capture_output=True,timeout=60)

    def test_explicit_synthetic_only_required_and_no_path_echo(self):
        for args in ([],["--synthetic-only","/private-not-used"]):
            result=self.invoke(args)
            self.assertNotEqual(result.returncode,0)
            self.assertEqual((result.stdout,result.stderr),(b"",b"Synthetic-only smoke required\n"))

    def test_standalone_stdin_smoke(self):
        result=self.invoke(["--synthetic-only"])
        self.assertEqual((result.returncode,result.stdout,result.stderr),(0,MARKER,b""))


if __name__=="__main__":
    unittest.main()
