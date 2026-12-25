"""Explicit offline staging for AGENT controls; no live migration or deployment."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3

from agent.backup import verify_agent_backup
from agent.queue_schema import install_controls, install_dependencies, LEGACY_VERSION, CONTROL_VERSION, DEPENDENCY_VERSION, schema_version


def _stage_queue(source: Path | str, staging: Path | str, from_version, to_version, install) -> dict:
    source, staging = Path(source), Path(staging)
    if source.is_symlink() or not source.is_file() or source.resolve() == staging.resolve():
        raise ValueError("Use separate regular source and new staging paths")
    if verify_agent_backup(source)["schema_version"] != from_version:
        raise ValueError("AGENT staging source schema does not match")
    if any(os.path.lexists(str(staging)+suffix) for suffix in ("-journal","-wal","-shm")):
        raise ValueError("Staging sidecars already exist")
    fd = os.open(staging, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        # Source is opened read-only; backup captures a consistent SQLite
        # snapshot, including committed WAL pages. No active-worker assumption.
        with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro", uri=True)) as live:
            with closing(sqlite3.connect(staging)) as target:
                live.backup(target)
                if target.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
                    raise ValueError("Cannot create standalone AGENT staging snapshot")
                with target:
                    target.execute("BEGIN IMMEDIATE")
                    install(target)
                    if schema_version(target) != to_version:
                        raise ValueError("AGENT staging version mismatch")
        return verify_agent_backup(staging)
    except BaseException:
        # Only the exclusively created staging files are removed, never source.
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(str(staging)+suffix).unlink(missing_ok=True)
        raise


def stage_queue_controls(source: Path | str, staging: Path | str) -> dict:
    return _stage_queue(source,staging,LEGACY_VERSION,CONTROL_VERSION,install_controls)


def stage_queue_dependencies(source: Path | str, staging: Path | str) -> dict:
    return _stage_queue(source,staging,CONTROL_VERSION,DEPENDENCY_VERSION,install_dependencies)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--staging", type=Path, required=True)
    parser.add_argument("--dependencies",action="store_true",help="Stage explicitly from v2 to v3")
    args = parser.parse_args()
    try:
        report = (stage_queue_dependencies if args.dependencies else stage_queue_controls)(args.source,args.staging)
    except (OSError,ValueError,sqlite3.DatabaseError):
        parser.exit(1,"AGENT staging refused; original queue unchanged.\n")
    import json
    print(json.dumps(report,sort_keys=True))


if __name__ == "__main__":
    main()
