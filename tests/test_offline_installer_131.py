"""Source-only regression: no Docker daemon, secrets, or target access."""
from pathlib import Path
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest

KIT = Path(__file__).resolve().parents[1] / 'deploy/offline-131'
SCRIPT = KIT / 'K01-offline-install-131.sh'

class OfflineInstallerRegression(unittest.TestCase):
    def test_exact_frozen_inputs_and_fail_closed_templates(self):
        source = SCRIPT.read_text()
        self.assertIn('{{.MemoryLimit}} {{.SwapLimit}} {{.CPUCfsQuota}} {{.PidsLimit}}', source)
        self.assertNotIn('.CpuCfsQuota', source)
        self.assertIn('{{$health := index .State "Health"}}{{if ne $health nil}}{{$health.Status}}{{else}}none{{end}}', source)
        self.assertIn("docker inspect --format '{{.State.Health.Status}}'", source)
        for name,sha in {
            'K01-stage-131.compose.yml':'33c2bdac7eece7517acdb905c642cd17d216e23c46b2d0edaef7962c6971588d',
            'K01-stage-131-smoke.py':'728819e26343cdd762264094c718620609a7e87bc8c8ae1e5ee6bb9dce23dfd1',
        }.items():
            self.assertEqual(hashlib.sha256((KIT/name).read_bytes()).hexdigest(), sha)

    def test_bash_syntax_and_refusal_without_exact_approval(self):
        subprocess.run(['bash','-n',str(SCRIPT)],check=True,timeout=10)
        for args in ([],['--wrong'],['--approved-offline-stage','extra']):
            completed=subprocess.run(['bash',str(SCRIPT),*args],capture_output=True,text=True,timeout=10)
            self.assertEqual(completed.returncode,2)
            self.assertIn('PLAN_ONLY',completed.stdout)

    def test_production_filter_does_not_accept_bad_health(self):
        pattern=r"awk -F'\|' '([^']+)'"
        predicate=re.search(pattern,SCRIPT.read_text()).group(1)
        good='id|img|start|0|true|healthy\n'
        for row, expected in [('id|img|start|0|true|none\n','2'),('id|img|start|0|true|unhealthy\n','1'),('id|img|start|0|true|starting\n','1'),('id|img|start|0|false|none\n','1'),('id|img|start|0|true|\n','1')]:
            result=subprocess.run(['awk','-F|',predicate],input=good+row,text=True,capture_output=True,check=True,timeout=10)
            self.assertEqual(result.stdout.strip(),expected)

    def test_actual_go_templates_when_toolchain_available(self):
        go=shutil.which('go')
        if not go:
            self.skipTest('Go toolchain unavailable')
        version=subprocess.run([go,'version'],capture_output=True,text=True,timeout=10)
        if version.returncode or not version.stdout.startswith('go version go'):
            self.skipTest('Go toolchain unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            env=dict(os.environ,K01_INSTALLER=str(SCRIPT),GO111MODULE='off',GOTOOLCHAIN='local',GOPROXY='off',GOSUMDB='off',GOCACHE=tmp)
            result=subprocess.run([go,'test','-v',str(KIT/'k01_installer_templates_test.go')],env=env,capture_output=True,text=True,timeout=150)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
