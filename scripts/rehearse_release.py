"""Synthetic-only release rehearsal. No input paths, Docker, SSH or network.

All stores, config markers, and candidate bytes are generated under an
exclusive temporary directory. The active release/traffic gate is a model,
not a switch to real services. No user data or environment secrets are read.
"""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile

from agent.tasks import TaskStore
from backend.sessions import SessionStore
from memory.recovery import export_bundle, verify_bundle, restore_bundle, DB_NAME, AGENT_NAME
from memory.sqlite_store import MemoryStore
from scripts import verify_candidate as vc


SCENARIOS = ("success", "candidate_corrupt", "insufficient_disk", "writers_active",
             "schema_mismatch", "backup_corrupt", "preflight_unhealthy",
             "post_switch_unhealthy", "rollback_unhealthy")
MIN_FREE_BYTES = 16 * 1024 * 1024  # only this tiny synthetic fixture
TOKEN = "fixture-session-never-real"


def _hashes(root):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir()
            if p.is_file()}


def _candidate(root, corrupt):
    root.mkdir(mode=0o700)
    commit, image_id = "1" * 40, "sha256:" + "2" * 64
    manifest = {"format_version": 12, "source_commit": commit,
                "image": "k01:candidate-" + commit, "image_id": image_id,
                "platform": "linux/amd64", "created_at": "2026-12-25T00:00:00+00:00",
                "checks": list(vc.CHECKS), "deployment_authorized": False}
    raw, archive = json.dumps(manifest).encode(), b"synthetic release marker, not a Docker archive"
    mh, ah = hashlib.sha256(raw).hexdigest(), hashlib.sha256(archive).hexdigest()
    (root / vc.MANIFEST).write_bytes(raw)
    (root / vc.ARCHIVE).write_bytes(archive + (b"tamper" if corrupt else b""))
    (root / vc.SUMS).write_text(f"{ah}  {vc.ARCHIVE}\n{mh}  {vc.MANIFEST}\n")
    return vc.verify_candidate(root, commit=commit, archive_sha256=ah, manifest_sha256=mh,
                               image_id=image_id, platform="linux/amd64")


def rehearse(scenario="success"):
    if scenario not in SCENARIOS:
        raise ValueError("Unknown synthetic scenario")
    # Do not accept caller paths or honor environment TMPDIR.
    with tempfile.TemporaryDirectory(prefix="k01-synthetic-", dir="/tmp") as temp:
        root = Path(temp)
        old = root / "synthetic-old"
        old.mkdir(mode=0o700)
        db, agent, legacy = old / DB_NAME, old / AGENT_NAME, old / "data.json"
        legacy.write_text('{"fixture":"synthetic"}')
        memory = MemoryStore(db)
        memory.migrate_legacy_json(legacy)
        memory.add_item("sergio", "fact", "Synthetic", {"fixture": True})
        queue = TaskStore(agent)
        queued = queue.schedule("clock.now", {})
        # No worker runs; pending task intentionally remains pending.
        old_sessions = SessionStore(old / "sessions.sqlite3")
        old_sessions.register(TOKEN, expires_at=100, now=1)
        (old / "config.marker").write_text("synthetic previous config")
        (old / "image.marker").write_text("synthetic previous image")
        # No active writers in this generated fixture. Compact standalone
        # source for byte-for-byte assertions (WAL recovery tested separately).
        with closing(sqlite3.connect(db)) as conn:
            conn.execute("PRAGMA journal_mode=DELETE")
            if scenario == "schema_mismatch":
                conn.execute("PRAGMA user_version=999")
        baseline = _hashes(old)
        bundle, staging = root / "backup", root / "staging"
        report = {"scenario": scenario, "synthetic_only": True, "deployment_authorized": False,
                  "active_release": "previous", "traffic_open": True, "events": [],
                  "backup_verified": False, "restore_verified": False,
                  "new_session_required": False, "source_preserved": False, "backup_preserved": False}
        events = report["events"]
        backup_hashes = None

        def result(status, reason=None):
            report["status"] = status
            report["reason"] = reason
            report["source_preserved"] = _hashes(old) == baseline
            report["backup_preserved"] = backup_hashes is not None and _hashes(bundle) == backup_hashes
            if not report["source_preserved"]:
                raise RuntimeError("Synthetic source changed")
            return report

        try:
            _candidate(root / "candidate", scenario == "candidate_corrupt")
        except (ValueError, OSError):
            return result("blocked", "candidate_rejected")
        events.append("candidate_verified")
        if scenario == "insufficient_disk" or shutil.disk_usage(root).free < MIN_FREE_BYTES:
            return result("blocked", "insufficient_disk")
        if scenario == "writers_active":
            return result("blocked", "writers_not_quiesced")
        # Model only: production writers/runner/traffic must actually stop
        # under an approved maintenance window before multi-store backup.
        report["traffic_open"] = False
        events.append("writers_and_runner_quiesced")
        try:
            manifest = export_bundle(db, bundle, legacy, agent)
            if scenario == "backup_corrupt":
                with (bundle / DB_NAME).open("ab") as stream:
                    stream.write(b"synthetic corruption")
            if verify_bundle(bundle) != manifest:
                raise ValueError("Unexpected manifest change")
        except (OSError, sqlite3.DatabaseError, ValueError):
            return result("blocked", "backup_rejected")
        backup_hashes = _hashes(bundle)
        report["backup_verified"] = True
        events.append("backup_verified")
        try:
            restored = restore_bundle(bundle, staging)
            if restored != manifest or verify_bundle(staging) != manifest:
                raise ValueError("Restore mismatch")
            if (staging / "sessions.sqlite3").exists():
                raise ValueError("Session allowlist must not be restored")
            report["restore_verified"] = True
            events.append("restore_verified")
            # Validate actual restored records; do not run the AGENT worker.
            new_queue = TaskStore(staging / AGENT_NAME)
            if new_queue.get(queued["id"])["status"] != "queued":
                raise ValueError("Queue changed")
            clone = MemoryStore(staging / DB_NAME)
            if not any(row["title"] == "Synthetic" for row in clone.list_items("sergio")):
                raise ValueError("Memory lost")
            new_sessions = SessionStore(root / "candidate-runtime" / "sessions.sqlite3")
            if new_sessions.is_active(TOKEN, now=2):
                raise ValueError("Old session revived")
            report["new_session_required"] = True
            if scenario == "preflight_unhealthy":
                return result("blocked", "staging_health_failed")
        except (OSError, ValueError, sqlite3.DatabaseError):
            return result("blocked", "restore_rejected")
        events.append("staging_health_ok")
        report["active_release"] = "candidate"
        events.append("simulated_switch")
        # No live traffic/worker resumes before final health gate.
        if scenario in ("post_switch_unhealthy", "rollback_unhealthy"):
            events.append("post_switch_health_failed")
            report["active_release"] = "previous"
            events.append("simulated_rollback")
            rollback_session = SessionStore(root / "rollback-runtime" / "sessions.sqlite3")
            if rollback_session.is_active(TOKEN, now=2):
                raise RuntimeError("Old session revived on rollback")
            if verify_bundle(bundle) != manifest:
                return result("blocked", "rollback_backup_rejected")
            if scenario == "rollback_unhealthy":
                return result("blocked", "rollback_health_failed")
            events.append("rollback_health_ok")
            report["traffic_open"] = True
            return result("rolled_back", "post_switch_health_failed")
        events.append("post_switch_health_ok")
        report["traffic_open"] = True
        return result("passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="success")
    args = parser.parse_args()
    report = rehearse(args.scenario)
    print(json.dumps(report, indent=2))
    return 0 if report["status"] in ("passed", "rolled_back") else 1


if __name__ == "__main__":
    raise SystemExit(main())
