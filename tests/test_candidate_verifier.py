import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import verify_candidate as vc

COMMIT = "a" * 40
IMAGE = "sha256:" + "b" * 64
ARCHIVE = b"synthetic archive; not a Docker image"


def sha(data):
    return hashlib.sha256(data).hexdigest()


class CandidateVerifierTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "candidate"
        self.root.mkdir()
        self.manifest = {
            "format_version": 15, "source_commit": COMMIT, "image": "k01:candidate-" + COMMIT,
            "image_id": IMAGE, "platform": "linux/amd64", "created_at": "2026-12-25T00:00:00+00:00",
            "checks": list(vc.CHECKS), "deployment_authorized": False,
        }
        (self.root / vc.ARCHIVE).write_bytes(ARCHIVE)
        self.write_metadata()

    def write_metadata(self, raw=None):
        raw = json.dumps(self.manifest).encode() if raw is None else raw
        (self.root / vc.MANIFEST).write_bytes(raw)
        self.expected = dict(commit=COMMIT, archive_sha256=sha(ARCHIVE),
                             manifest_sha256=sha(raw), image_id=IMAGE, platform="linux/amd64")
        (self.root / vc.SUMS).write_text(f"{sha(ARCHIVE)}  {vc.ARCHIVE}\n{sha(raw)}  {vc.MANIFEST}\n")

    def verify(self, **overrides):
        return vc.verify_candidate(self.root, **(self.expected | overrides))

    def test_exact_metadata_and_bytes_read_only(self):
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        report = self.verify()
        self.assertFalse(report["deployment_authorized"])
        self.assertEqual(report["archive_bytes"], len(ARCHIVE))
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.root.iterdir()})

    def test_corruption_and_independent_digest(self):
        (self.root / vc.ARCHIVE).write_bytes(ARCHIVE + b"bad")
        with self.assertRaises(ValueError):
            self.verify()
        (self.root / vc.ARCHIVE).write_bytes(ARCHIVE)
        with self.assertRaises(ValueError):
            self.verify(manifest_sha256="c" * 64)
        with self.assertRaises(ValueError):
            self.verify(image_id="sha256:" + "c" * 64)

    def test_strict_manifest_even_with_matching_hash(self):
        original = self.manifest.copy()
        for key, val in [("format_version", True), ("deployment_authorized", 0), ("deployment_authorized", True),
                         ("checks", list(vc.CHECKS[:-1])), ("source_commit","c"*40), ("created_at","now"),
                         ("platform","linux/arm64"), ("image","different")]:
            with self.subTest(key=key,val=val):
                self.manifest = original | {key:val}
                self.write_metadata()
                with self.assertRaises(ValueError):
                    self.verify()
        self.manifest = original
        raw = json.dumps(original).encode()[:-1] + b', "format_version": 1}'
        self.write_metadata(raw)
        with self.assertRaises(ValueError):
            self.verify()

    def test_checksum_file_no_traversal_duplicates_extra(self):
        good = (self.root / vc.SUMS).read_bytes()
        for bad in (good.replace(b"k01-image.tar.gz", b"../k01-image.tar.gz"), good + good, good[::-1]):
            (self.root / vc.SUMS).write_bytes(bad)
            with self.assertRaises(ValueError):
                self.verify()
        (self.root / vc.SUMS).write_bytes(good)
        (self.root / "unexpected").touch()
        with self.assertRaises(ValueError):
            self.verify()

    def test_symlink_hardlink_fifo_and_parent_symlink(self):
        path = self.root / vc.ARCHIVE
        other = self.root.parent / "other"
        other.write_bytes(ARCHIVE)
        path.unlink()
        for create in (lambda: path.symlink_to(other), lambda: os.link(other,path), lambda: os.mkfifo(path)):
            create()
            with self.assertRaises((ValueError,OSError)):
                self.verify()
            path.unlink()
        path.write_bytes(ARCHIVE)
        link = self.root.parent / "alias"
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises((ValueError,OSError)):
            vc.verify_candidate(link, **self.expected)

    def test_stream_bound_before_large_read(self):
        with patch.object(vc,"MAX_ARCHIVE_BYTES",len(ARCHIVE)-1):
            with self.assertRaises(ValueError):
                self.verify()

    def test_artifact_builder_contract_matches_verifier(self):
        import ast
        script = (Path(__file__).resolve().parents[1] / "scripts/prepare_candidate.sh").read_text()
        body = script.split("<<'PY'\n",1)[1].split("\nPY\n",1)[0]
        manifest_node = next(node.value for node in ast.parse(body).body
                             if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name)
                             and node.targets[0].id=="manifest")
        fields = {ast.literal_eval(key):val for key,val in zip(manifest_node.keys,manifest_node.values)}
        self.assertEqual(set(fields),vc.FIELDS)
        self.assertEqual(ast.literal_eval(fields["checks"]),list(vc.CHECKS))
        self.assertEqual(ast.literal_eval(fields["format_version"]),15)
        self.assertIs(ast.literal_eval(fields["deployment_authorized"]),False)
        self.assertIn("python scripts/verify_candidate.py",script)
        self.assertIn("--network none --read-only", script)
        self.assertIn("< tests/test_agent_local_service.py", script)
        self.assertIn("result.testsRun != 9 or result.skipped", script)
        self.assertIn("--network none --read-only --user 10001",script)
        self.assertIn("--synthetic-only < scripts/agent_plan_ledger_release_smoke.py",script)
        self.assertIn("--synthetic-only < scripts/core_budget_release_smoke.py",script)
        self.assertIn("--synthetic-only < scripts/agent_plan_runtime_api_release_smoke.py",script)
        for name in ("core_readiness_release_smoke.py", "agent_plan_artifact_release_smoke.py",
                     "chat_export_release_smoke.py", "agent_plan_scheduler_release_smoke.py",
                     "chat_export_stage_release_smoke.py", "text_stats_release_smoke.py",
                     "chat_export_reconcile_release_smoke.py"):
            gate="--synthetic-only < scripts/"+name
            self.assertIn(gate,script)
            self.assertLess(script.index(gate),script.index("mkdir \"$export_dir\""))
        self.assertLess(script.index("--synthetic-only < scripts/agent_plan_runtime_api_release_smoke.py"),script.index("mkdir \"$export_dir\""))
        self.assertLess(script.index("--synthetic-only < scripts/agent_plan_ledger_release_smoke.py"),script.index("mkdir \"$export_dir\""))
        self.assertLess(script.index("K-01 isolated container worker lifecycle 9 tests: OK"), script.index("mkdir \"$export_dir\""))

    def test_legacy_manifest_still_verifies_exact_older_check_set(self):
        self.manifest["format_version"]=1
        self.manifest["checks"]=list(vc.CHECKS_V1)
        self.write_metadata()
        self.assertEqual(self.verify()["checks"],list(vc.CHECKS_V1))
        self.manifest["format_version"]=2
        self.write_metadata()
        with self.assertRaises(ValueError):self.verify()


    def test_all_fifteen_exact_sets_are_not_interchangeable(self):
        versions = ((1, vc.CHECKS_V1), (2, vc.CHECKS_V2), (3, vc.CHECKS_V3),
                    (4, vc.CHECKS_V4), (5, vc.CHECKS_V5), (6, vc.CHECKS_V6),
                    (7, vc.CHECKS_V7), (8, vc.CHECKS_V8), (9, vc.CHECKS_V9), (10, vc.CHECKS_V10), (11, vc.CHECKS_V11), (12, vc.CHECKS_V12), (13, vc.CHECKS_V13), (14, vc.CHECKS_V14), (15, vc.CHECKS))
        for version, own_checks in versions:
            self.manifest["format_version"] = version
            self.manifest["checks"] = list(own_checks)
            self.write_metadata()
            self.assertEqual(self.verify()["checks"], list(own_checks))
            for other_version, other_checks in versions:
                if other_version == version:
                    continue
                self.manifest["checks"] = list(other_checks)
                self.write_metadata()
                with self.assertRaises(ValueError):
                    self.verify()
