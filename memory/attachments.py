"""Explicit staged v4 attachment store; no HTTP routes or auto migration."""
import argparse
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
import uuid

from memory.attachment_schema import (
    ATTACHMENT_SCHEMA_VERSION, ATTACHMENT_TABLES, ATTACHMENT_SCHEMA_STATEMENTS,
    MAX_OWNER_BYTES, MAX_OWNER_ATTACHMENTS, validate_payload,
)
from memory.folder_schema import MAX_REVISION
from memory.folders import MAX_LIST_LIMIT, _check_page, _check_revision, _audit, FolderStore
from memory.link_schema import LINK_SCHEMA_VERSION, tables_for_version, valid_link_id
from memory.links import LinkStore
from memory.sqlite_store import MemoryStore, _database, utc_now


class AttachmentUnavailable(ValueError):
    pass


class AttachmentConflict(ValueError):
    pass


def create_attachment_staging(source, destination):
    """Explicit v3 -> new v4 copy, never an in-place operation."""
    from memory.recovery import _online_snapshot
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve() or source.is_symlink() or not source.is_file():
        raise ValueError("Expected distinct regular input and new staging database")
    if destination.exists() or destination.is_symlink() or any(
        Path(str(destination)+suffix).exists() or Path(str(destination)+suffix).is_symlink()
        for suffix in ("-wal", "-shm", "-journal")
    ):
        raise ValueError("Staging destination must be new")
    if MemoryStore.verify_backup(source)["schema_version"] != LINK_SCHEMA_VERSION:
        raise ValueError("Attachment staging requires an existing v3 source")
    before = _online_snapshot(source, destination)
    if before["schema_version"] != LINK_SCHEMA_VERSION:
        raise ValueError("Staging snapshot schema changed")
    with _database(destination) as c:
        c.execute("BEGIN IMMEDIATE")
        for statement in ATTACHMENT_SCHEMA_STATEMENTS:
            c.execute(statement)
        c.execute("PRAGMA user_version=4")
    result = MemoryStore.verify_backup(destination)
    if result["schema_version"] != ATTACHMENT_SCHEMA_VERSION or any(
        result["row_counts"][key] != count for key, count in before["row_counts"].items()
    ) or any(result["row_counts"][key] != 0 for key in ATTACHMENT_TABLES):
        raise ValueError("Attachment staging migration changed original rows")
    return result


@contextmanager
def _attachment_db(path):
    if path.is_symlink() or not path.is_file():
        raise AttachmentUnavailable("Attachments unavailable")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw", uri=True, timeout=5)) as c:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        if c.execute("PRAGMA user_version").fetchone()[0] != ATTACHMENT_SCHEMA_VERSION:
            raise AttachmentUnavailable("Attachments unavailable")
        with c:
            yield c


_COLUMNS = "id,item_id,filename,media_type,size,sha256,status,revision,created_at,updated_at"


class AttachmentStore:
    """Trusted local caller must authenticate owner and obtain explicit consent."""
    def __init__(self, path):
        self.path = Path(path)
        with _attachment_db(self.path) as c:
            tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
            if tables != tables_for_version(ATTACHMENT_SCHEMA_VERSION):
                raise AttachmentUnavailable("Attachments unavailable")

    @staticmethod
    def _row(c, owner, attachment_id):
        if not valid_link_id(attachment_id):
            raise ValueError("Invalid attachment ID")
        row = c.execute(f"SELECT {_COLUMNS} FROM memory_attachments WHERE profile_id=? AND id=?",
                        (owner, attachment_id)).fetchone()
        if row is None:
            raise KeyError("Attachment not found")
        return row

    def create(self, owner, item_id, filename, media_type, contents, *, confirm):
        if confirm is not True:
            raise ValueError("Explicit attachment confirmation required")
        digest = validate_payload(filename, media_type, contents)
        with _attachment_db(self.path) as c:
            c.execute("BEGIN IMMEDIATE")
            LinkStore._active_item(c, owner, item_id)
            count, size = c.execute("SELECT count(*),coalesce(sum(size),0) FROM memory_attachments WHERE profile_id=?",
                                    (owner,)).fetchone()
            if count >= MAX_OWNER_ATTACHMENTS or size + len(contents) > MAX_OWNER_BYTES:
                raise AttachmentConflict("Attachment owner limit exceeded")
            if c.execute("SELECT 1 FROM memory_attachments WHERE profile_id=? AND item_id=? AND sha256=?",
                         (owner, item_id, digest)).fetchone():
                raise AttachmentConflict("Attachment already exists; use archive or restore")
            attachment_id = str(uuid.uuid4())
            now = utc_now()
            c.execute("""INSERT INTO memory_attachments
                (id,profile_id,item_id,filename,media_type,size,sha256,contents,status,revision,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,'active',0,?,?)""",
                      (attachment_id, owner, item_id, filename, media_type, len(contents), digest, contents, now, now))
            _audit(c, owner, "attachment_create", "memory_attachment", attachment_id, {"revision": 0})
            return dict(self._row(c, owner, attachment_id))

    def set_status(self, owner, attachment_id, expected_revision, status, *, confirm):
        if confirm is not True:
            raise ValueError("Explicit attachment confirmation required")
        _check_revision(expected_revision)
        if status not in ("active", "archived"):
            raise ValueError("Invalid attachment status")
        with _attachment_db(self.path) as c:
            c.execute("BEGIN IMMEDIATE")
            row = self._row(c, owner, attachment_id)
            if row["revision"] != expected_revision or expected_revision >= MAX_REVISION or row["status"] == status:
                raise AttachmentConflict("Attachment revision or status conflict")
            if status == "active":
                LinkStore._active_item(c, owner, row["item_id"])
            c.execute("UPDATE memory_attachments SET status=?,revision=revision+1,updated_at=? WHERE profile_id=? AND id=? AND revision=?",
                      (status, utc_now(), owner, attachment_id, expected_revision))
            _audit(c, owner, "attachment_restore" if status == "active" else "attachment_archive",
                   "memory_attachment", attachment_id, {"revision": expected_revision+1})
            return dict(self._row(c, owner, attachment_id))

    def list(self, owner, item_id, status="active", offset=0, limit=MAX_LIST_LIMIT):
        _check_page(offset, limit)
        if status not in ("active", "archived"):
            raise ValueError("Invalid attachment status")
        with _attachment_db(self.path) as c:
            c.execute("BEGIN")
            LinkStore._active_item(c, owner, item_id)
            scope = " FROM memory_attachments WHERE profile_id=? AND item_id=? AND status=?"
            args = (owner, item_id, status)
            total = c.execute("SELECT count(*)"+scope, args).fetchone()[0]
            rows = c.execute(f"SELECT {_COLUMNS}"+scope+" ORDER BY updated_at DESC,id LIMIT ? OFFSET ?",
                             (*args, limit, offset)).fetchall()
            return {**FolderStore._page(total, offset, limit, [dict(r) for r in rows]),
                    "item_id": item_id, "status": status}

    def read(self, owner, attachment_id):
        """Opaque bytes only, never automatic inclusion in memory/model context."""
        from memory.attachment_schema import MAX_ATTACHMENT_BYTES
        with _attachment_db(self.path) as c:
            c.execute("BEGIN")
            row = self._row(c, owner, attachment_id)
            LinkStore._active_item(c, owner, row["item_id"])
            if row["status"] != "active":
                raise KeyError("Attachment not found")
            body = c.execute("""SELECT contents FROM memory_attachments
                WHERE profile_id=? AND id=? AND typeof(contents)='blob' AND length(contents) BETWEEN 1 AND ?
                AND length(contents)=size""", (owner, attachment_id, MAX_ATTACHMENT_BYTES)).fetchone()
            try:
                if body is None or validate_payload(row["filename"], row["media_type"], body[0]) != row["sha256"]:
                    raise ValueError("Invalid attachment digest")
            except (TypeError, ValueError):
                raise AttachmentUnavailable("Invalid attachment contents") from None
            return dict(row), body[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--staging", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = create_attachment_staging(args.source, args.staging)
    except (OSError, ValueError, sqlite3.DatabaseError) as error:
        parser.exit(1, f"Attachment staging refused: {error}\n")
    print(json.dumps({"schema_version": result["schema_version"], "row_counts": result["row_counts"]}, sort_keys=True))


if __name__ == "__main__":
    main()
