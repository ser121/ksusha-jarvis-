"""SQLite-backed foundation for K-01 Memory Engine 2.0.

This module is deliberately separate from the legacy JSON manager until the
new store and migration have been verified in production-like tests.
"""
import hashlib
from contextlib import contextmanager
import json
import os
import re
import sqlite3
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.core_budget import require_budget_separation

from memory.folder_schema import BASE_TABLES, FOLDER_TABLES, verify_folder_schema
from memory.attachment_schema import ATTACHMENT_SCHEMA_VERSION, ATTACHMENT_TABLES, verify_attachment_schema
from memory.link_schema import LINK_COMPATIBLE_VERSIONS, LINK_TABLES, FOLDER_COMPATIBLE_VERSIONS, tables_for_version, verify_link_schema

from memory.ranked_search import (
    MAX_RANKED_CANDIDATES, MAX_KEY_CHARS, MAX_TITLE_CHARS, MAX_BODY_CHARS,
    MAX_RANKED_RESPONSE_BYTES, ranked_json_bytes, query_terms, rank_candidates,
)


DEFAULT_DB_PATH = Path(__file__).with_name("memory.sqlite3")
LEGACY_JSON_PATH = Path(__file__).with_name("data.json")
PROFILE_TYPES = {"person", "shared"}
ITEM_TYPES = {
    "fact", "event", "preference", "decision",
    "task", "project", "conversation_note",
}
ITEM_STATUSES = {"active", "archived"}
SUGGESTION_STATUSES = {"pending", "approved", "rejected"}
MAX_SUGGESTION_CONTENT_BYTES = 16 * 1024
MAX_SUGGESTION_REVIEW_ROW_BYTES = 32 * 1024
MAX_SUGGESTION_REVIEW_RESPONSE_BYTES = 256 * 1024
MAX_SUGGESTION_REVIEW_LIMIT = 20
_SUGGESTION_REVIEW_TEXT_COLUMNS = (
    "id", "profile_id", "item_type", "item_key", "title", "content_json",
    "source_type", "source_ref", "status", "created_at", "decided_at", "decided_by",
    "result_memory_item_id",
)
_SUGGESTION_REVIEW_RAW_BYTES_SQL = " + ".join(
    f"length(CAST(coalesce({column}, '') AS BLOB))" for column in _SUGGESTION_REVIEW_TEXT_COLUMNS
)


MAX_CHAT_CANDIDATES = 256
MAX_CHAT_CANDIDATE_BYTES = 16 * 1024

MAX_EDIT_CONTENT_BYTES = 16 * 1024
MAX_EDIT_ROW_BYTES = 64 * 1024
MAX_EDIT_RESPONSE_BYTES = 64 * 1024
MAX_EDIT_REVISION = 2**53 - 1  # Exact integer for browser clients.
_EDIT_TEXT_COLUMNS = (
    "id", "profile_id", "item_type", "item_key", "title", "content_json",
    "source_type", "source_ref", "status", "created_at", "updated_at",
    "valid_until", "metadata_json",
)
_EDIT_RAW_BYTES_SQL = " + ".join(
    f"length(CAST(coalesce({column}, '') AS BLOB))" for column in _EDIT_TEXT_COLUMNS
)

# Bounded public-to-owner preview, not the full editable record.
MEMORY_PAGE_FOLDERS = {
    "all": tuple(sorted(ITEM_TYPES)),
    "people": ("fact",), "projects": ("project",), "tasks": ("task",),
    "ideas": ("decision",), "knowledge": ("preference",),
    "notes": ("conversation_note", "event"),
}
MAX_MEMORY_PAGE_LIMIT = 20
MAX_MEMORY_PAGE_OFFSET = 100_000
MAX_MEMORY_PAGE_BYTES = 96 * 1024
_PAGE_TITLE_CHARS = 160
_PAGE_KEY_CHARS = 80
_PAGE_CONTENT_CHARS = 320
_PAGE_VALIDITY_CHARS = 64


class MemoryEditConflict(ValueError):
    """The owner must obtain a fresh, complete editable record."""


def strict_json_loads(raw: str | bytes):
    """Reject duplicate keys and non-finite numbers instead of silently losing data."""
    def object_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    def reject_constant(_):
        raise ValueError("Non-finite JSON value")

    value = json.loads(raw, object_pairs_hook=object_pairs, parse_constant=reject_constant)
    # Also rejects overflowed float exponents and unpaired Unicode surrogates.
    ranked_json_bytes(value)
    return value


def validate_edit_fields(title: str, content_json: str) -> None:
    if type(title) is not str or not title.strip() or len(title) > 500:
        raise ValueError("Invalid memory edit fields")
    if type(content_json) is not str:
        raise ValueError("Invalid memory edit fields")
    try:
        title.encode("utf-8")
        if len(content_json.encode("utf-8")) > MAX_EDIT_CONTENT_BYTES:
            raise ValueError("Memory edit content too large")
        strict_json_loads(content_json)
    except (ValueError, TypeError, RecursionError):
        raise ValueError("Invalid memory edit fields") from None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _connect(db_path: Path | str) -> sqlite3.Connection:
    require_budget_separation(db_path)
    connection = sqlite3.connect(str(db_path), timeout=5)
    connection.row_factory = sqlite3.Row
    # SQLite's built-in lower() is ASCII-only. Register Unicode-aware casefold
    # so Russian and other non-ASCII memory can be searched case-insensitively.
    connection.create_function(
        "k01_casefold",
        1,
        lambda value: value.casefold() if isinstance(value, str) else "",
        deterministic=True,
    )
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


@contextmanager
def _database(db_path: Path | str):
    connection = _connect(db_path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database(db_path: Path | str = DEFAULT_DB_PATH) -> None:
    """Create the schema and default profile without modifying legacy JSON."""
    path = Path(db_path)
    require_budget_separation(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _database(path) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1, *FOLDER_COMPATIBLE_VERSIONS):
            raise ValueError("Unsupported Memory Engine schema version")
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        if version in FOLDER_COMPATIBLE_VERSIONS and tables != tables_for_version(version):
            raise ValueError("Incomplete or mismatched staged memory schema")
        if version not in FOLDER_COMPATIBLE_VERSIONS and tables & (FOLDER_TABLES | LINK_TABLES | ATTACHMENT_TABLES):
            raise ValueError("Staged memory schema version mismatch")
        if version in LINK_COMPATIBLE_VERSIONS:
            verify_link_schema(connection)
        if version == ATTACHMENT_SCHEMA_VERSION:
            verify_attachment_schema(connection)
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS profiles (
                id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                profile_type TEXT NOT NULL CHECK(profile_type IN ('person', 'shared')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS memory_items (
                id TEXT PRIMARY KEY,
                profile_id TEXT NOT NULL REFERENCES profiles(id),
                item_type TEXT NOT NULL CHECK(item_type IN (
                    'fact','event','preference','decision','task','project','conversation_note'
                )),
                item_key TEXT,
                title TEXT NOT NULL,
                content_json TEXT NOT NULL,
                source_type TEXT NOT NULL,
                source_ref TEXT,
                confidence REAL CHECK(confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
                importance REAL CHECK(importance IS NULL OR (importance >= 0 AND importance <= 1)),
                status TEXT NOT NULL CHECK(status IN ('active','archived')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                valid_until TEXT,
                metadata_json TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_memory_profile_status
                ON memory_items(profile_id, status, updated_at);
            CREATE INDEX IF NOT EXISTS idx_memory_type
                ON memory_items(item_type);
            CREATE INDEX IF NOT EXISTS idx_memory_key
                ON memory_items(profile_id, item_key);

            CREATE TABLE IF NOT EXISTS memory_suggestions (
                id TEXT PRIMARY KEY,
                profile_id TEXT NOT NULL REFERENCES profiles(id),
                item_type TEXT NOT NULL CHECK(item_type IN (
                    'fact','event','preference','decision','task','project','conversation_note'
                )),
                item_key TEXT,
                title TEXT NOT NULL,
                content_json TEXT NOT NULL,
                source_type TEXT NOT NULL,
                source_ref TEXT,
                confidence REAL CHECK(confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
                status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected')),
                created_at TEXT NOT NULL,
                decided_at TEXT,
                decided_by TEXT,
                result_memory_item_id TEXT REFERENCES memory_items(id)
            );

            CREATE INDEX IF NOT EXISTS idx_suggestions_profile_status
                ON memory_suggestions(profile_id, status, created_at);

            CREATE TABLE IF NOT EXISTS memory_item_versions (
                id TEXT PRIMARY KEY,
                memory_item_id TEXT NOT NULL REFERENCES memory_items(id),
                version_number INTEGER NOT NULL,
                snapshot_json TEXT NOT NULL,
                changed_at TEXT NOT NULL,
                changed_by TEXT,
                change_reason TEXT,
                UNIQUE(memory_item_id, version_number)
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                id TEXT PRIMARY KEY,
                actor_profile_id TEXT,
                action TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                entity_id TEXT,
                details_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS migration_runs (
                id TEXT PRIMARY KEY,
                source_name TEXT NOT NULL,
                source_checksum TEXT NOT NULL,
                status TEXT NOT NULL,
                started_at TEXT NOT NULL,
                completed_at TEXT,
                details_json TEXT NOT NULL,
                UNIQUE(source_name, source_checksum)
            );
            """
        )
        now = utc_now()
        connection.execute(
            """
            INSERT OR IGNORE INTO profiles
                (id, display_name, profile_type, created_at, updated_at)
            VALUES ('sergio', 'Серджо', 'person', ?, ?)
            """,
            (now, now),
        )
        # A v2/v3 staging copy must never be downgraded by ordinary startup.
        if version not in FOLDER_COMPATIBLE_VERSIONS:
            connection.execute("PRAGMA user_version = 1")


class MemoryStore:
    """Small repository layer. Callers must supply the authorized profile ID."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH):
        self.db_path = Path(db_path)
        initialize_database(self.db_path)

    def add_item(
        self,
        profile_id: str,
        item_type: str,
        title: str,
        content: Any,
        *,
        key: str | None = None,
        source_type: str = "user_confirmed",
        source_ref: str | None = None,
        confidence: float | None = None,
        importance: float | None = None,
        valid_until: str | None = None,
        metadata: dict | None = None,
    ) -> str:
        if item_type not in ITEM_TYPES:
            raise ValueError("Unsupported memory item type")
        if not title.strip():
            raise ValueError("Memory title must not be empty")
        if confidence is not None and not 0 <= confidence <= 1:
            raise ValueError("Confidence must be between 0 and 1")
        if importance is not None and not 0 <= importance <= 1:
            raise ValueError("Importance must be between 0 and 1")
        item_id = str(uuid.uuid4())
        now = utc_now()
        with _database(self.db_path) as connection:
            if not connection.execute(
                "SELECT 1 FROM profiles WHERE id = ?", (profile_id,)
            ).fetchone():
                raise ValueError("Unknown memory profile")
            connection.execute(
                """
                INSERT INTO memory_items (
                    id, profile_id, item_type, item_key, title, content_json,
                    source_type, source_ref, confidence, importance, status,
                    created_at, updated_at, valid_until, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)
                """,
                (
                    item_id, profile_id, item_type, key, title.strip(),
                    _json_dump(content), source_type, source_ref, confidence,
                    importance, now, now, valid_until, _json_dump(metadata or {}),
                ),
            )
            connection.execute(
                """
                INSERT INTO audit_log
                    (id, actor_profile_id, action, entity_type, entity_id, details_json, created_at)
                VALUES (?, ?, 'create', 'memory_item', ?, '{}', ?)
                """,
                (str(uuid.uuid4()), profile_id, item_id, now),
            )
        return item_id

    def get_active_item_by_key(self, profile_id: str, key: str) -> dict | None:
        """Return the most recently updated active item for a legacy API key."""
        with _database(self.db_path) as connection:
            row = connection.execute(
                """
                SELECT * FROM memory_items
                WHERE profile_id = ? AND item_key = ? AND status = 'active'
                ORDER BY updated_at DESC, created_at DESC
                LIMIT 1
                """,
                (profile_id, key),
            ).fetchone()
        return self._item_from_row(row) if row is not None else None

    def upsert_legacy_item(self, profile_id: str, key: str, value: Any) -> str:
        """Create or update a legacy key/value item while preserving update history."""
        if not key.strip():
            raise ValueError("Memory key must not be empty")
        with _database(self.db_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            now = utc_now()
            row = connection.execute(
                """
                SELECT * FROM memory_items
                WHERE profile_id = ? AND item_key = ? AND status = 'active'
                ORDER BY updated_at DESC, created_at DESC
                LIMIT 1
                """,
                (profile_id, key),
            ).fetchone()
            if row is None:
                if not connection.execute(
                    "SELECT 1 FROM profiles WHERE id = ?", (profile_id,)
                ).fetchone():
                    raise ValueError("Unknown memory profile")
                item_id = str(uuid.uuid4())
                connection.execute(
                    """
                    INSERT INTO memory_items (
                        id, profile_id, item_type, item_key, title, content_json,
                        source_type, source_ref, confidence, importance, status,
                        created_at, updated_at, valid_until, metadata_json
                    ) VALUES (?, ?, 'fact', ?, ?, ?, 'legacy_api', NULL, NULL, NULL,
                              'active', ?, ?, NULL, '{}')
                    """,
                    (item_id, profile_id, key, key, _json_dump(value), now, now),
                )
                action = "create"
            else:
                item_id = row["id"]
                snapshot = self._item_from_row(row)
                version = connection.execute(
                    """
                    SELECT COALESCE(MAX(version_number), 0) + 1
                    FROM memory_item_versions WHERE memory_item_id = ?
                    """,
                    (item_id,),
                ).fetchone()[0]
                connection.execute(
                    """
                    INSERT INTO memory_item_versions
                        (id, memory_item_id, version_number, snapshot_json,
                         changed_at, changed_by, change_reason)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()), item_id, version, _json_dump(snapshot),
                        now, profile_id, "legacy /memory API update",
                    ),
                )
                connection.execute(
                    """
                    UPDATE memory_items
                    SET title = ?, content_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (key, _json_dump(value), now, item_id),
                )
                action = "update"
            connection.execute(
                """
                INSERT INTO audit_log
                    (id, actor_profile_id, action, entity_type, entity_id,
                     details_json, created_at)
                VALUES (?, ?, ?, 'memory_item', ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()), profile_id, action, item_id,
                    _json_dump({"key": key}), now,
                ),
            )
        return item_id

    def archive_active_item_by_key(
        self, profile_id: str, key: str, *, changed_by: str
    ) -> bool:
        """Archive the active legacy key without physically deleting its history."""
        if changed_by != profile_id:
            raise KeyError("Active memory item not found")
        item = self.get_active_item_by_key(profile_id, key)
        if item is None:
            return False
        self.archive_item(
            item["id"], changed_by=changed_by, reason="legacy /memory API delete"
        )
        return True

    def list_items(
        self,
        profile_id: str,
        *,
        include_shared: bool = False,
        item_type: str | None = None,
        status: str = "active",
    ) -> list[dict]:
        if status not in ITEM_STATUSES:
            raise ValueError("Unsupported memory status")
        profiles = [profile_id]
        if include_shared and profile_id != "shared":
            profiles.append("shared")
        placeholders = ",".join("?" for _ in profiles)
        sql = (
            "SELECT * FROM memory_items WHERE profile_id IN ("
            + placeholders + ") AND status = ?"
        )
        params: list[Any] = [*profiles, status]
        if item_type is not None:
            if item_type not in ITEM_TYPES:
                raise ValueError("Unsupported memory item type")
            sql += " AND item_type = ?"
            params.append(item_type)
        sql += " ORDER BY importance DESC, updated_at DESC"
        with _database(self.db_path) as connection:
            rows = connection.execute(sql, params).fetchall()
        return [self._item_from_row(row) for row in rows]

    def list_chat_candidates(self, profile_id: str) -> list[dict]:
        """Bounded, owner-only CORE sample. Omit oversized/corrupt rows, not partial JSON."""
        columns = ("id","item_key","item_type","title","content_json","updated_at","valid_until","status")
        raw_bytes = " + ".join(f"length(CAST(coalesce({column}, '') AS BLOB))" for column in columns)
        with _database(self.db_path) as connection:
            rows = connection.execute(
                "SELECT " + ",".join(columns) + ", importance FROM memory_items "
                "WHERE profile_id=? AND status='active' AND (" + raw_bytes + ")<=? "
                "ORDER BY importance DESC, updated_at DESC,id LIMIT ?",
                (profile_id,MAX_CHAT_CANDIDATE_BYTES,MAX_CHAT_CANDIDATES),
            ).fetchall()
        candidates=[]
        for row in rows:
            item=dict(row)
            try:
                item["content"]=strict_json_loads(item.pop("content_json"))
                ranked_json_bytes(item)
            except (TypeError,ValueError,RecursionError):
                continue
            candidates.append(item)
        return candidates


    def list_preview_page(
        self, profile_id: str, *, folder: str = "all", offset: int = 0,
        limit: int = MAX_MEMORY_PAGE_LIMIT,
    ) -> dict:
        """One owner-only bounded page and counts from the same SQLite snapshot.

        No full content_json/metadata/source payload crosses into Python for
        this route. Offset pages are deterministic for an unchanged DB, not
        an immutable snapshot across requests.
        """
        if (type(folder) is not str or folder not in MEMORY_PAGE_FOLDERS
                or type(offset) is not int or not 0 <= offset <= MAX_MEMORY_PAGE_OFFSET
                or type(limit) is not int or not 1 <= limit <= MAX_MEMORY_PAGE_LIMIT):
            raise ValueError("Invalid memory page")
        scope = MEMORY_PAGE_FOLDERS[folder]
        counts = {kind: 0 for kind in sorted(ITEM_TYPES)}
        placeholders = ",".join("?" for _ in scope)
        with _database(self.db_path) as connection:
            connection.execute("BEGIN")
            for row in connection.execute(
                "SELECT item_type, count(*) AS n FROM memory_items "
                "WHERE profile_id=? AND status='active' GROUP BY item_type",
                (profile_id,),
            ):
                if row["item_type"] in counts:
                    counts[row["item_type"]] = row["n"]
            total = sum(counts.values())
            page_total = sum(counts[kind] for kind in scope)
            # SQLite projects short text before fetching it; bounded ID must be
            # safe to use in the existing exact owner-edit route. Long/invalid
            # historical IDs are omitted explicitly, but still counted.
            rows = connection.execute(
                f"""SELECT CASE WHEN length(CAST(id AS BLOB))<=128 THEN id END AS id,
                    item_type, status,
                    substr(title,1,{_PAGE_TITLE_CHARS}) AS title,
                    substr(item_key,1,{_PAGE_KEY_CHARS}) AS item_key,
                    substr(content_json,1,{_PAGE_CONTENT_CHARS}) AS preview,
                    CASE WHEN valid_until IS NULL THEN NULL
                         WHEN length(CAST(valid_until AS BLOB))<={_PAGE_VALIDITY_CHARS}
                         THEN valid_until ELSE 'invalid' END AS valid_until,
                    (length(CAST(title AS BLOB))>length(CAST(substr(title,1,{_PAGE_TITLE_CHARS}) AS BLOB))
                     OR coalesce(length(CAST(item_key AS BLOB)),0)>coalesce(length(CAST(substr(item_key,1,{_PAGE_KEY_CHARS}) AS BLOB)),0)
                     OR length(CAST(content_json AS BLOB))>length(CAST(substr(content_json,1,{_PAGE_CONTENT_CHARS}) AS BLOB))) AS cut,
                    (length(CAST(content_json AS BLOB))>length(CAST(substr(content_json,1,{_PAGE_CONTENT_CHARS}) AS BLOB))) AS content_cut
                    FROM memory_items WHERE profile_id=? AND status='active'
                    AND item_type IN ({placeholders})
                    ORDER BY importance DESC, updated_at DESC, id LIMIT ? OFFSET ?""",
                (profile_id, *scope, limit, offset),
            ).fetchall()
        consumed = len(rows)
        next_offset = offset + consumed if consumed and offset + consumed < page_total else None
        capped = next_offset is not None and next_offset > MAX_MEMORY_PAGE_OFFSET
        result = {
            "folder": folder, "offset": offset, "limit": limit,
            "total_active": total, "counts": counts, "page_total": page_total,
            "scanned": consumed, "omitted": 0, "next_offset": None if capped else next_offset,
            "pagination_limited": capped, "items": [],
        }
        for row in rows:
            item_id = row["id"]
            if (not isinstance(item_id, str) or not item_id or item_id in (".", "..")
                    or re.fullmatch(r"[-!#$&'()*+,.:;=@_~a-zA-Z0-9]+",item_id) is None):
                result["omitted"] += 1
                continue
            preview = row["preview"]
            if not row["content_cut"]:
                try:
                    parsed = strict_json_loads(preview)
                    if isinstance(parsed, str):
                        preview = parsed
                except (ValueError, TypeError, RecursionError):
                    # Historical invalid JSON stays plain preview rather than
                    # being treated as an editable object.
                    pass
            item = {
                "id": item_id, "item_type": row["item_type"], "status": row["status"],
                "title": row["title"], "item_key": row["item_key"],
                "content": preview, "valid_until": row["valid_until"],
                "preview_truncated": bool(row["cut"]),
            }
            result["items"].append(item)
            # Do not silently drop valid data: omission count and paging are
            # explicit. Independent wire check remains even if sizing changes.
            try:
                if len(ranked_json_bytes(result)) > MAX_MEMORY_PAGE_BYTES - 64:
                    raise ValueError("Preview response budget")
            except (ValueError, TypeError, RecursionError):
                result["items"].pop()
                result["omitted"] += 1
        if len(ranked_json_bytes(result)) > MAX_MEMORY_PAGE_BYTES:
            raise ValueError("Preview response budget")
        return result

    def search_items(
        self,
        profile_id: str,
        query: str,
        *,
        include_shared: bool = False,
        limit: int = 20,
    ) -> list[dict]:
        """Search active memory by all query terms across key, title and JSON content."""
        if limit < 1 or limit > 100:
            raise ValueError("Search limit must be between 1 and 100")
        if len(query) > 512:
            raise ValueError("Literal query must be at most 512 characters")
        terms = list(dict.fromkeys(term.casefold() for term in query.split() if term.strip()))
        if len(terms) > 24:
            raise ValueError("Literal query must contain at most 24 terms")
        if not terms:
            return []
        profiles = [profile_id]
        if include_shared and profile_id != "shared":
            profiles.append("shared")
        placeholders = ",".join("?" for _ in profiles)
        conditions = []
        params: list[Any] = [*profiles]
        for term in terms:
            conditions.append(
                "(k01_casefold(coalesce(item_key, '')) LIKE ? ESCAPE '!' OR "
                "k01_casefold(title) LIKE ? ESCAPE '!' OR k01_casefold(content_json) LIKE ? ESCAPE '!')"
            )
            escaped = term.replace("!", "!!").replace("%", "!%").replace("_", "!_")
            pattern = f"%{escaped}%"
            params.extend([pattern, pattern, pattern])
        params.append(limit)
        sql = (
            "SELECT * FROM memory_items WHERE profile_id IN ("
            + placeholders + ") AND status = 'active' AND "
            + " AND ".join(conditions)
            + " ORDER BY importance DESC, updated_at DESC LIMIT ?"
        )
        with _database(self.db_path) as connection:
            rows = connection.execute(sql, params).fetchall()
        return [self._item_from_row(row) for row in rows]

    def ranked_search_items(
        self, profile_id: str, query: str, *, include_shared: bool = False, limit: int = 20
    ) -> dict:
        """Local lexical ranking, scoped before indexing; no schema mutation."""
        if limit < 1 or limit > 100:
            raise ValueError("Search limit must be between 1 and 100")
        terms = query_terms(query)
        if not terms:
            return {"items": [], "engine": "none", "indexed_count": 0, "active_total": None,
                    "truncated": False, "corpus_truncated": False, "response_truncated": False}
        profiles = [profile_id]
        if include_shared and profile_id != "shared":
            profiles.append("shared")
        placeholders = ",".join("?" for _ in profiles)
        scope = "profile_id IN (" + placeholders + ") AND status='active'"

        with _database(self.db_path) as connection:
            # Consistent read snapshot: no writes or durable full-text tables.
            connection.execute("BEGIN")
            active_total = connection.execute(
                "SELECT COUNT(*) FROM memory_items WHERE " + scope, profiles
            ).fetchone()[0]
            rows = connection.execute(
                f"""SELECT id, substr(item_key,1,{MAX_KEY_CHARS}) AS item_key,
                    substr(title,1,{MAX_TITLE_CHARS}) AS title,
                    substr(content_json,1,{MAX_BODY_CHARS}) AS body, status, valid_until,
                    (length(coalesce(item_key,''))>{MAX_KEY_CHARS}
                     OR length(title)>{MAX_TITLE_CHARS}
                     OR length(content_json)>{MAX_BODY_CHARS}) AS field_truncated
                    FROM memory_items WHERE """ + scope
                + " ORDER BY updated_at DESC, importance DESC, id LIMIT ?",
                (*profiles, MAX_RANKED_CANDIDATES),
            ).fetchall()
            ranked = rank_candidates([dict(row) for row in rows], terms, limit)
            ids = ranked.pop("ids")
            corpus_truncated = ranked["truncated"] or active_total > len(rows)
            result = {
                "items": [],
                "engine": ranked["engine"],
                "indexed_count": ranked["indexed_count"],
                "active_total": active_total,
                # Keep the older aggregate indicator conservative, while
                # newer clients can distinguish an incomplete corpus/response.
                "truncated": corpus_truncated,
                "corpus_truncated": corpus_truncated,
                "response_truncated": False,
            }
            used = len(ranked_json_bytes(result))
            # SQL guards the full-row fetch before large stored JSON/text can
            # cross into Python. BLOB length counts bytes, including NUL.
            text_columns = (
                "id", "profile_id", "item_type", "item_key", "title", "content_json",
                "source_type", "source_ref", "status", "created_at", "updated_at",
                "valid_until", "metadata_json",
            )
            raw_bytes = " + ".join(f"length(CAST(coalesce({column}, '') AS BLOB))"
                                   for column in text_columns)
            for item_id in ids:
                # The read snapshot and owner scope are unchanged. Fetch one
                # complete row at a time; large entries are omitted, not cut.
                row = connection.execute(
                    "SELECT * FROM memory_items WHERE " + scope + " AND id=? AND (" +
                    raw_bytes + ")<=?",
                    (*profiles, item_id, MAX_RANKED_RESPONSE_BYTES),
                ).fetchone()
                if row is not None:
                    try:
                        item = self._item_from_row(row)
                        wire_size = len(ranked_json_bytes(item)) + bool(result["items"])
                    except (ValueError, TypeError, RecursionError):
                        # Malformed/non-JSON historical data is not surfaced as
                        # a partial or broken object, and its omission is explicit.
                        pass
                    else:
                        if used + wire_size <= MAX_RANKED_RESPONSE_BYTES:
                            result["items"].append(item)
                            used += wire_size
                            continue
                result["response_truncated"] = True
                result["truncated"] = True
            return result

    @staticmethod
    def _item_from_row(row: sqlite3.Row) -> dict:
        item = dict(row)
        item["content"] = json.loads(item.pop("content_json"))
        item["metadata"] = json.loads(item.pop("metadata_json"))
        return item

    def create_profile(self, profile_id: str, display_name: str, profile_type: str = "person") -> None:
        """Create a profile; IDs are assigned by trusted application code."""
        if not profile_id.strip() or not display_name.strip():
            raise ValueError("Profile ID and display name must not be empty")
        if profile_type not in PROFILE_TYPES:
            raise ValueError("Unsupported profile type")
        now = utc_now()
        with _database(self.db_path) as connection:
            connection.execute(
                """
                INSERT INTO profiles (id, display_name, profile_type, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (profile_id.strip(), display_name.strip(), profile_type, now, now),
            )


    @staticmethod
    def _editable_row(connection, item_id: str, profile_id: str):
        """Only complete active owner records; fail closed for unsafe legacy rows."""
        row = connection.execute(
            "SELECT status, (" + _EDIT_RAW_BYTES_SQL + ") AS raw_bytes FROM memory_items "
            "WHERE id=? AND profile_id=?", (item_id, profile_id),
        ).fetchone()
        if row is None:
            raise KeyError("Memory item not found")
        if row["status"] != "active":
            raise MemoryEditConflict("Memory item is archived")
        if row["raw_bytes"] > MAX_EDIT_ROW_BYTES:
            raise MemoryEditConflict("Memory item cannot be safely edited")
        full = connection.execute(
            "SELECT * FROM memory_items WHERE id=? AND profile_id=? AND status='active'",
            (item_id, profile_id),
        ).fetchone()
        revision = connection.execute(
            "SELECT COALESCE(MAX(version_number),0) FROM memory_item_versions WHERE memory_item_id=?",
            (item_id,),
        ).fetchone()[0]
        try:
            validate_edit_fields(full["title"], full["content_json"])
            strict_json_loads(full["metadata_json"])
            snapshot = MemoryStore._item_from_row(full)
            # Retain exact JSON text, including numeric spelling/whitespace.
            snapshot["content_json"] = full["content_json"]
            if len(ranked_json_bytes(snapshot)) > 2 * MAX_EDIT_ROW_BYTES:
                raise ValueError("Snapshot too large")
            if type(revision) is not int or not 0 <= revision <= MAX_EDIT_REVISION:
                raise ValueError("Revision out of range")
        except (ValueError, TypeError, RecursionError):
            raise MemoryEditConflict("Memory item cannot be safely edited") from None
        return full, revision, snapshot, row["raw_bytes"]

    @staticmethod
    def _edit_view(row, revision: int) -> dict:
        view = {"id": row["id"], "title": row["title"], "content_json": row["content_json"],
                "revision": revision, "updated_at": row["updated_at"]}
        if len(ranked_json_bytes(view)) > MAX_EDIT_RESPONSE_BYTES - 32:
            raise MemoryEditConflict("Memory item cannot be safely edited")
        return view

    def get_editable_item(self, item_id: str, profile_id: str) -> dict:
        """Return full editable fields and a revision from one read snapshot."""
        with _database(self.db_path) as connection:
            connection.execute("BEGIN")
            row, revision, _, _ = self._editable_row(connection, item_id, profile_id)
            return self._edit_view(row, revision)

    def edit_owned_item(self, item_id: str, profile_id: str, *, expected_revision: int,
                        title: str, content_json: str) -> dict:
        """Compare-and-set: current owner, active status, exact revision, one transaction."""
        if type(expected_revision) is not int or not 0 <= expected_revision <= MAX_EDIT_REVISION:
            raise ValueError("Invalid memory edit revision")
        validate_edit_fields(title, content_json)
        with _database(self.db_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            row, revision, snapshot, raw_bytes = self._editable_row(connection, item_id, profile_id)
            before = self._edit_view(row, revision)
            if revision != expected_revision:
                raise MemoryEditConflict("Memory item changed; reload before editing")
            # Preserve exact raw text; unchanged fields do not create a version.
            if title == row["title"] and content_json == row["content_json"]:
                return {**before, "changed": False}
            if revision >= MAX_EDIT_REVISION:
                raise MemoryEditConflict("Memory item cannot be safely edited")
            now = utc_now()
            projected = dict(row)
            projected.update(title=title, content_json=content_json, updated_at=now)
            projected_bytes = raw_bytes + sum(
                len(projected[key].encode("utf-8")) - len(row[key].encode("utf-8"))
                for key in ("title", "content_json", "updated_at")
            )
            if projected_bytes > MAX_EDIT_ROW_BYTES:
                raise MemoryEditConflict("Memory item cannot be safely edited")
            result = self._edit_view(projected, revision + 1)
            cursor = connection.execute(
                """UPDATE memory_items SET title=?, content_json=?, updated_at=?
                    WHERE id=? AND profile_id=? AND status='active'
                    AND (SELECT COALESCE(MAX(version_number),0) FROM memory_item_versions
                         WHERE memory_item_id=?)=?""",
                (title, content_json, now, item_id, profile_id, item_id, revision),
            )
            if cursor.rowcount != 1:
                raise MemoryEditConflict("Memory item changed; reload before editing")
            connection.execute(
                """INSERT INTO memory_item_versions
                    (id,memory_item_id,version_number,snapshot_json,changed_at,changed_by,change_reason)
                    VALUES (?,?,?,?,?,?,?)""",
                (str(uuid.uuid4()), item_id, revision+1, _json_dump(snapshot), now,
                 profile_id, "owner edit"),
            )
            connection.execute(
                """INSERT INTO audit_log
                    (id,actor_profile_id,action,entity_type,entity_id,details_json,created_at)
                    VALUES (?,?,'update','memory_item',?,?,?)""",
                (str(uuid.uuid4()), profile_id, item_id,
                 _json_dump({"version": revision+1, "reason": "owner edit"}), now),
            )
            # Ensure the newly stored record remains fully editable; failure
            # rolls back the item, version and audit together.
            self._editable_row(connection, item_id, profile_id)
            return {**result, "changed": True}

    def update_item(
        self, item_id: str, *, changed_by: str, title: str | None = None,
        content: Any = None, change_reason: str | None = None,
        importance: float | None = None,
    ) -> int:
        """Update an active item, preserving its previous state as a version."""
        with _database(self.db_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            now = utc_now()
            row = connection.execute(
                "SELECT * FROM memory_items WHERE id = ? AND profile_id = ? AND status = 'active'",
                (item_id, changed_by),
            ).fetchone()
            if row is None:
                raise KeyError("Active memory item not found")
            snapshot = self._item_from_row(row)
            version = connection.execute(
                "SELECT COALESCE(MAX(version_number), 0) + 1 FROM memory_item_versions WHERE memory_item_id = ?",
                (item_id,),
            ).fetchone()[0]
            connection.execute(
                """
                INSERT INTO memory_item_versions
                    (id, memory_item_id, version_number, snapshot_json, changed_at, changed_by, change_reason)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), item_id, version, _json_dump(snapshot), now, changed_by, change_reason),
            )
            new_title = title.strip() if title is not None else row["title"]
            if not new_title:
                raise ValueError("Memory title must not be empty")
            new_content = _json_dump(content) if content is not None else row["content_json"]
            if importance is not None and not 0 <= importance <= 1:
                raise ValueError("Importance must be between 0 and 1")
            new_importance = importance if importance is not None else row["importance"]
            connection.execute(
                """
                UPDATE memory_items SET title = ?, content_json = ?, importance = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_title, new_content, new_importance, now, item_id),
            )
            connection.execute(
                """
                INSERT INTO audit_log
                    (id, actor_profile_id, action, entity_type, entity_id, details_json, created_at)
                VALUES (?, ?, 'update', 'memory_item', ?, ?, ?)
                """,
                (str(uuid.uuid4()), changed_by, item_id, _json_dump({"version": version, "reason": change_reason}), now),
            )
            return version

    def archive_item(self, item_id: str, *, changed_by: str, reason: str | None = None) -> None:
        """Archive an active item without deleting its history."""
        now = utc_now()
        with _database(self.db_path) as connection:
            cursor = connection.execute(
                "UPDATE memory_items SET status = 'archived', updated_at = ? WHERE id = ? AND profile_id = ? AND status = 'active'",
                (now, item_id, changed_by),
            )
            if cursor.rowcount == 0:
                raise KeyError("Active memory item not found")
            connection.execute(
                """
                INSERT INTO audit_log
                    (id, actor_profile_id, action, entity_type, entity_id, details_json, created_at)
                VALUES (?, ?, 'archive', 'memory_item', ?, ?, ?)
                """,
                (str(uuid.uuid4()), changed_by, item_id, _json_dump({"reason": reason}), now),
            )

    def create_suggestion(
        self,
        profile_id: str,
        item_type: str,
        title: str,
        content: Any,
        *,
        key: str | None = None,
        source_type: str = "conversation",
        source_ref: str | None = None,
        confidence: float | None = None,
    ) -> str:
        if item_type not in ITEM_TYPES:
            raise ValueError("Unsupported memory item type")
        if not title.strip():
            raise ValueError("Suggestion title must not be empty")
        try:
            content_bytes = ranked_json_bytes(content)
        except (ValueError, TypeError, RecursionError):
            raise ValueError("Suggestion content must be valid JSON") from None
        if len(content_bytes) > MAX_SUGGESTION_CONTENT_BYTES:
            raise ValueError("Suggestion content exceeds 16 KiB")
        if confidence is not None and not 0 <= confidence <= 1:
            raise ValueError("Confidence must be between 0 and 1")
        suggestion_id = str(uuid.uuid4())
        now = utc_now()
        with _database(self.db_path) as connection:
            if not connection.execute(
                "SELECT 1 FROM profiles WHERE id = ?", (profile_id,)
            ).fetchone():
                raise ValueError("Unknown memory profile")
            connection.execute(
                """
                INSERT INTO memory_suggestions (
                    id, profile_id, item_type, item_key, title, content_json,
                    source_type, source_ref, confidence, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (
                    suggestion_id, profile_id, item_type, key, title.strip(),
                    content_bytes.decode("utf-8"), source_type, source_ref, confidence, now,
                ),
            )
        return suggestion_id

    def list_suggestions(self, profile_id: str, status: str = "pending") -> list[dict]:
        if status not in SUGGESTION_STATUSES:
            raise ValueError("Unsupported suggestion status")
        with _database(self.db_path) as connection:
            rows = connection.execute(
                """
                SELECT * FROM memory_suggestions
                WHERE profile_id = ? AND status = ?
                ORDER BY created_at
                """,
                (profile_id, status),
            ).fetchall()
        results = []
        for row in rows:
            item = dict(row)
            item["content"] = json.loads(item.pop("content_json"))
            results.append(item)
        return results

    def review_suggestions(self, profile_id: str, limit: int = MAX_SUGGESTION_REVIEW_LIMIT) -> dict:
        """Bounded, pending-only owner review; never offer partial records."""
        if not 1 <= limit <= MAX_SUGGESTION_REVIEW_LIMIT:
            raise ValueError("Suggestion review limit must be 1–20")
        scope = "profile_id=? AND status='pending'"
        eligible = scope + " AND (" + _SUGGESTION_REVIEW_RAW_BYTES_SQL + ")<=?"
        args = (profile_id, MAX_SUGGESTION_REVIEW_ROW_BYTES)
        with _database(self.db_path) as connection:
            connection.execute("BEGIN")
            total = connection.execute("SELECT COUNT(*) FROM memory_suggestions WHERE "+scope, (profile_id,)).fetchone()[0]
            count = connection.execute("SELECT COUNT(*) FROM memory_suggestions WHERE "+eligible, args).fetchone()[0]
            rows = connection.execute("SELECT * FROM memory_suggestions WHERE "+eligible+
                                      " ORDER BY created_at,id LIMIT ?", (*args, limit)).fetchall()
            result = {"items": [], "total_pending": total, "omitted_oversized": total-count,
                      "omitted_invalid": 0, "truncated": total>len(rows)}
            # Reserve metadata bytes for the final omitted count/flags.
            budget = MAX_SUGGESTION_REVIEW_RESPONSE_BYTES-64
            used = len(ranked_json_bytes(result))
            for row in rows:
                try:
                    item = dict(row)
                    item["content"] = json.loads(item.pop("content_json"))
                    size = len(ranked_json_bytes(item)) + bool(result["items"])
                except (ValueError, TypeError, RecursionError):
                    result["omitted_invalid"] += 1
                    continue
                if used + size <= budget:
                    result["items"].append(item)
                    used += size
            result["truncated"] = len(result["items"]) < total
            return result

    def decide_suggestion(
        self, suggestion_id: str, *, approve: bool, decided_by: str
    ) -> str | None:
        if type(approve) is not bool:
            raise ValueError("Decision must be an explicit boolean")
        now = utc_now()
        with _database(self.db_path) as connection:
            # Lock before reading, so two requests cannot decide the same
            # pending suggestion. The authenticated actor must own it.
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT id, status FROM memory_suggestions WHERE id = ? AND profile_id = ?",
                (suggestion_id, decided_by),
            ).fetchone()
            if row is None:
                raise KeyError("Memory suggestion not found")
            if row["status"] != "pending":
                raise ValueError("Memory suggestion has already been decided")
            if not approve:
                updated = connection.execute(
                    """
                    UPDATE memory_suggestions
                    SET status = 'rejected', decided_at = ?, decided_by = ?
                    WHERE id = ? AND profile_id = ? AND status = 'pending'
                    """,
                    (now, decided_by, suggestion_id, decided_by),
                )
                if updated.rowcount != 1:
                    raise ValueError("Memory suggestion has already been decided")
                connection.execute(
                    """
                    INSERT INTO audit_log
                        (id, actor_profile_id, action, entity_type, entity_id, details_json, created_at)
                    VALUES (?, ?, 'reject', 'memory_suggestion', ?, '{}', ?)
                    """,
                    (str(uuid.uuid4()), decided_by, suggestion_id, now),
                )
                return None

            # Approval must never promote a legacy record that cannot be
            # completely reviewed. Rejection needs only ID/status, not content.
            row = connection.execute(
                "SELECT * FROM memory_suggestions WHERE id=? AND profile_id=? AND (" +
                _SUGGESTION_REVIEW_RAW_BYTES_SQL + ")<=?",
                (suggestion_id, decided_by, MAX_SUGGESTION_REVIEW_ROW_BYTES),
            ).fetchone()
            if row is None:
                raise ValueError("Suggestion is too large for safe approval")
            try:
                view = dict(row)
                view["content"] = json.loads(view.pop("content_json"))
                if len(ranked_json_bytes(view)) > MAX_SUGGESTION_REVIEW_RESPONSE_BYTES-256:
                    raise ValueError("Suggestion is too large for safe approval")
            except (ValueError,TypeError,RecursionError):
                raise ValueError("Suggestion is not safely reviewable") from None
            item_id = str(uuid.uuid4())
            connection.execute(
                """
                INSERT INTO memory_items (
                    id, profile_id, item_type, item_key, title, content_json,
                    source_type, source_ref, confidence, importance, status,
                    created_at, updated_at, valid_until, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 'active', ?, ?, NULL, '{}')
                """,
                (
                    item_id, row["profile_id"], row["item_type"], row["item_key"],
                    row["title"], row["content_json"], row["source_type"],
                    row["source_ref"], row["confidence"], now, now,
                ),
            )
            updated = connection.execute(
                """
                UPDATE memory_suggestions
                SET status = 'approved', decided_at = ?, decided_by = ?,
                    result_memory_item_id = ?
                WHERE id = ? AND profile_id = ? AND status = 'pending'
                """,
                (now, decided_by, item_id, suggestion_id, decided_by),
            )
            if updated.rowcount != 1:
                raise ValueError("Memory suggestion has already been decided")
            connection.execute(
                """
                INSERT INTO audit_log
                    (id, actor_profile_id, action, entity_type, entity_id, details_json, created_at)
                VALUES (?, ?, 'approve', 'memory_suggestion', ?, '{}', ?)
                """,
                (str(uuid.uuid4()), decided_by, suggestion_id, now),
            )
            return item_id

    def migrate_legacy_json(
        self, json_path: Path | str = LEGACY_JSON_PATH, *, expected_checksum: str | None = None
    ) -> dict:
        """Import legacy memory once per content checksum, even after relocation.

        The original source path remains in migration_runs for provenance.
        """
        source = Path(json_path)
        if not source.exists():
            if expected_checksum is not None:
                raise ValueError("Legacy source disappeared after inspection")
            raw = b"{}"
            source_name = str(source.resolve())
        else:
            raw = source.read_bytes()
            source_name = str(source.resolve())
        checksum = hashlib.sha256(raw).hexdigest()
        if expected_checksum is not None and checksum != expected_checksum:
            raise ValueError("Legacy source changed after inspection; rerun dry-run")
        try:
            legacy_data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("Legacy memory file is not valid UTF-8 JSON") from error
        if not isinstance(legacy_data, dict):
            raise ValueError("Legacy memory root must be a JSON object")

        now = utc_now()
        imported = 0
        with _database(self.db_path) as connection:
            existing = connection.execute(
                """
                SELECT status, details_json FROM migration_runs
                WHERE source_checksum = ?
                ORDER BY (status = 'completed') DESC, started_at DESC LIMIT 1
                """,
                (checksum,),
            ).fetchone()
            if existing and existing["status"] == "completed":
                return {"status": "already_migrated", "imported": 0}
            if existing:
                raise RuntimeError("A previous migration with this checksum is incomplete")

            run_id = str(uuid.uuid4())
            connection.execute(
                """
                INSERT INTO migration_runs
                    (id, source_name, source_checksum, status, started_at, details_json)
                VALUES (?, ?, ?, 'running', ?, '{}')
                """,
                (run_id, source_name, checksum, now),
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO profiles
                    (id, display_name, profile_type, created_at, updated_at)
                VALUES ('sergio', 'Серджо', 'person', ?, ?)
                """,
                (now, now),
            )
            for key, value in legacy_data.items():
                item_id = str(uuid.uuid4())
                connection.execute(
                    """
                    INSERT INTO memory_items (
                        id, profile_id, item_type, item_key, title, content_json,
                        source_type, source_ref, confidence, importance, status,
                        created_at, updated_at, valid_until, metadata_json
                    ) VALUES (?, 'sergio', 'fact', ?, ?, ?, 'legacy_json', ?, NULL, NULL,
                              'active', ?, ?, NULL, '{}')
                    """,
                    (
                        item_id, str(key), str(key), _json_dump(value),
                        checksum, now, now,
                    ),
                )
                imported += 1
            connection.execute(
                """
                UPDATE migration_runs
                SET status = 'completed', completed_at = ?, details_json = ?
                WHERE id = ?
                """,
                (utc_now(), _json_dump({"imported": imported}), run_id),
            )
        return {"status": "completed", "imported": imported}

    def legacy_json_migration_status(
        self, json_path: Path | str = LEGACY_JSON_PATH
    ) -> dict:
        """Report whether a non-empty legacy JSON source has been imported."""
        source = Path(json_path)
        raw = source.read_bytes() if source.exists() else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("Legacy memory file is not valid UTF-8 JSON") from error
        if not isinstance(data, dict):
            raise ValueError("Legacy memory root must be a JSON object")
        checksum = hashlib.sha256(raw).hexdigest()
        if not data:
            return {"required": False, "entries": 0, "checksum": checksum}
        with _database(self.db_path) as connection:
            row = connection.execute(
                """
                SELECT status FROM migration_runs
                WHERE source_checksum = ?
                ORDER BY (status = 'completed') DESC, started_at DESC LIMIT 1
                """,
                (checksum,),
            ).fetchone()
        completed = row is not None and row["status"] == "completed"
        return {
            "required": not completed,
            "entries": len(data),
            "checksum": checksum,
            "status": row["status"] if row is not None else "not_started",
        }

    @staticmethod
    def verify_backup(backup_path: Path | str) -> dict:
        """Validate a complete Memory Engine database backup without modifying it."""
        path = Path(backup_path)
        if not path.is_file():
            raise ValueError("Backup file does not exist")
        try:
            uri = path.resolve().as_uri() + "?mode=ro"
            with sqlite3.connect(uri, uri=True) as connection:
                integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
                if integrity != "ok":
                    raise ValueError(f"SQLite integrity check failed: {integrity}")
                foreign_key_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
                if foreign_key_errors:
                    raise ValueError("Backup contains foreign-key violations")
                tables = {
                    row[0] for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    )
                }
                schema_version = connection.execute("PRAGMA user_version").fetchone()[0]
                required_tables = set(tables_for_version(schema_version))
                missing = sorted(required_tables - tables)
                if missing:
                    raise ValueError("Backup is missing required tables: " + ", ".join(missing))
                if {name for name in tables if not name.startswith("sqlite_")} != required_tables:
                    raise ValueError("Memory snapshot contains unrecognized tables; keep other data separate")
                if schema_version in FOLDER_COMPATIBLE_VERSIONS:
                    verify_folder_schema(connection)
                if schema_version in LINK_COMPATIBLE_VERSIONS:
                    verify_link_schema(connection)
                if schema_version == ATTACHMENT_SCHEMA_VERSION:
                    verify_attachment_schema(connection)
                counts = {
                    table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    for table in sorted(required_tables)
                }
        except sqlite3.DatabaseError as error:
            raise ValueError("Backup is not a readable SQLite database") from error
        return {
            "ok": True,
            "integrity": integrity,
            "foreign_key_errors": 0,
            "schema_version": schema_version,
            "row_counts": counts,
        }

    def backup_to(self, destination: Path | str) -> None:
        """Create and verify a SQLite backup without replacing an existing file."""
        target = Path(destination)
        if target.resolve() == self.db_path.resolve():
            raise ValueError("Backup destination must differ from the live database")
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
        )
        os.close(fd)
        temporary = Path(temporary_name)
        try:
            with _database(self.db_path) as source:
                with sqlite3.connect(str(temporary)) as backup:
                    source.backup(backup)
            self.verify_backup(temporary)
            # Publish atomically only if the destination does not exist.
            # The temporary and destination files are on the same filesystem.
            os.link(temporary, target)
        finally:
            if temporary.exists():
                temporary.unlink()

    @staticmethod
    def restore_from_backup(
        backup_path: Path | str, destination: Path | str
    ) -> dict:
        """Restore a verified backup atomically; preserve destination on any failure."""
        source_path = Path(backup_path)
        target = Path(destination)
        if source_path.resolve() == target.resolve():
            raise ValueError("Restore destination must differ from backup source")
        if Path(str(target) + "-wal").exists() or Path(str(target) + "-shm").exists():
            raise ValueError("Restore destination has SQLite sidecar files; stop all database users first")
        MemoryStore.verify_backup(source_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".restore", dir=str(target.parent)
        )
        os.close(fd)
        temporary = Path(temporary_name)
        try:
            with sqlite3.connect(str(source_path)) as source:
                with sqlite3.connect(str(temporary)) as restored:
                    source.backup(restored)
            result = MemoryStore.verify_backup(temporary)
            os.replace(temporary, target)
            return result
        finally:
            if temporary.exists():
                temporary.unlink()
