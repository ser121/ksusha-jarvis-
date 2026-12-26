"""Explicit offline private text-draft bytes, not a MEMORY importer."""
import argparse
import hashlib
import hmac
import json
import re
import sys

from . import chat_export_preview as source

PROFILE = 'chatgpt-conversations-private-text-draft-v1'
MAX_DRAFT_BYTES = 8 * 1024 * 1024
DIGEST = re.compile(r'[0-9a-f]{64}\Z')


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                       allow_nan=False) + '\n').encode('utf-8')


def prepare(raw, selected_ids):
    """Validate complete selected paths and bind exact input bytes + selection."""
    index = source.index_conversations(source.read_export(raw))
    source.require(type(selected_ids) in (tuple, list) and 0 < len(selected_ids) <= source.MAX_SELECTED)
    selected = sorted(source.conversation_id(cid) for cid in selected_ids)
    source.require(len(set(selected)) == len(selected) and all(cid in index for cid in selected))
    intent = {'profile': PROFILE, 'input_sha256': hashlib.sha256(raw).hexdigest(),
              'selected_conversation_ids': selected}
    digest = hashlib.sha256(canonical(intent)).hexdigest()
    rows = []
    message_ids = set()
    for cid in selected:
        messages = []
        for message in source.current_path(index[cid]):
            info = source.visible_metadata(message)
            if info is None:
                continue
            # Require actual canonical source identifiers rather than inventing
            # IDs from timestamps or private text. Ambiguous duplicate identities
            # anywhere in the selected material fail the whole rehearsal.
            mid = source.conversation_id(message.get('id'))
            source.require(mid not in message_ids)
            message_ids.add(mid)
            messages.append({'sequence':len(messages)+1, 'source_message_id':mid,
                             **info, 'text_parts':list(message['content']['parts'])})
        rows.append({'source_conversation_id':cid, 'messages':messages})
    draft = {'profile':PROFILE, 'input_sha256':intent['input_sha256'], 'selection_sha256':digest,
             'privacy':'private_plaintext', 'source_kind':'chatgpt_export_shaped_fixture',
             'conversations':rows, 'writes_performed':False}
    # Serialize before any stdout emission: even a late invalid path or an
    # oversized rendered draft refuses the whole operation, not a partial file.
    data = canonical(draft)
    source.require(len(data) <= MAX_DRAFT_BYTES)
    review = {'profile':PROFILE, 'mode':'review_metadata_only', 'selection_sha256':digest,
              'input_sha256':intent['input_sha256'], 'selected_conversation_ids':selected,
              'conversations':[{'source_conversation_id':row['source_conversation_id'],
                  'visible_message_count':len(row['messages']),
                  'messages':[{'sequence':item['sequence'],'role':item['role'],
                              'created_at_utc':item['created_at_utc']} for item in row['messages']]}
                  for row in rows],
              'writes_performed':False}
    return review, data


def review(raw, selected_ids):
    return prepare(raw, selected_ids)[0]


def emit_private_draft(raw, selected_ids, expected_digest, *, confirm_plaintext=False):
    source.require(confirm_plaintext is True and type(expected_digest) is str
                   and DIGEST.fullmatch(expected_digest) is not None)
    result, data = prepare(raw, selected_ids)
    source.require(hmac.compare_digest(result['selection_sha256'], expected_digest))
    return data


class QuietParser(argparse.ArgumentParser):
    def error(self, message):
        # Do not expose malformed user-provided arguments, selections or paths.
        self.exit(2, 'Private transfer draft refused\n')


def main(argv=None):
    parser = QuietParser(description='Offline private text draft; never a DB import. Review before emitting plaintext.')
    parser.add_argument('--profile', required=True, choices=[PROFILE])
    parser.add_argument('--select', action='append', required=True, metavar='CONVERSATION_UUID')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--review', action='store_true')
    mode.add_argument('--emit-private-draft', action='store_true')
    parser.add_argument('--expected-digest')
    parser.add_argument('--confirm-plaintext', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.review:
            source.require(args.expected_digest is None and not args.confirm_plaintext)
        else:
            source.require(args.confirm_plaintext and type(args.expected_digest) is str
                           and DIGEST.fullmatch(args.expected_digest) is not None)
        raw = sys.stdin.buffer.read(source.MAX_BYTES+1)
        if args.review:
            output = canonical(review(raw, args.select))
        else:
            output = emit_private_draft(raw, args.select, args.expected_digest,
                                        confirm_plaintext=args.confirm_plaintext)
    except (source.PreviewError, UnicodeError, RecursionError, OverflowError):
        print('Private transfer draft refused', file=sys.stderr)
        return 2
    sys.stdout.buffer.write(output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
