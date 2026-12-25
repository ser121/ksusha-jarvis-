"""Offline metadata-only rehearsal for one narrow conversations.json shape."""
import argparse
from datetime import datetime, timezone
import json
import math
import re
import sys
import uuid

PROFILE = 'chatgpt-conversations-tree-preview-v1'
MAX_BYTES = 8 * 1024 * 1024
MAX_CONVERSATIONS = 100
MAX_NODES = 10_000
MAX_SELECTED = 20
MAX_PARTS = 100
MAX_TEXT_CHARS = 100_000
NODE_ID = re.compile(r'[A-Za-z0-9_-]{1,128}\Z')


class PreviewError(ValueError):
    """Fixed safe refusal; never include export content."""


def require(ok):
    if not ok:
        raise PreviewError('Unsupported or invalid conversation export preview')


def pairs(items):
    obj = {}
    for key, value in items:
        require(key not in obj)
        obj[key] = value
    return obj


def invalid_number(_):
    raise PreviewError('Unsupported or invalid conversation export preview')


def finite_float(value):
    number = float(value)
    require(math.isfinite(number))
    return number


def read_export(raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES)
    try:
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=pairs, parse_constant=invalid_number, parse_float=finite_float)
    except (UnicodeError, ValueError, RecursionError, OverflowError):
        raise PreviewError('Unsupported or invalid conversation export preview') from None
    require(type(data) is list and 0 < len(data) <= MAX_CONVERSATIONS)
    return data


def conversation_id(value):
    require(type(value) is str and len(value) == 36)
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        raise PreviewError('Unsupported or invalid conversation export preview') from None
    require(str(parsed) == value)
    return value


def node_id(value):
    require(type(value) is str and NODE_ID.fullmatch(value) is not None)
    return value


def timestamp(value):
    if value is None:
        return None
    require(type(value) in (int, float) and 0 <= value <= 253402300799 and math.isfinite(value))
    try:
        return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')
    except (ValueError, OverflowError, OSError):
        raise PreviewError('Unsupported or invalid conversation export preview') from None


def index_conversations(data):
    index = {}
    total = 0
    for item in data:
        require(type(item) is dict)
        cid = conversation_id(item.get('id'))
        if 'conversation_id' in item:
            require(conversation_id(item['conversation_id']) == cid)
        require(cid not in index)
        mapping = item.get('mapping')
        require(type(mapping) is dict and 0 < len(mapping) <= MAX_NODES)
        total += len(mapping)
        require(total <= MAX_NODES)
        current = node_id(item.get('current_node'))
        require(current in mapping)
        index[cid] = item
    return index


def current_path(item):
    mapping = item['mapping']
    cursor = item['current_node']
    visited = set()
    chain = []
    while cursor is not None:
        node_id(cursor)
        require(cursor not in visited and cursor in mapping)
        visited.add(cursor)
        node = mapping[cursor]
        require(type(node) is dict and node_id(node.get('id')) == cursor and 'parent' in node and 'message' in node)
        chain.append(node['message'])
        cursor = node['parent']
    return reversed(chain)


def visible_metadata(message):
    if message is None:
        return None
    require(type(message) is dict and type(message.get('author')) is dict)
    role = message['author'].get('role')
    require(role in ('system','tool','developer','user','assistant'))
    if role in ('system','tool','developer'):
        return None
    metadata = message.get('metadata', {})
    require(type(metadata) is dict)
    for flag in ('is_visually_hidden_from_conversation', 'is_user_system_message'):
        require(flag not in metadata or type(metadata[flag]) is bool)
        if metadata.get(flag) is True:
            return None
    channel = message.get('channel')
    require(channel is None or channel in ('final','analysis','commentary'))
    if channel in ('analysis','commentary'):
        return None
    recipient = message.get('recipient')
    require(recipient is None or type(recipient) is str)
    if recipient not in (None,'all'):
        return None
    content = message.get('content')
    require(type(content) is dict and content.get('content_type') == 'text')
    parts = content.get('parts')
    require(type(parts) is list and 0 < len(parts) <= MAX_PARTS and all(type(p) is str for p in parts))
    require(sum(len(p) for p in parts) <= MAX_TEXT_CHARS)
    # Validate text encoding without copying it into the output. Disallow
    # unpaired surrogate escapes even though json.loads accepts them.
    try:
        for part in parts:
            part.encode('utf-8', errors='strict')
    except UnicodeError:
        raise PreviewError('Unsupported or invalid conversation export preview') from None
    return {'role': role, 'created_at_utc': timestamp(message.get('create_time'))}


def preview(raw, *, selected_ids=None):
    """Inventory lists only canonical IDs; selection yields role/time metadata.

    This is not a ChatGPT export parser guarantee or a memory import format.
    All paths are validated only for selected conversations; inventory does not
    inspect message content, and unselected branches are never traversed.
    """
    index = index_conversations(read_export(raw))
    if selected_ids is None:
        return {'profile':PROFILE, 'mode':'inventory', 'conversation_count':len(index),
                'conversation_ids': sorted(index), 'writes_performed':False}
    require(type(selected_ids) in (list, tuple) and 0 < len(selected_ids) <= MAX_SELECTED)
    selected = [conversation_id(cid) for cid in selected_ids]
    require(len(set(selected)) == len(selected) and all(cid in index for cid in selected))
    rows = []
    for cid in sorted(selected):
        messages = []
        for message in current_path(index[cid]):
            value = visible_metadata(message)
            if value is not None:
                messages.append({'sequence':len(messages)+1, **value})
        rows.append({'conversation_id':cid,'visible_message_count':len(messages),'messages':messages})
    return {'profile':PROFILE, 'mode':'selected_metadata', 'conversations':rows,
            'writes_performed':False}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Offline metadata-only synthetic rehearsal; no database or provider.')
    parser.add_argument('--profile', required=True, choices=[PROFILE])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--inventory', action='store_true')
    mode.add_argument('--select', action='append', metavar='CONVERSATION_UUID')
    args = parser.parse_args(argv)
    try:
        result = preview(sys.stdin.buffer.read(MAX_BYTES+1), selected_ids=args.select if not args.inventory else None)
    except PreviewError:
        print('Conversation export preview refused', file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, ensure_ascii=True, separators=(',',':')))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
