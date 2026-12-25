"""Read-only, offline verification of a candidate; never extracts or deploys.

The expected hashes/commit/image ID must come from an independently trusted
release record, not from this directory. This is not a signature verifier.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import stat

ARCHIVE = "k01-image.tar.gz"
MANIFEST = "manifest.json"
SUMS = "SHA256SUMS"
FILES = {ARCHIVE, MANIFEST, SUMS}
MAX_ARCHIVE_BYTES = 1024 * 1024 * 1024
MAX_MANIFEST_BYTES = 16 * 1024
MAX_SUMS_BYTES = 1024
CHECKS_V1 = (
    "loopback_health", "static_app", "owner_login", "logout_revocation",
    "memory_authorization", "chat_fails_closed_without_provider",
    "memory_persistence_after_recreate", "agent_queue_persistence",
    "private_ranked_search", "owner_memory_review_and_revision_persistence",
    "read_only_memory_tool", "voice_disabled", "container_archive_reload",
)
CHECKS_V2 = CHECKS_V1 + ("bounded_memory_preview", "local_reminder_persistence",
                      "folder_v2_staging_persistence", "folder_v2_backup_restore", "bounded_local_runner_idle")
CHECKS_V3 = CHECKS_V2 + ("links_v3_staging_persistence", "links_v3_backup_restore_boot", "staging_source_fingerprints")
CHECKS_V4 = CHECKS_V3 + ("attachments_v4_staging_persistence", "attachments_v4_backup_restore_boot",
                     "attachments_v4_archived_bytes_recovery", "attachments_v1_v2_v3_fail_closed")
CHECKS_V5 = CHECKS_V4 + ("agent_v0_controls_fail_closed", "agent_v2_control_staging_persistence",
                    "agent_v2_backup_restore_boot", "agent_v3_dependency_staging_persistence",
                    "agent_v3_backup_restore_boot", "agent_v3_interrupted_resolution_and_blocked_gate",
                    "agent_staging_source_fingerprints")
CHECKS_V6 = CHECKS_V5 + ("agent_local_service_isolated_container_lifecycle",)
CHECKS_V7 = CHECKS_V6 + ("agent_v4_offline_plan_ledger_staging_and_restore",)
CHECKS_V8 = CHECKS_V7 + ("agent_v5_staged_runtime_activation_execution_restore", "core_durable_attempt_budget_across_processes")
CHECKS_V9 = CHECKS_V8 + ("agent_v5_staged_owner_http_isolated_confirmed_run_one",)
CHECKS_V10 = CHECKS_V9 + ("agent_v5_staged_owner_terminal_report_stable_no_replay",)
CHECKS_V11 = CHECKS_V10 + ("core_owner_readiness_read_only_default_off_rollover", "agent_reviewed_plan_artifact_stdin_exact_digest_no_queue")
CHECKS_V12 = CHECKS_V11 + ("memory_chat_export_metadata_and_reviewed_private_draft_synthetic", "agent_v5_finite_local_scheduler_isolated_no_replay")
CHECKS_V13 = CHECKS_V12 + ("memory_chat_export_create_only_stage_backup_restore_synthetic", "tools_standalone_text_stats_exact_unicode_no_agent_grant")
CHECKS_V14 = CHECKS_V13 + ("memory_chat_export_reconcile_union_read_only_synthetic",)
CHECKS = CHECKS_V14 + ("exact_runtime_allowlist_synthetic_canaries_excluded",)
CHECKS_BY_VERSION = {1: CHECKS_V1, 2: CHECKS_V2, 3: CHECKS_V3, 4: CHECKS_V4, 5: CHECKS_V5, 6: CHECKS_V6, 7: CHECKS_V7, 8: CHECKS_V8, 9: CHECKS_V9, 10: CHECKS_V10, 11: CHECKS_V11, 12: CHECKS_V12, 13: CHECKS_V13, 14: CHECKS_V14, 15: CHECKS}
FIELDS = {
    "format_version", "source_commit", "image", "image_id", "platform",
    "created_at", "checks", "deployment_authorized",
}


def _hex(value, length):
    return type(value) is str and re.fullmatch(r"[a-f0-9]{%d}" % length, value) is not None


@contextmanager
def _directory(path):
    # Open each component relative to a pinned directory FD; no symlink
    # traversal, including parent components. Linux/POSIX only, fail closed.
    path = Path(path).absolute()
    if ".." in path.parts or path.anchor != "/":
        raise ValueError("Invalid candidate directory")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for part in path.parts[1:]:
            next_fd = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        yield fd
    finally:
        os.close(fd)


def _identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink)


def _read(fd, name, maximum, *, collect):
    # Nonblocking open prevents hanging on a FIFO. Never follow symlinks.
    child = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    try:
        before = os.fstat(child)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or not 1 <= before.st_size <= maximum:
            raise ValueError("Invalid candidate file")
        digest, total, data = hashlib.sha256(), 0, bytearray()
        while True:
            chunk = os.read(child, min(1024 * 1024, maximum - total + 1))
            if not chunk:
                break
            total += len(chunk)
            if total > maximum:
                raise ValueError("Candidate file exceeds bound")
            digest.update(chunk)
            if collect:
                data.extend(chunk)
        after = os.fstat(child)
        same_path = os.stat(name, dir_fd=fd, follow_symlinks=False)
        if total != before.st_size or _identity(before) != _identity(after) or _identity(after) != _identity(same_path):
            raise ValueError("Candidate file changed during verification")
        return total, digest.hexdigest(), bytes(data)
    finally:
        os.close(child)


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate manifest field")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Invalid JSON constant")


def verify_candidate(directory, *, commit, archive_sha256, manifest_sha256, image_id, platform):
    if (not _hex(commit, 40) or not _hex(archive_sha256, 64) or not _hex(manifest_sha256, 64)
            or type(image_id) is not str or not image_id.startswith("sha256:")
            or not _hex(image_id[7:], 64) or platform != "linux/amd64"):
        raise ValueError("Invalid independent expected release metadata")
    with _directory(directory) as fd:
        if set(os.listdir(fd)) != FILES:
            raise ValueError("Unexpected or missing candidate files")
        _, sums_hash, sums = _read(fd, SUMS, MAX_SUMS_BYTES, collect=True)
        _, actual_manifest, raw = _read(fd, MANIFEST, MAX_MANIFEST_BYTES, collect=True)
        expected_sums = f"{archive_sha256}  {ARCHIVE}\n{manifest_sha256}  {MANIFEST}\n".encode("ascii")
        if sums != expected_sums or actual_manifest != manifest_sha256:
            raise ValueError("Candidate metadata checksum mismatch")
        try:
            manifest = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs,
                                  parse_constant=_reject_constant)
        except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
            raise ValueError("Invalid candidate manifest") from error
        if (type(manifest) is not dict or set(manifest) != FIELDS
                or type(manifest["format_version"]) is not int or manifest["format_version"] not in CHECKS_BY_VERSION
                or manifest["deployment_authorized"] is not False
                or manifest["source_commit"] != commit or manifest["image"] != f"k01:candidate-{commit}"
                or manifest["image_id"] != image_id or manifest["platform"] != platform
                or manifest["checks"] != list(CHECKS_BY_VERSION[manifest["format_version"]])):
            raise ValueError("Candidate manifest does not match expected release")
        try:
            created = datetime.fromisoformat(manifest["created_at"])
            if created.utcoffset() != timedelta(0):
                raise ValueError("Expected UTC")
        except (TypeError, ValueError) as error:
            raise ValueError("Invalid candidate creation timestamp") from error
        size, actual_archive, _ = _read(fd, ARCHIVE, MAX_ARCHIVE_BYTES, collect=False)
        if actual_archive != archive_sha256:
            raise ValueError("Candidate archive checksum mismatch")
        # Detect changes while streaming the large file, including metadata.
        if (set(os.listdir(fd)) != FILES
                or _read(fd, MANIFEST, MAX_MANIFEST_BYTES, collect=False)[1] != manifest_sha256
                or _read(fd, SUMS, MAX_SUMS_BYTES, collect=False)[1] != sums_hash):
            raise ValueError("Candidate set changed during verification")
    return {"source_commit": commit, "image_id": image_id, "platform": platform,
            "archive_sha256": archive_sha256, "manifest_sha256": manifest_sha256,
            "archive_bytes": size, "checks": list(CHECKS_BY_VERSION[manifest["format_version"]]), "deployment_authorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--image-id", required=True)
    parser.add_argument("--platform", required=True)
    args = parser.parse_args()
    try:
        result = verify_candidate(args.directory, commit=args.commit, archive_sha256=args.archive_sha256,
                                  manifest_sha256=args.manifest_sha256, image_id=args.image_id,
                                  platform=args.platform)
    except (OSError, ValueError) as error:
        # Never echo arbitrary filenames, file content, or command output.
        parser.exit(1, f"Candidate rejected ({type(error).__name__}); no deployment.\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
