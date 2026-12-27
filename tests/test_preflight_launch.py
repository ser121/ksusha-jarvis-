import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import preflight_launch as pf
from scripts import verify_candidate as vc

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "a" * 40
IMAGE = "sha256:" + "b" * 64
ARCHIVE = b"synthetic offline bytes, not a Docker image"
VALID = {
    "architecture": "linux/amd64",
    "docker_available": True,
    "compose_available": True,
    "memory_available_mib": 2048,
    "memory_required_mib_with_reserve": 1024,
    "disk_available_mib": 5000,
    "disk_required_mib_with_reserve": 1000,
    "backup_restore_reviewed": True,
    "stage_isolation_reviewed": True,
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class PreflightLaunchTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        manifest = json.dumps({
            "format_version": 15, "source_commit": COMMIT,
            "image": "k01:candidate-" + COMMIT, "image_id": IMAGE,
            "platform": "linux/amd64", "created_at": "2026-12-25T00:00:00+00:00",
            "checks": list(vc.CHECKS), "deployment_authorized": False,
        }).encode()
        (self.root / vc.ARCHIVE).write_bytes(ARCHIVE)
        (self.root / vc.MANIFEST).write_bytes(manifest)
        (self.root / vc.SUMS).write_text(
            f"{sha(ARCHIVE)}  {vc.ARCHIVE}\n{sha(manifest)}  {vc.MANIFEST}\n")
        self.args = [str(self.root), "--commit", COMMIT, "--archive-sha256", sha(ARCHIVE),
                     "--manifest-sha256", sha(manifest), "--image-id", IMAGE]

    def cli(self, inventory=None, *, raw=None, args=None):
        body = json.dumps(inventory).encode() if raw is None else raw
        return subprocess.run([sys.executable, "-B", "-m", "scripts.preflight_launch",
                               *(self.args if args is None else args)], cwd=ROOT,
                              input=body, capture_output=True, timeout=10)

    def assert_no_authority(self, report):
        for field in ("deployment_authorized", "provider_call_authorized", "target_validated",
                      "installation_verified", "independence_verified"):
            self.assertIs(report[field], False)
        self.assertIs(report["owner_review_required"], True)

    def test_missing_inventory_stays_unknown_and_read_only(self):
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        p = self.cli({})
        self.assertEqual(p.returncode, 1, p.stderr)
        report = json.loads(p.stdout)
        self.assertEqual(report["stage_assessment"], "incomplete")
        self.assertEqual(report["stage_checks"]["candidate_integrity"], "verified_bytes_manifest")
        self.assertEqual(report["later_phone_core_checks"], {"https": "unknown", "provider_quota": "unknown"})
        self.assert_no_authority(report)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})

    def test_complete_claims_only_eligible_for_manual_review(self):
        p = self.cli(VALID | {"https_confirmed": True, "provider_quota_confirmed": True})
        self.assertEqual(p.returncode, 0, p.stderr)
        report = json.loads(p.stdout)
        self.assertEqual(report["stage_assessment"], "manual_review_required")
        self.assertEqual(report["candidate_commit"], COMMIT)
        self.assertEqual(report["stage_checks"]["memory_budget"], "reported_fit_unverified")
        self.assertEqual(report["later_phone_core_checks"]["provider_quota"], "reported_ok_unverified")
        self.assert_no_authority(report)

    def test_later_https_and_core_not_offline_stage_gates(self):
        p = self.cli(VALID | {"https_confirmed": False, "provider_quota_confirmed": False})
        self.assertEqual(p.returncode, 0)
        report = json.loads(p.stdout)
        self.assertEqual(report["stage_assessment"], "manual_review_required")
        self.assertEqual(report["later_phone_core_checks"], {"https": "reported_blocker", "provider_quota": "reported_blocker"})
        self.assert_no_authority(report)

    def test_reported_blockers_and_missing_component(self):
        for key, value in (("architecture", "linux/arm64"), ("docker_available", False),
                           ("compose_available", False), ("memory_available_mib", 100),
                           ("disk_available_mib", 10), ("backup_restore_reviewed", False),
                           ("stage_isolation_reviewed", False)):
            with self.subTest(key=key):
                p = self.cli(VALID | {key: value})
                self.assertEqual(p.returncode, 1)
                report = json.loads(p.stdout)
                self.assertEqual(report["stage_assessment"], "blocked")
                self.assert_no_authority(report)
        p = self.cli(VALID | {"disk_required_mib_with_reserve": None})
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stdout)["stage_assessment"], "incomplete")

    def test_archive_lower_bound_is_not_sizing_guarantee(self):
        report = pf.build_report(VALID | {"disk_required_mib_with_reserve": 1},
                                 {"archive_bytes": 56_255_361, "source_commit": COMMIT})
        self.assertEqual(report["stage_checks"]["disk_budget"], "reported_budget_too_small")
        self.assertEqual(report["stage_assessment"], "blocked")
        self.assert_no_authority(report)

    def test_corrupted_artifact_and_wrong_expected_digest(self):
        (self.root / vc.ARCHIVE).write_bytes(ARCHIVE + b"corrupt")
        p = self.cli(VALID)
        self.assertEqual(p.returncode, 1)
        report = json.loads(p.stdout)
        self.assertEqual(report["stage_checks"]["candidate_integrity"], "rejected")
        self.assertEqual(report["stage_assessment"], "blocked")
        self.assertIsNone(report["candidate_commit"])
        self.assert_no_authority(report)
        (self.root / vc.ARCHIVE).write_bytes(ARCHIVE)
        args = self.args.copy()
        args[args.index("--manifest-sha256") + 1] = "c" * 64
        p = self.cli(VALID, args=args)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stdout)["stage_checks"]["candidate_integrity"], "rejected")

    def test_malformed_oversized_and_secret_like_fields_not_echoed(self):
        for raw in (b'{"token":"private-marker"}', b'{"architecture":"private-marker"}',
                    b'{"docker_available":1}', b'{"memory_available_mib":true}',
                    b'{"disk_available_mib":-1}', b'{"disk_required_mib_with_reserve":0}',
                    b'{"memory_available_mib":NaN}', b'{"architecture":null,"architecture":null}',
                    b'{"stage_isolation_reviewed":[]}', b'[]', b'', b'\xff',
                    b' ' * (pf.MAX_JSON_BYTES + 1)):
            with self.subTest(raw_length=len(raw)):
                p = self.cli(raw=raw)
                self.assertEqual(p.returncode, 2)
                self.assertEqual(p.stdout, b'')
                self.assertEqual(p.stderr, b'Invalid preflight inventory; no deployment.\n')

    def test_unrecognized_argument_is_not_echoed(self):
        p = self.cli({}, args=self.args + ["--private-marker"])
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, b'')
        self.assertEqual(p.stderr, b'Invalid preflight arguments; no deployment.\n')
