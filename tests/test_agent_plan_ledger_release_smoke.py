"""Exercise the explicit synthetic offline release fixture locally too."""
import subprocess
import sys
import unittest


class PlanLedgerReleaseSmokeTest(unittest.TestCase):
    def test_explicit_synthetic_smoke_and_marker(self):
        command=[sys.executable,"-m","scripts.agent_plan_ledger_release_smoke"]
        refused=subprocess.run(command,capture_output=True,timeout=10)
        self.assertNotEqual(refused.returncode,0)
        self.assertNotIn(b"staging/restore: OK",refused.stdout)
        result=subprocess.run(command+["--synthetic-only"],capture_output=True,timeout=35)
        self.assertEqual(result.returncode,0,result.stderr.decode(errors="replace"))
        self.assertIn(b"K-01 offline AGENT v4 plan ledger isolated staging/restore: OK",result.stdout)
        self.assertIn(b"K-01 staged AGENT v5 explicit local execution/restore: OK",result.stdout)

    def test_core_budget_isolated_cross_process_marker(self):
        command=[sys.executable,"-m","scripts.core_budget_release_smoke"]
        refused=subprocess.run(command,capture_output=True,timeout=10)
        self.assertNotEqual(refused.returncode,0)
        result=subprocess.run(command+["--synthetic-only"],capture_output=True,timeout=35)
        self.assertEqual(result.returncode,0,result.stderr.decode(errors="replace"))
        self.assertIn(b"K-01 durable CORE attempt budget isolated cross-process: OK",result.stdout)
