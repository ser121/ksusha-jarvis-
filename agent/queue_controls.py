"""Explicit offline staging for AGENT controls; no live migration or deployment."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import stat

from agent.backup import verify_agent_backup
from agent.queue_schema import install_controls, install_dependencies, LEGACY_VERSION, CONTROL_VERSION, DEPENDENCY_VERSION, schema_version


def _stage_queue(source: Path | str, staging: Path | str, from_version, to_version, install, validator=schema_version) -> dict:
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
                    if validator(target) != to_version:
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


def stage_plan_ledger(source: Path | str, staging: Path | str) -> dict:
    from agent.plan_ledger import install_plan_ledger, plan_schema_version, PLAN_VERSION
    from agent.local_service import canonical_queue, require_separate_store
    from backend.config import AGENT_DB_PATH, MEMORY_DB_PATH, MEMORY_LEGACY_JSON_PATH, SESSION_DB_PATH
    budget=os.getenv("AI_REMOTE_DURABLE_BUDGET_PATH")
    protected=(MEMORY_DB_PATH,MEMORY_LEGACY_JSON_PATH,SESSION_DB_PATH,*((budget,) if budget else ()))
    source,_=canonical_queue(source)
    require_separate_store(source,*protected)
    # Exclusive creation is only safe if the destination directory itself
    # is owner-controlled. Resolve the parent once, before the new file exists.
    candidate=Path(staging)
    parent=candidate.parent.resolve(strict=True)
    info=parent.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or stat.S_IMODE(info.st_mode)&0o022:
        raise ValueError("AGENT plan staging destination directory is not owner-controlled")
    staging=parent/candidate.name
    require_separate_store(staging,source,AGENT_DB_PATH,*protected)
    with source.open("rb") as stream:header=stream.read(100)
    if len(header)!=100 or header[18:20]!=b"\x01\x01":
        raise ValueError("Standalone staged AGENT v3 source required")
    return _stage_queue(source,staging,DEPENDENCY_VERSION,PLAN_VERSION,install_plan_ledger,plan_schema_version)


def stage_plan_runtime(source: Path | str, staging: Path | str) -> dict:
    from agent.plan_runtime import install_plan_runtime,runtime_schema_version,_standalone,_protected,VERSION
    from agent.local_service import require_separate_store
    from agent.queue_schema import PLAN_VERSION
    protected=_protected(())
    source,_=_standalone(source,version=PLAN_VERSION,protected=protected)
    candidate=Path(staging);parent=candidate.parent.resolve(strict=True);info=parent.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or stat.S_IMODE(info.st_mode)&0o022:
        raise ValueError("AGENT runtime staging destination directory is not owner-controlled")
    staging=parent/candidate.name
    require_separate_store(staging,source,*protected)
    if any(os.path.lexists(str(staging)+suffix) for suffix in (".worker.lock",".worker-status.json")):
        raise ValueError("AGENT runtime staging destination has worker companions")
    return _stage_queue(source,staging,PLAN_VERSION,VERSION,install_plan_runtime,runtime_schema_version)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--staging", type=Path, required=True)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--dependencies",action="store_true",help="Stage explicitly from v2 to v3")
    modes.add_argument("--plans",action="store_true",help="Stage explicitly from v3 to offline-only v4 plan ledger")
    modes.add_argument("--plan-runtime",action="store_true",help="Stage explicitly from v4 to v5 local plan runtime")
    args = parser.parse_args()
    try:
        report = (stage_plan_runtime if args.plan_runtime else stage_plan_ledger if args.plans else stage_queue_dependencies if args.dependencies else stage_queue_controls)(args.source,args.staging)
    except (OSError,ValueError,sqlite3.DatabaseError):
        parser.exit(1,"AGENT staging refused; original queue unchanged.\n")
    import json
    print(json.dumps(report,sort_keys=True))


if __name__ == "__main__":
    main()
