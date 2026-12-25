"""Export, verify and rehearse recovery of a K-01 memory snapshot.

Only explicit paths are read. The live database is opened read-only, and
backup and restore commands refuse an existing destination directory.
"""
import argparse
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3

from memory.sqlite_store import MemoryStore, utc_now, strict_json_loads
from agent.backup import verify_agent_backup


DB_NAME = "memory.sqlite3"
LEGACY_NAME = "data.json"
AGENT_NAME = "agent.sqlite3"
MANIFEST_NAME = "manifest.json"
FORMAT_VERSION = 1
AGENT_FORMAT_VERSION = 2
AGENT_CONTROL_FORMAT_VERSION = 3
AGENT_DEPENDENCY_FORMAT_VERSION = 4
AGENT_PLAN_FORMAT_VERSION = 5
AGENT_PLAN_RUNTIME_FORMAT_VERSION = 6
MAX_MANIFEST_BYTES = 64 * 1024


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _write_private(path: Path, data: bytes = b"") -> None:
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)


def _require_file(path: Path) -> None:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected regular file: {path.name}")


def _legacy_data(path: Path) -> dict:
    _require_file(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Legacy source must be valid UTF-8 JSON") from error
    if not isinstance(data, dict):
        raise ValueError("Legacy source root must be a JSON object")
    return data


@contextmanager
def _new_directory(path: Path):
    # Exclusive creation also rejects symlinks, existing empty directories,
    # and accidental attempts to restore directly over production.
    path.mkdir(mode=0o700, exist_ok=False)
    try:
        yield
    except BaseException:
        shutil.rmtree(path)
        raise


def _copy_private(source: Path, target: Path) -> None:
    _write_private(target)
    with source.open("rb") as reader, target.open("wb") as writer:
        shutil.copyfileobj(reader, writer)


def _verify_memory_snapshot(path: Path) -> dict:
    result = MemoryStore.verify_backup(path)
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )}
    if tables != set(result["row_counts"]):
        raise ValueError("Memory snapshot contains unrecognized tables; keep other data separate")
    return result


def _online_snapshot(source: Path, destination: Path, verifier=_verify_memory_snapshot) -> dict:
    _require_file(source)
    _write_private(destination)
    uri = source.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as live:
        with closing(sqlite3.connect(destination)) as snapshot:
            live.backup(snapshot)
            # Make the exported file self-contained (no WAL/SHM sidecars).
            mode = snapshot.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
            if mode != "delete":
                raise ValueError("Cannot create standalone SQLite snapshot")
    return verifier(destination)


def verify_bundle(bundle: Path) -> dict:
    """Verify a standalone snapshot without printing any memory contents."""
    if bundle.is_symlink() or not bundle.is_dir():
        raise ValueError("Expected a snapshot directory")
    manifest_path = bundle / MANIFEST_NAME
    _require_file(manifest_path)
    try:
        with manifest_path.open("rb") as stream:
            raw=stream.read(MAX_MANIFEST_BYTES+1)
        if len(raw)>MAX_MANIFEST_BYTES:
            raise ValueError("Snapshot manifest exceeds limit")
        manifest=strict_json_loads(raw.decode("utf-8",errors="strict"))
    except (ValueError,TypeError,RecursionError,OverflowError):
        raise ValueError("Invalid snapshot manifest") from None
    if not isinstance(manifest, dict) or type(manifest.get("format_version")) is not int or manifest.get("format_version") not in (FORMAT_VERSION, AGENT_FORMAT_VERSION, AGENT_CONTROL_FORMAT_VERSION, AGENT_DEPENDENCY_FORMAT_VERSION, AGENT_PLAN_FORMAT_VERSION, AGENT_PLAN_RUNTIME_FORMAT_VERSION):
        raise ValueError("Unsupported snapshot manifest version")
    if manifest["format_version"] in (AGENT_PLAN_FORMAT_VERSION,AGENT_PLAN_RUNTIME_FORMAT_VERSION):
        runtime_fields={"agent_plan_runtime"} if manifest["format_version"]==AGENT_PLAN_RUNTIME_FORMAT_VERSION else set()
        if (set(manifest)!={"format_version","created_at","files","row_counts","legacy_entries",
                           "agent_status_counts","agent_schema_version","agent_controls",
                           "agent_dependencies","agent_plans"}|runtime_fields
                or type(manifest["row_counts"]) is not dict
                or any(type(n) is not int for n in manifest["row_counts"].values())
                or type(manifest["agent_status_counts"]) is not dict
                or any(type(n) is not int for n in manifest["agent_status_counts"].values())
                or (manifest["legacy_entries"] is not None and type(manifest["legacy_entries"]) is not int)):
            raise ValueError("Invalid AGENT plan snapshot manifest")
    files = manifest.get("files")
    required = {DB_NAME}
    if manifest["format_version"] in (AGENT_FORMAT_VERSION, AGENT_CONTROL_FORMAT_VERSION, AGENT_DEPENDENCY_FORMAT_VERSION, AGENT_PLAN_FORMAT_VERSION, AGENT_PLAN_RUNTIME_FORMAT_VERSION):
        required.add(AGENT_NAME)
    if not isinstance(files, dict) or set(files) not in (required, required | {LEGACY_NAME}):
        raise ValueError("Invalid snapshot file list")
    if {entry.name for entry in bundle.iterdir()} != set(files) | {MANIFEST_NAME}:
        raise ValueError("Unexpected or missing snapshot files")
    for name, expected in files.items():
        path = bundle / name
        _require_file(path)
        if not isinstance(expected, str) or _sha256(path) != expected:
            raise ValueError(f"Snapshot checksum mismatch: {name}")
    result = _verify_memory_snapshot(bundle / DB_NAME)
    if result["row_counts"] != manifest.get("row_counts"):
        raise ValueError("Snapshot memory table counts do not match")
    if LEGACY_NAME in files:
        count = len(_legacy_data(bundle / LEGACY_NAME))
        if count != manifest.get("legacy_entries"):
            raise ValueError("Snapshot legacy entry count does not match")
    elif manifest.get("legacy_entries") is not None:
        raise ValueError("Snapshot legacy entry count is inconsistent")
    if AGENT_NAME in files:
        result = verify_agent_backup(bundle / AGENT_NAME)
        if result["status_counts"] != manifest.get("agent_status_counts"):
            raise ValueError("Snapshot AGENT task counts do not match")
        if manifest["format_version"] in (AGENT_CONTROL_FORMAT_VERSION,AGENT_DEPENDENCY_FORMAT_VERSION,AGENT_PLAN_FORMAT_VERSION,AGENT_PLAN_RUNTIME_FORMAT_VERSION):
            expected_version = (5 if manifest["format_version"]==AGENT_PLAN_RUNTIME_FORMAT_VERSION else
                                4 if manifest["format_version"]==AGENT_PLAN_FORMAT_VERSION else
                                3 if manifest["format_version"]==AGENT_DEPENDENCY_FORMAT_VERSION else 2)
            controls = manifest.get("agent_controls")
            if (result["schema_version"] != expected_version or type(manifest.get("agent_schema_version")) is not int or
                    manifest["agent_schema_version"] != expected_version or type(controls) is not dict or
                    set(controls) != {"priority_counts","paused_count"} or type(controls["paused_count"]) is not int or
                    type(controls["priority_counts"]) is not dict or
                    any(type(n) is not int for n in controls["priority_counts"].values()) or
                    result["controls"] != controls):
                raise ValueError("Snapshot AGENT controls do not match")
            if expected_version in (3,4,5):
                dependencies = manifest.get("agent_dependencies")
                if (type(dependencies) is not dict or any(type(n) is not int for n in dependencies.values()) or
                        dependencies != result["dependencies"]):
                    raise ValueError("Snapshot AGENT dependency counts do not match")
            elif "agent_dependencies" in manifest:
                raise ValueError("Control-only AGENT snapshot cannot contain dependency graph")
            if expected_version in (4,5):
                plans=manifest.get("agent_plans")
                if (type(plans) is not dict or set(plans)!={"plan_count","step_count","intent_format_version"}
                        or any(type(n) is not int for n in plans.values()) or result["plans"]!=plans):
                    raise ValueError("Snapshot AGENT plan ledger counts do not match")
            elif "agent_plans" in manifest:
                raise ValueError("Earlier AGENT snapshot cannot contain plan ledger")
            if expected_version==5:
                runtime=manifest.get("agent_plan_runtime")
                if (type(runtime) is not dict or set(runtime)!={"activated_plan_count","execution_counts"}
                        or type(runtime["activated_plan_count"]) is not int or type(runtime["execution_counts"]) is not dict
                        or any(type(n) is not int for n in runtime["execution_counts"].values()) or result["runtime"]!=runtime):
                    raise ValueError("Snapshot AGENT plan runtime counts do not match")
            elif "agent_plan_runtime" in manifest:
                raise ValueError("Earlier AGENT snapshot cannot contain plan runtime")

        elif result["schema_version"] != 0 or "agent_schema_version" in manifest or "agent_controls" in manifest or "agent_dependencies" in manifest or "agent_plans" in manifest or "agent_plan_runtime" in manifest:
            raise ValueError("Legacy AGENT snapshot cannot contain control schema")
    elif manifest.get("agent_status_counts") is not None or "agent_schema_version" in manifest or "agent_controls" in manifest or "agent_dependencies" in manifest or "agent_plans" in manifest or "agent_plan_runtime" in manifest:
        raise ValueError("Snapshot AGENT counts are inconsistent")
    return manifest


def export_bundle(db: Path, destination: Path, legacy: Path | None, agent: Path | None = None) -> dict:
    """Write a verified private snapshot into an exclusively new directory."""
    _require_file(db)
    if legacy is not None:
        _require_file(legacy)
    if agent is not None:
        _require_file(agent)
        for other in (db, legacy):
            if other is not None and (agent.resolve() == other.resolve() or agent.samefile(other)):
                raise ValueError("AGENT snapshot source must be separate from memory data")
        # Reject the wrong database before copying it, then verify the snapshot too.
        verify_agent_backup(agent)
    with _new_directory(destination):
        verification = _online_snapshot(db, destination / DB_NAME)
        files = {DB_NAME: _sha256(destination / DB_NAME)}
        legacy_entries = None
        if legacy is not None:
            _copy_private(legacy, destination / LEGACY_NAME)
            legacy_entries = len(_legacy_data(destination / LEGACY_NAME))
            files[LEGACY_NAME] = _sha256(destination / LEGACY_NAME)
        agent_status_counts = None
        agent_report = None
        if agent is not None:
            agent_report = _online_snapshot(agent, destination / AGENT_NAME, verify_agent_backup)
            files[AGENT_NAME] = _sha256(destination / AGENT_NAME)
            agent_status_counts = agent_report["status_counts"]
        manifest = {
            "format_version": (AGENT_PLAN_RUNTIME_FORMAT_VERSION if agent_report and agent_report["schema_version"] == 5
                               else AGENT_PLAN_FORMAT_VERSION if agent_report and agent_report["schema_version"] == 4
                               else AGENT_DEPENDENCY_FORMAT_VERSION if agent_report and agent_report["schema_version"] == 3
                               else AGENT_CONTROL_FORMAT_VERSION if agent_report and agent_report["schema_version"] == 2
                               else AGENT_FORMAT_VERSION if agent is not None else FORMAT_VERSION),
            "created_at": utc_now(),
            "files": files,
            "row_counts": verification["row_counts"],
            "legacy_entries": legacy_entries,
        }
        if agent is not None:
            manifest["agent_status_counts"] = agent_status_counts
            if agent_report["schema_version"] in (2,3,4,5):
                manifest["agent_schema_version"] = agent_report["schema_version"]
                manifest["agent_controls"] = agent_report["controls"]
            if agent_report["schema_version"] in (3,4,5):
                manifest["agent_dependencies"] = agent_report["dependencies"]
            if agent_report["schema_version"] in (4,5):
                manifest["agent_plans"] = agent_report["plans"]
            if agent_report["schema_version"] == 5:
                manifest["agent_plan_runtime"] = agent_report["runtime"]
        _write_private(
            destination / MANIFEST_NAME,
            (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        )
        return verify_bundle(destination)


def restore_bundle(bundle: Path, destination: Path) -> dict:
    """Copy a verified bundle into a new directory, then verify the copy."""
    manifest = verify_bundle(bundle)
    with _new_directory(destination):
        for name in (*manifest["files"], MANIFEST_NAME):
            _copy_private(bundle / name, destination / name)
        restored = verify_bundle(destination)
        if restored != manifest:
            raise ValueError("Snapshot manifest changed during restoration")
        return restored


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="Export memory into a new directory")
    backup.add_argument("--db", type=Path, required=True)
    backup.add_argument("--out", type=Path, required=True)
    backup.add_argument("--agent", type=Path, help="Include the separate AGENT queue (optional; no auto-run)")
    legacy = backup.add_mutually_exclusive_group(required=True)
    legacy.add_argument("--legacy", type=Path, help="Include the original legacy JSON")
    legacy.add_argument("--no-legacy", action="store_true", help="Explicitly omit legacy JSON")
    verify = commands.add_parser("verify", help="Check snapshot integrity and completeness")
    verify.add_argument("--bundle", type=Path, required=True)
    restore = commands.add_parser("restore", help="Recover into a new directory, never in place")
    restore.add_argument("--bundle", type=Path, required=True)
    restore.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "backup":
            result = export_bundle(args.db, args.out, args.legacy, args.agent)
        elif args.command == "verify":
            result = verify_bundle(args.bundle)
        else:
            result = restore_bundle(args.bundle, args.out)
    except (OSError, ValueError, sqlite3.DatabaseError) as error:
        parser.exit(1, f"Memory recovery failed: {error}\n")
    print(f"Memory recovery {args.command}: verified")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
