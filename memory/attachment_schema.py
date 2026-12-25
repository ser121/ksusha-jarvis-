"""Private, bounded, opaque attachments. No parsing, execution or remote fetch."""
import hashlib
import re
import unicodedata

from memory.folder_schema import MAX_REVISION

ATTACHMENT_SCHEMA_VERSION = 4
ATTACHMENT_TABLES = frozenset({"memory_attachments"})
MAX_ATTACHMENT_BYTES = 2 * 1024 * 1024
MAX_OWNER_BYTES = 20 * 1024 * 1024
MAX_OWNER_ATTACHMENTS = 200
MEDIA_TYPES = {"application/pdf": ".pdf", "image/jpeg": ".jpg",
               "image/png": ".png", "text/plain": ".txt"}

ATTACHMENT_SCHEMA_STATEMENTS = (
    """CREATE TABLE memory_attachments (
        id TEXT PRIMARY KEY NOT NULL CHECK(length(id)=36),
        profile_id TEXT NOT NULL REFERENCES profiles(id),
        item_id TEXT NOT NULL,
        filename TEXT NOT NULL CHECK(length(CAST(filename AS BLOB)) BETWEEN 1 AND 160),
        media_type TEXT NOT NULL CHECK(media_type IN ('application/pdf','image/jpeg','image/png','text/plain')),
        size INTEGER NOT NULL CHECK(size BETWEEN 1 AND 2097152),
        sha256 TEXT NOT NULL CHECK(length(sha256)=64),
        contents BLOB NOT NULL CHECK(typeof(contents)='blob' AND length(contents)=size),
        status TEXT NOT NULL CHECK(status IN ('active','archived')),
        revision INTEGER NOT NULL CHECK(revision BETWEEN 0 AND 9007199254740991),
        created_at TEXT NOT NULL CHECK(length(created_at) BETWEEN 1 AND 64),
        updated_at TEXT NOT NULL CHECK(length(updated_at) BETWEEN 1 AND 64),
        UNIQUE(profile_id,item_id,sha256),
        FOREIGN KEY(profile_id,item_id) REFERENCES memory_items(profile_id,id)
    )""",
    "CREATE INDEX idx_memory_attachments_scope ON memory_attachments(profile_id,item_id,status,updated_at,id)",
)


def validate_payload(filename, media_type, contents):
    """Check only the envelope/signature, never assert the file is safe to open."""
    if (type(filename) is not str or not filename or len(filename.encode("utf-8")) > 160
            or filename != unicodedata.normalize("NFC", filename)
            or filename != filename.strip() or filename.startswith(".")
            or any(not (ch.isalnum() or ch in " ._-()") for ch in filename)):
        raise ValueError("Invalid attachment filename")
    if type(media_type) is not str or media_type not in MEDIA_TYPES:
        raise ValueError("Unsupported attachment type")
    extensions = (".jpg", ".jpeg") if media_type == "image/jpeg" else (MEDIA_TYPES[media_type],)
    if not filename.lower().endswith(extensions):
        raise ValueError("Attachment extension does not match media type")
    if type(contents) is not bytes or not 1 <= len(contents) <= MAX_ATTACHMENT_BYTES:
        raise ValueError("Invalid attachment size")
    if media_type == "application/pdf":
        valid = re.match(rb"%PDF-[12]\.[0-9](?:\r|\n)", contents) is not None and contents.rstrip().endswith(b"%%EOF")
    elif media_type == "image/jpeg":
        valid = len(contents) >= 8 and contents.startswith(b"\xff\xd8\xff") and contents.endswith(b"\xff\xd9")
    elif media_type == "image/png":
        valid = (len(contents) >= 45 and contents.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
                 and contents.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82"))
    else:
        try:
            decoded = contents.decode("utf-8")
            valid = all(ch in "\t\r\n" or unicodedata.category(ch)[0] != "C" for ch in decoded)
        except UnicodeDecodeError:
            valid = False
    if not valid:
        raise ValueError("Invalid attachment envelope")
    return hashlib.sha256(contents).hexdigest()


def verify_attachment_schema(c):
    from memory.link_schema import valid_link_id, valid_record_id
    expected = {"id", "profile_id", "item_id", "filename", "media_type", "size",
                "sha256", "contents", "status", "revision", "created_at", "updated_at"}
    if {r[1] for r in c.execute("PRAGMA table_info(memory_attachments)")} != expected:
        raise ValueError("Incomplete attachment schema")
    indexes = c.execute("PRAGMA index_list(memory_attachments)").fetchall()
    unique = {tuple(col[0] for col in c.execute("SELECT name FROM pragma_index_info(?) ORDER BY seqno", (r[1],)))
              for r in indexes if r[2] and not r[4]}
    if not {("id",), ("profile_id", "item_id", "sha256")} <= unique:
        raise ValueError("Incomplete attachment uniqueness constraints")
    if [r[2] for r in c.execute("PRAGMA index_info(idx_memory_attachments_scope)")] != [
            "profile_id", "item_id", "status", "updated_at", "id"]:
        raise ValueError("Invalid attachment scope index")
    foreign = {}
    for r in c.execute("PRAGMA foreign_key_list(memory_attachments)"):
        foreign.setdefault(r[0], []).append((r[2], r[3], r[4]))
    if len(foreign) != 2 or {frozenset(x) for x in foreign.values()} != {
        frozenset({("profiles", "profile_id", "id")}),
        frozenset({("memory_items", "profile_id", "profile_id"), ("memory_items", "item_id", "id")})
    }:
        raise ValueError("Incomplete attachment owner constraints")
    if c.execute("""SELECT 1 FROM memory_attachments a LEFT JOIN memory_items m
        ON a.profile_id=m.profile_id AND a.item_id=m.id
        LEFT JOIN profiles p ON a.profile_id=p.id
        WHERE m.id IS NULL OR p.id IS NULL OR typeof(a.contents)!='blob'
        OR typeof(a.size)!='integer' OR a.size<1 OR a.size>? OR length(a.contents)!=a.size
        LIMIT 1""", (MAX_ATTACHMENT_BYTES,)).fetchone():
        raise ValueError("Invalid attachment ownership or size")
    if c.execute("""SELECT 1 FROM memory_attachments GROUP BY profile_id
        HAVING count(*)>? OR sum(size)>? LIMIT 1""", (MAX_OWNER_ATTACHMENTS, MAX_OWNER_BYTES)).fetchone():
        raise ValueError("Attachment snapshot exceeds quota")
    # Fetch only one bounded blob at a time; no decoding other than plain text.
    for row in c.execute("""SELECT id,item_id,filename,media_type,size,sha256,contents,
            status,revision,created_at,updated_at FROM memory_attachments"""):
        i, item, name, media, size, digest, body, status, rev, created, updated = row
        if (not valid_link_id(i) or not valid_record_id(item)
                or status not in ("active", "archived") or type(rev) is not int
                or not 0 <= rev <= MAX_REVISION or (rev % 2 == 0) != (status == "active")
                or not all(type(v) is str and 1 <= len(v) <= 64 for v in (created, updated))
                or size != len(body) or digest != validate_payload(name, media, body)):
            raise ValueError("Invalid attachment snapshot metadata or digest")
