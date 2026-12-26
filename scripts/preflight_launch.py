"""Read-only, offline first-launch report. Never authorizes deployment.

Run from repository root with python -m scripts.preflight_launch.
Only the explicitly selected candidate directory and bounded JSON stdin
are read. No server, environment secrets, subprocess, network or Docker.
"""
import argparse
import json
from pathlib import Path
import sys

from scripts.verify_candidate import verify_candidate

MAX_JSON_BYTES = 4096
MAX_MIB = 16_777_216
FLAG_FIELDS = {
    "docker_available", "compose_available", "backup_restore_reviewed",
    "stage_isolation_reviewed", "https_confirmed", "provider_quota_confirmed",
}
MIB_FIELDS = {
    "memory_available_mib", "memory_required_mib_with_reserve",
    "disk_available_mib", "disk_required_mib_with_reserve",
}
FIELDS = {"architecture"} | FLAG_FIELDS | MIB_FIELDS
ARCHITECTURES = {"linux/amd64", "linux/arm64", "other"}


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate diagnostic field")
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError("Invalid JSON constant")


def parse_inventory(raw):
    """Allow only fixed, non-secret fields. Missing/null remains unknown."""
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_JSON_BYTES:
        raise ValueError("Invalid inventory size")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs,
                          parse_constant=_reject_constant)
    except (UnicodeError, RecursionError, ValueError):
        raise ValueError("Invalid inventory JSON") from None
    if type(data) is not dict or not set(data) <= FIELDS:
        raise ValueError("Invalid inventory fields")
    for key, value in data.items():
        if value is None:
            continue
        if key == "architecture":
            valid = type(value) is str and value in ARCHITECTURES
        elif key in FLAG_FIELDS:
            valid = type(value) is bool
        else:
            valid = (type(value) is int and
                     (0 if key.endswith("_available_mib") else 1) <= value <= MAX_MIB)
        if not valid:
            raise ValueError("Invalid inventory value")
    return data


def _flag(inventory, key):
    value = inventory.get(key)
    if value is None:
        return "unknown"
    return "reported_ok_unverified" if value else "reported_blocker"


def _fit(inventory, field, minimum=1):
    available = inventory.get(field + "_available_mib")
    required = inventory.get(field + "_required_mib_with_reserve")
    if available is None or required is None:
        return "unknown"
    if required < minimum:
        return "reported_budget_too_small"
    if available < required:
        return "reported_blocker"
    return "reported_fit_unverified"


def build_report(inventory, candidate):
    """Candidate is the result of the existing verifier, or None on rejection."""
    architecture = inventory.get("architecture")
    archive_min_mib = ((candidate["archive_bytes"] + 1048575) // 1048576
                       if candidate is not None else 1)
    stage = {
        "candidate_integrity": "verified_bytes_manifest" if candidate is not None else "rejected",
        "architecture": ("unknown" if architecture is None else
                         "reported_ok_unverified" if architecture == "linux/amd64" else
                         "reported_blocker"),
        "docker": _flag(inventory, "docker_available"),
        "compose": _flag(inventory, "compose_available"),
        "memory_budget": _fit(inventory, "memory"),
        "disk_budget": _fit(inventory, "disk", max(1, archive_min_mib)),
        "backup_restore": _flag(inventory, "backup_restore_reviewed"),
        "stage_isolation": _flag(inventory, "stage_isolation_reviewed"),
    }
    blocked = {"rejected", "reported_blocker", "reported_budget_too_small"}
    if blocked.intersection(stage.values()):
        assessment = "blocked"
    elif "unknown" in stage.values():
        assessment = "incomplete"
    else:
        assessment = "manual_review_required"
    return {
        "scope": "offline_candidate_and_operator_reported_inventory",
        "stage_assessment": assessment,
        "stage_checks": stage,
        "later_phone_core_checks": {
            "https": _flag(inventory, "https_confirmed"),
            "provider_quota": _flag(inventory, "provider_quota_confirmed"),
        },
        "candidate_commit": candidate["source_commit"] if candidate is not None else None,
        "target_validated": False,
        "installation_verified": False,
        "independence_verified": False,
        "deployment_authorized": False,
        "provider_call_authorized": False,
        "owner_review_required": True,
    }


class _Parser(argparse.ArgumentParser):
    def error(self, _message):
        self.exit(2, "Invalid preflight arguments; no deployment.\n")


def main():
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--image-id", required=True)
    args = parser.parse_args()
    try:
        inventory = parse_inventory(sys.stdin.buffer.read(MAX_JSON_BYTES + 1))
    except (OSError, ValueError):
        print("Invalid preflight inventory; no deployment.", file=sys.stderr)
        return 2
    try:
        candidate = verify_candidate(
            args.directory, commit=args.commit, archive_sha256=args.archive_sha256,
            manifest_sha256=args.manifest_sha256, image_id=args.image_id,
            platform="linux/amd64")
    except (OSError, ValueError):
        candidate = None
    report = build_report(inventory, candidate)
    print(json.dumps(report, indent=2))
    # 0 means the supplied phase-0 report is complete with no blocker; never
    # actual target readiness. HTTPS/quota are separate, unverified gates.
    return 0 if report["stage_assessment"] == "manual_review_required" else 1


if __name__ == "__main__":
    raise SystemExit(main())
