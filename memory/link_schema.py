"""Explicit, symmetric record relations in a staged v3 memory database."""
import re
import uuid

from memory.folder_schema import BASE_TABLES, FOLDER_TABLES, FOLDER_SCHEMA_VERSION, MAX_REVISION

from memory.attachment_schema import ATTACHMENT_SCHEMA_VERSION, ATTACHMENT_TABLES

LINK_SCHEMA_VERSION = 3
LINK_TABLES = frozenset({"memory_links"})
LINK_COMPATIBLE_VERSIONS = (LINK_SCHEMA_VERSION, ATTACHMENT_SCHEMA_VERSION)
FOLDER_COMPATIBLE_VERSIONS = (FOLDER_SCHEMA_VERSION, *LINK_COMPATIBLE_VERSIONS)
MAX_LINKS_PER_OWNER = 2000

LINK_SCHEMA_STATEMENTS = (
    """CREATE TABLE memory_links (
        id TEXT PRIMARY KEY NOT NULL CHECK(length(id)=36),
        profile_id TEXT NOT NULL REFERENCES profiles(id),
        item_a TEXT NOT NULL CHECK(length(CAST(item_a AS BLOB)) BETWEEN 1 AND 128),
        item_b TEXT NOT NULL CHECK(length(CAST(item_b AS BLOB)) BETWEEN 1 AND 128),
        status TEXT NOT NULL CHECK(status IN ('active','archived')),
        revision INTEGER NOT NULL CHECK(revision>=0 AND revision<=9007199254740991),
        created_at TEXT NOT NULL CHECK(length(created_at) BETWEEN 1 AND 64),
        updated_at TEXT NOT NULL CHECK(length(updated_at) BETWEEN 1 AND 64),
        CHECK(item_a COLLATE BINARY < item_b COLLATE BINARY),
        UNIQUE(profile_id,item_a,item_b),
        FOREIGN KEY(profile_id,item_a) REFERENCES memory_items(profile_id,id),
        FOREIGN KEY(profile_id,item_b) REFERENCES memory_items(profile_id,id)
    )""",
    "CREATE INDEX idx_memory_links_a ON memory_links(profile_id,item_a,status,item_b)",
    "CREATE INDEX idx_memory_links_b ON memory_links(profile_id,item_b,status,item_a)",
)


def tables_for_version(version):
    if version == 1:
        return BASE_TABLES
    if version == FOLDER_SCHEMA_VERSION:
        return BASE_TABLES | FOLDER_TABLES
    if version == LINK_SCHEMA_VERSION:
        return BASE_TABLES | FOLDER_TABLES | LINK_TABLES
    if version == ATTACHMENT_SCHEMA_VERSION:
        return BASE_TABLES | FOLDER_TABLES | LINK_TABLES | ATTACHMENT_TABLES
    raise ValueError("Unsupported Memory Engine schema version")


def valid_record_id(value):
    # Same path-safe ASCII subset as the existing owner editor/folder preview.
    return (type(value) is str and 1 <= len(value) <= 128 and value not in (".", "..")
            and re.fullmatch(r"[-!#$&'()*+,.:;=@_~a-zA-Z0-9]+", value) is not None)


def valid_link_id(value):
    try:
        return type(value) is str and str(uuid.UUID(value)) == value
    except (ValueError, TypeError, AttributeError):
        return False


def verify_link_schema(connection):
    """Check structure and semantics, including archived links, without mutation."""
    columns = {row[1] for row in connection.execute("PRAGMA table_info(memory_links)")}
    if columns != {"id","profile_id","item_a","item_b","status","revision","created_at","updated_at"}:
        raise ValueError("Incomplete memory links schema")
    index_rows=connection.execute("PRAGMA index_list(memory_links)").fetchall()
    indexes={row[1] for row in index_rows}
    if not {"idx_memory_links_a","idx_memory_links_b"} <= indexes:
        raise ValueError("Incomplete memory link indexes")
    for name,expected in (("idx_memory_links_a",["profile_id","item_a","status","item_b"]),
                          ("idx_memory_links_b",["profile_id","item_b","status","item_a"])):
        if [row[2] for row in connection.execute(f"PRAGMA index_info({name})")]!=expected:
            raise ValueError("Invalid memory link index")
    unique_indexes={
        tuple(col[0] for col in connection.execute("SELECT name FROM pragma_index_info(?) ORDER BY seqno",(row[1],)))
        for row in index_rows if row[2] and not row[4]
    }
    if not {("id",),("profile_id","item_a","item_b")} <= unique_indexes:
        raise ValueError("Incomplete memory link uniqueness constraints")
    foreign={}
    for row in connection.execute("PRAGMA foreign_key_list(memory_links)"):
        foreign.setdefault(row[0],[]).append((row[2],row[3],row[4]))
    expected={
        frozenset({("profiles","profile_id","id")}),
        frozenset({("memory_items","profile_id","profile_id"),("memory_items","item_a","id")}),
        frozenset({("memory_items","profile_id","profile_id"),("memory_items","item_b","id")}),
    }
    if {frozenset(value) for value in foreign.values()}!=expected or len(foreign)!=3:
        raise ValueError("Incomplete memory link foreign keys")
    # Explicit joins also catch a damaged schema missing declared FKs.
    if connection.execute("""
        SELECT 1 FROM memory_links l
        LEFT JOIN profiles p ON p.id=l.profile_id
        LEFT JOIN memory_items a ON a.profile_id=l.profile_id AND a.id=l.item_a
        LEFT JOIN memory_items b ON b.profile_id=l.profile_id AND b.id=l.item_b
        WHERE p.id IS NULL OR a.id IS NULL OR b.id IS NULL LIMIT 1
        """).fetchone():
        raise ValueError("Invalid memory link owner or endpoint")
    owner = None
    count = 0
    pairs = set()
    for profile, link_id, a, b, status, revision, created, updated in connection.execute(
        "SELECT profile_id,id,item_a,item_b,status,revision,created_at,updated_at "
        "FROM memory_links ORDER BY profile_id,id"
    ):
        if owner != profile:
            owner, count, pairs = profile, 0, set()
        count += 1
        if (count > MAX_LINKS_PER_OWNER or not valid_link_id(link_id)
                or not valid_record_id(a) or not valid_record_id(b) or a >= b or (a,b) in pairs
                or status not in ("active","archived") or type(revision) is not int
                or not 0 <= revision <= MAX_REVISION
                or (revision%2==0)!=(status=="active")
                or not all(type(value) is str and 1 <= len(value) <= 64 for value in (created,updated))):
            raise ValueError("Invalid memory link snapshot metadata")
        pairs.add((a,b))
