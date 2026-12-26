"""Explicit, backup-first migration command for legacy JSON memory.

Dry-run is the default. Use --apply and --backup to perform an import.
"""
import argparse
import hashlib
import json
from pathlib import Path

from backend.config import MEMORY_DB_PATH, MEMORY_LEGACY_JSON_PATH
from memory.sqlite_store import MemoryStore


def inspect_source(source: Path) -> tuple[dict, str]:
    raw = source.read_bytes()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Source must be valid UTF-8 JSON") from error
    if not isinstance(data, dict):
        raise ValueError("Source root must be a JSON object")
    return data, hashlib.sha256(raw).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Safely migrate legacy K-01 JSON memory to SQLite.")
    parser.add_argument("--source", type=Path, default=Path(MEMORY_LEGACY_JSON_PATH))
    parser.add_argument("--db", type=Path, default=Path(MEMORY_DB_PATH))
    parser.add_argument("--apply", action="store_true", help="Perform the import. Without this flag, only inspect.")
    parser.add_argument("--backup", type=Path, help="Required destination for a pre-migration SQLite backup.")
    args = parser.parse_args()

    try:
        data, checksum = inspect_source(args.source)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    print(f"Source: {args.source}")
    print(f"Entries: {len(data)}")
    print(f"SHA-256: {checksum}")
    print("Keys:")
    for key in data:
        print(f"  - {key}")

    if not args.apply:
        print("DRY RUN ONLY: no memory records were imported.")
        print("To apply, pass --apply --backup /safe/path/pre-migration.sqlite3")
        return 0

    if args.backup is None:
        parser.error("--backup is required together with --apply")
    if args.backup.resolve() == args.db.resolve():
        parser.error("Backup path must differ from the database path")
    if args.backup.exists():
        parser.error("Backup destination already exists; choose a new path")

    store = MemoryStore(args.db)
    store.backup_to(args.backup)
    result = store.migrate_legacy_json(args.source, expected_checksum=checksum)
    imported = result.get("imported", 0)
    if result.get("status") == "completed" and imported != len(data):
        raise RuntimeError(f"Import count mismatch: expected {len(data)}, got {imported}")

    actual = store.list_items("sergio") + store.list_items("sergio", status="archived")
    legacy_items = [item for item in actual if item["source_type"] == "legacy_json" and item["source_ref"] == checksum]
    if len(legacy_items) != len(data):
        raise RuntimeError("Post-migration verification failed; preserve both source and backup for investigation")

    print(f"Migration: {result['status']}")
    print(f"Imported this run: {imported}")
    print(f"Verified records for source checksum: {len(legacy_items)}")
    print(f"Backup: {args.backup}")
    print("Original JSON was not modified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
