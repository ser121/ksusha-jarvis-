"""Additive Memory schema v2 for real, owner-scoped folders.

This module contains no automatic migration or external I/O. Use the
separate verified staging-copy migration, never a live database.
"""
import unicodedata
import uuid

BASE_TABLES = frozenset({
    "profiles", "memory_items", "memory_suggestions",
    "memory_item_versions", "audit_log", "migration_runs",
})
FOLDER_TABLES = frozenset({"memory_folders", "memory_folder_items"})
FOLDER_SCHEMA_VERSION = 2
MAX_FOLDERS_PER_OWNER = 500
MAX_FOLDER_DEPTH = 8
MAX_NAME_CHARS = 80
MAX_REVISION = 2**53 - 1

SCHEMA_STATEMENTS = (
    "CREATE UNIQUE INDEX idx_memory_items_owner_id ON memory_items(profile_id,id)",
    """CREATE TABLE memory_folders (
        id TEXT PRIMARY KEY NOT NULL CHECK(length(id)=36),
        profile_id TEXT NOT NULL REFERENCES profiles(id),
        parent_id TEXT,
        name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 80 AND length(CAST(name AS BLOB))<=320),
        name_key TEXT NOT NULL CHECK(length(CAST(name_key AS BLOB)) BETWEEN 1 AND 640),
        status TEXT NOT NULL CHECK(status IN ('active','archived')),
        revision INTEGER NOT NULL CHECK(revision>=0 AND revision<=9007199254740991),
        created_at TEXT NOT NULL CHECK(length(created_at) BETWEEN 1 AND 64),
        updated_at TEXT NOT NULL CHECK(length(updated_at) BETWEEN 1 AND 64),
        UNIQUE(profile_id,id),
        CHECK(parent_id IS NULL OR parent_id<>id),
        FOREIGN KEY(profile_id,parent_id) REFERENCES memory_folders(profile_id,id)
    )""",
    """CREATE UNIQUE INDEX idx_folder_active_name
        ON memory_folders(profile_id,coalesce(parent_id,''),name_key)
        WHERE status='active'""",
    "CREATE INDEX idx_folder_parent ON memory_folders(profile_id,parent_id,status)",
    """CREATE TABLE memory_folder_items (
        item_id TEXT PRIMARY KEY NOT NULL,
        profile_id TEXT NOT NULL REFERENCES profiles(id),
        folder_id TEXT,
        revision INTEGER NOT NULL CHECK(revision>=1 AND revision<=9007199254740991),
        updated_at TEXT NOT NULL CHECK(length(updated_at) BETWEEN 1 AND 64),
        FOREIGN KEY(profile_id,item_id) REFERENCES memory_items(profile_id,id),
        FOREIGN KEY(profile_id,folder_id) REFERENCES memory_folders(profile_id,id)
    )""",
    "CREATE INDEX idx_folder_items ON memory_folder_items(profile_id,folder_id)",
)


def normalize_name(value: str) -> tuple[str, str]:
    if type(value) is not str:
        raise ValueError("Invalid folder name")
    name = value.strip()
    if (not 1 <= len(name) <= MAX_NAME_CHARS or len(name.encode("utf-8")) > 320
            or any(unicodedata.category(char).startswith("C") for char in name)
            or name in (".", "..") or "/" in name or "\\" in name):
        raise ValueError("Invalid folder name")
    key = unicodedata.normalize("NFKC", name).casefold().strip()
    if not key or len(key.encode("utf-8")) > 640:
        raise ValueError("Invalid folder name")
    return name, key


def verify_tree(tree: dict[str, tuple[str | None, str]]) -> None:
    """Check all parent paths, including archived history, with bounded depth."""
    if len(tree) > MAX_FOLDERS_PER_OWNER:
        raise ValueError("Folder count limit exceeded")
    for folder_id, (_, status) in tree.items():
        seen = set()
        current = folder_id
        while current is not None:
            if current in seen or current not in tree:
                raise ValueError("Folder cycle or missing parent")
            seen.add(current)
            if len(seen) > MAX_FOLDER_DEPTH:
                raise ValueError("Folder depth limit exceeded")
            parent, ancestor_status = tree[current]
            if status == "active" and ancestor_status != "active":
                raise ValueError("Active folder cannot be under archived folder")
            current = parent


def verify_folder_schema(connection) -> None:
    """Validate semantics of a v2 snapshot. No mutation; all errors generic."""
    # The DB FK check separately rejects cross-owner parents/items.
    indexes={row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    if not {"idx_memory_items_owner_id","idx_folder_active_name","idx_folder_parent","idx_folder_items"} <= indexes:
        raise ValueError("Incomplete folder indexes")
    owner = None
    tree = {}
    sibling_keys=set()
    for profile_id, folder_id, parent, name, key, status, revision, created, updated in connection.execute(
        "SELECT profile_id,id,parent_id,name,name_key,status,revision,created_at,updated_at "
        "FROM memory_folders ORDER BY profile_id,id"
    ):
        if owner is not None and owner != profile_id:
            verify_tree(tree); tree = {}; sibling_keys=set()
        owner = profile_id
        try:
            if str(uuid.UUID(folder_id)) != folder_id:
                raise ValueError("Invalid folder ID")
        except (ValueError,TypeError,AttributeError):
            raise ValueError("Invalid folder ID") from None
        if (normalize_name(name) != (name,key) or status not in ("active","archived")
                or not all(type(value) is str and 1<=len(value)<=64 for value in (created,updated))
                or type(revision) is not int or not 0 <= revision <= MAX_REVISION
                or len(tree) >= MAX_FOLDERS_PER_OWNER):
            raise ValueError("Invalid folder snapshot metadata")
        if status=="active":
            sibling=(parent,key)
            if sibling in sibling_keys:
                raise ValueError("Duplicate folder name")
            sibling_keys.add(sibling)
        tree[folder_id] = (parent,status)
    verify_tree(tree)
    if connection.execute(
        "SELECT 1 FROM memory_folder_items AS p "
        "LEFT JOIN memory_folders AS f ON f.profile_id=p.profile_id AND f.id=p.folder_id "
        "LEFT JOIN memory_items AS m ON m.profile_id=p.profile_id AND m.id=p.item_id "
        "WHERE m.id IS NULL OR (p.folder_id IS NOT NULL AND (f.id IS NULL OR f.status<>'active')) "
        "OR typeof(p.revision)<>'integer' OR p.revision<1 OR p.revision>9007199254740991 OR length(p.updated_at) NOT BETWEEN 1 AND 64 LIMIT 1"
    ).fetchone():
        raise ValueError("Invalid folder placement")
