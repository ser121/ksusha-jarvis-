"""Bounded local full-text retrieval; no persisted index or external calls.

Only caller-selected authorized records enter the ephemeral in-memory index.
"""
from contextlib import closing
from datetime import datetime, timezone
import re
import json
import sqlite3
import unicodedata

from memory.context import is_current_memory


MAX_RANKED_CANDIDATES = 1500
MAX_INDEX_CHARS = 2_000_000
MAX_QUERY_CHARS = 256
MAX_QUERY_TERMS = 12
MAX_TERM_CHARS = 64
MAX_KEY_CHARS = 500
MAX_TITLE_CHARS = 1000
MAX_BODY_CHARS = 12000
MAX_RANKED_RESPONSE_BYTES = 256 * 1024


def ranked_json_bytes(value) -> bytes:
    """Canonical wire serializer shared by budget accounting and HTTP output."""
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def normalized(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")


def tokenize(value: str) -> list[str]:
    return re.findall(r"[^\W_]+", normalized(value), flags=re.UNICODE)


def query_terms(query: str) -> list[str]:
    if len(query) > MAX_QUERY_CHARS:
        raise ValueError(f"Ranked query must be at most {MAX_QUERY_CHARS} characters")
    terms = list(dict.fromkeys(tokenize(query)))
    if len(terms) > MAX_QUERY_TERMS or any(len(term) > MAX_TERM_CHARS for term in terms):
        raise ValueError("Ranked query has too many or too-long terms")
    return terms


def _fallback(rows: list[tuple], terms: list[str], limit: int) -> list[str]:
    def matches(term, tokens):
        return any(token.startswith(term) if len(term) >= 2 else token == term for token in tokens)
    ranked = []
    for order, (item_id, key, title, body) in enumerate(rows):
        fields = [tokenize(value) for value in (key, title, body)]
        score = sum(weight * matches(term, tokens) for term in terms
                    for weight, tokens in zip((4, 5, 1), fields))
        if score:
            ranked.append((-score, order, item_id))
    ranked.sort()
    return [entry[2] for entry in ranked[:limit]]


def _rank_fts(rows: list[tuple], terms: list[str], limit: int) -> list[str]:
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.execute(
            "CREATE VIRTUAL TABLE local_index USING fts5(item_id UNINDEXED, item_key, title, body, tokenize='unicode61 remove_diacritics 2')"
        )
        connection.executemany("INSERT INTO local_index VALUES (?, ?, ?, ?)", rows)
        # Only normalized alphanumeric tokens are interpolated into the FTS
        # expression; quoting makes operator words literal and binding keeps
        # the expression out of SQL syntax.
        expression = " OR ".join('"' + term + '"' + ("*" if len(term) >= 2 else "") for term in terms)
        hits = connection.execute(
            "SELECT item_id FROM local_index WHERE local_index MATCH ? "
            "ORDER BY bm25(local_index, 0, 4, 5, 1), rowid LIMIT ?",
            (expression, limit),
        )
        return [row[0] for row in hits]


def rank_candidates(candidates: list[dict], terms: list[str], limit: int, *, use_fts: bool = True) -> dict:
    """Return local ranked IDs and explicit truncation metadata for authorized candidates."""
    rows = []
    used = 0
    truncated = False
    now = datetime.now(timezone.utc)
    for item in candidates:
        if not is_current_memory(item, now):
            continue
        key = normalized(item["item_key"] or "")
        title = normalized(item["title"])
        body = normalized(item["body"])
        size = len(key) + len(title) + len(body)
        if used + size > MAX_INDEX_CHARS:
            truncated = True
            break
        used += size
        rows.append((item["id"], key, title, body))
        truncated = truncated or bool(item.get("field_truncated", False))
    engine = "none"
    ids = []
    if terms and rows:
        if use_fts:
            try:
                ids = _rank_fts(rows, terms, limit)
                engine = "fts5"
            except sqlite3.OperationalError as error:
                if "no such module" not in str(error).lower() or "fts5" not in str(error).lower():
                    raise
                use_fts = False
        if not use_fts:
            ids = _fallback(rows, terms, limit)
            engine = "unicode-fallback"
    return {"ids": ids, "engine": engine, "indexed_count": len(rows), "truncated": truncated}
