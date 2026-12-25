"""Deterministic, local selection of relevant, current memory for CORE."""
from datetime import datetime, timezone
import json
import re


MAX_CONTEXT_ITEMS = 40


def is_current_memory(item: dict, now: datetime) -> bool:
    if item.get("status", "active") != "active":
        return False
    valid_until = item.get("valid_until")
    if valid_until is None:
        return True
    try:
        expires = datetime.fromisoformat(valid_until)
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        return expires > now
    except (ValueError, TypeError):
        # Unknown validity must not silently become trusted current memory.
        return False


def select_chat_memory(items: list[dict], query: str, *, now: datetime | None = None, require_relevance: bool = False) -> dict:
    """Rank current memory locally; keep the best item per key, with provenance."""
    now = now or datetime.now(timezone.utc)
    terms = list(dict.fromkeys(re.findall(r"[^\W_]{3,}", query.casefold(), flags=re.UNICODE)))[:24]
    ranked = []
    for item in items:
        if not is_current_memory(item, now):
            continue
        key = item.get("item_key") or item["id"]
        title = item["title"]
        content = item["content"]
        key_title = f"{key} {title}".casefold()
        try:
            content_text = json.dumps(content, ensure_ascii=False, sort_keys=True, allow_nan=False)[:12000].casefold()
        except (TypeError, ValueError):
            continue
        relevance = sum(3 * (term in key_title) + (term in content_text) for term in terms)
        if require_relevance and relevance == 0:
            continue
        rank = (relevance, float(item.get("importance") or 0), item.get("updated_at") or "")
        ranked.append((rank, key, item))

    ranked.sort(key=lambda entry: entry[0], reverse=True)
    selected = {}
    for _, key, item in ranked:
        if key in selected:
            continue
        selected[key] = {
            "type": item["item_type"],
            "title": item["title"],
            "content": item["content"],
            "updated_at": item["updated_at"],
        }
        if len(selected) >= MAX_CONTEXT_ITEMS:
            break
    return selected
