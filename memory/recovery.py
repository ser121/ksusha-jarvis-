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

from memory.sqlite_store import MemoryStore, utc_now


DB_NAME = "memory.sqlite3"
LEGACY_NAME = "data.json"
MANIFEST_NAME = "manifest.json"
FORMAT_VERSION = 1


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


def _online_snapshot(source: Path, destination: Path) -> dict:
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
    return MemoryStore.verify_backup(destination)


def verify_bundle(bundle: Path) -> dict:
    """Verify a standalone snapshot without printing any memory contents."""
    if bundle.is_symlink() or not bundle.is_dir():
        raise ValueError("Expected a snapshot directory")
    manifest_path = bundle / MANIFEST_NAME
    _require_file(manifest_path)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Invalid snapshot manifest") from error
    if not isinstance(manifest, dict) or manifest.get("format_version") != FORMAT_VERSION:
        raise ValueError("Unsupported snapshot manifest version")
    files = manifest.get("files")
    if not isinstance(files, dict) or set(files) not in ({DB_NAME}, {DB_NAME, LEGACY_NAME}):
        raise ValueError("Invalid snapshot file list")
    if {entry.name for entry in bundle.iterdir()} != set(files) | {MANIFEST_NAME}:
        raise ValueError("Unexpected or missing snapshot files")
    for name, expected in files.items():
        path = bundle / name
        _require_file(path)
        if not isinstance(expected, str) or _sha256(path) != expected:
            raise ValueError(f"Snapshot checksum mismatch: {name}")
    result = MemoryStore.verify_backup(bundle / DB_NAME)
    if result["row_counts"] != manifest.get("row_counts"):
        raise ValueError("Snapshot memory table counts do not match")
    if LEGACY_NAME in files:
        count = len(_legacy_data(bundle / LEGACY_NAME))
        if count != manifest.get("legacy_entries"):
            raise ValueError("Snapshot legacy entry count does not match")
    elif manifest.get("legacy_entries") is not None:
        raise ValueError("Snapshot legacy entry count is inconsistent")
    return manifest


def export_bundle(db: Path, destination: Path, legacy: Path | None) -> dict:
    """Write a verified private snapshot into an exclusively new directory."""
    if legacy is not None:
        _require_file(legacy)
    with _new_directory(destination):
        verification = _online_snapshot(db, destination / DB_NAME)
        files = {DB_NAME: _sha256(destination / DB_NAME)}
        legacy_entries = None
        if legacy is not None:
            _copy_private(legacy, destination / LEGACY_NAME)
            legacy_entries = len(_legacy_data(destination / LEGACY_NAME))
            files[LEGACY_NAME] = _sha256(destination / LEGACY_NAME)
        manifest = {
            "format_version": FORMAT_VERSION,
            "created_at": utc_now(),
            "files": files,
            "row_counts": verification["row_counts"],
            "legacy_entries": legacy_entries,
        }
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
            result = export_bundle(args.db, args.out, args.legacy)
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
