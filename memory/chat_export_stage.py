"""Create-only isolated chat draft staging; never merge/activate existing MEMORY."""
import argparse
from contextlib import closing
from datetime import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile

from . import chat_export_draft as draft
from . import chat_export_preview as source
from .sqlite_store import MemoryStore, MAX_EDIT_CONTENT_BYTES, validate_edit_fields
from backend.core_budget import configured_protected_paths, require_budget_separation, _alias, _companions

PROFILE = 'chat_export_staged'
SOURCE_TYPE = 'chat_export_staged_reviewed_draft'
MAX_MESSAGES = 1000


def require(ok):
    if not ok:
        raise source.PreviewError('Private chat draft staging refused')


def exact_time(value):
    if value is None:
        return
    require(type(value) is str and len(value) == 27 and value.endswith('Z'))
    try:
        parsed = datetime.fromisoformat(value[:-1] + '+00:00')
    except ValueError:
        raise source.PreviewError('Private chat draft staging refused') from None
    require(parsed.year >= 1970 and parsed.isoformat(timespec='microseconds').replace('+00:00','Z') == value)


def preflight(raw, expected_sha):
    require(type(raw) is bytes and 0 < len(raw) <= draft.MAX_DRAFT_BYTES)
    require(type(expected_sha) is str and draft.DIGEST.fullmatch(expected_sha) is not None
            and hmac.compare_digest(hashlib.sha256(raw).hexdigest(), expected_sha))
    value = json.loads(raw.decode('utf-8'),object_pairs_hook=source.pairs,
                       parse_constant=source.invalid_number,parse_float=source.finite_float)
    require(type(value) is dict and set(value) == {'profile','input_sha256','selection_sha256','privacy',
            'source_kind','conversations','writes_performed'})
    require(draft.canonical(value)==raw and value['profile']==draft.PROFILE and
            value['privacy']=='private_plaintext' and value['source_kind']=='chatgpt_export_shaped_fixture'
            and value['writes_performed'] is False)
    require(all(type(value[name]) is str and draft.DIGEST.fullmatch(value[name]) is not None
                for name in ('input_sha256','selection_sha256')))
    conversations=value['conversations']
    require(type(conversations) is list and 0 < len(conversations) <= source.MAX_SELECTED)
    rows=[]; ids=set(); conv_ids=[]
    for conv in conversations:
        require(type(conv) is dict and set(conv)=={'source_conversation_id','messages'})
        cid=source.conversation_id(conv['source_conversation_id']);conv_ids.append(cid)
        messages=conv['messages'];require(type(messages) is list)
        for seq,msg in enumerate(messages,1):
            require(len(rows)<MAX_MESSAGES and type(msg) is dict and set(msg)=={'sequence','source_message_id',
                    'role','created_at_utc','text_parts'})
            require(type(msg['sequence']) is int and msg['sequence']==seq and msg['role'] in ('user','assistant'))
            mid=source.conversation_id(msg['source_message_id']);require(mid not in ids);ids.add(mid)
            exact_time(msg['created_at_utc'])
            parts=msg['text_parts'];require(type(parts) is list and 0<len(parts)<=source.MAX_PARTS and
                        all(type(p) is str for p in parts) and sum(len(p) for p in parts)<=source.MAX_TEXT_CHARS)
            content={'role':msg['role'],'source_created_at_utc':msg['created_at_utc'],
                     'sequence':seq,'text_parts':parts}
            title='Staged conversation message'
            encoded=json.dumps(content,ensure_ascii=False,sort_keys=True,separators=(',',':'))
            require(len(encoded.encode('utf-8'))<=MAX_EDIT_CONTENT_BYTES)
            validate_edit_fields(title,encoded)
            ref=cid+'/'+mid
            rows.append((ref, title, content, {'source_conversation_id':cid,'source_message_id':mid,
                        'source_input_sha256':value['input_sha256'],'source_selection_sha256':value['selection_sha256'],
                        'reviewed_draft_sha256':expected_sha}))
    require(conv_ids==sorted(set(conv_ids)) and bool(rows))
    intent={'profile':draft.PROFILE,'input_sha256':value['input_sha256'],'selected_conversation_ids':conv_ids}
    require(hmac.compare_digest(hashlib.sha256(draft.canonical(intent)).hexdigest(),value['selection_sha256']))
    return rows, {'conversation_count':len(conv_ids),'message_count':len(rows),'draft_sha256':expected_sha,
                  'source_origin_verified':False,'live_merge_performed':False}


def guard_destination(path):
    require(os.name=='posix' and path.is_absolute() and path==path.resolve() and
            not path.is_relative_to(Path(__file__).resolve().parents[1]))
    parent=path.parent.lstat()
    require(stat.S_ISDIR(parent.st_mode) and parent.st_uid==os.geteuid() and stat.S_IMODE(parent.st_mode)==0o700)
    require_budget_separation(path,agent_worker=True)
    protected=configured_protected_paths()
    for candidate in _companions(path):
        require(not any(_alias(candidate,other) for other in protected))
        require(not candidate.exists() and not candidate.is_symlink())


def stage_new(raw, expected_sha, path, *, confirm=False):
    require(confirm is True)
    rows, report=preflight(raw,expected_sha)
    path=Path(path);guard_destination(path)
    # Build only in a newly-created sibling private directory; final file is
    # published create-only atomically after all validation/verification.
    with tempfile.TemporaryDirectory(prefix='.k01-chat-stage-',dir=path.parent) as temp:
        db=Path(temp)/'staged.sqlite3';guard_destination(db)
        fd=os.open(db,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.close(fd)
        store=MemoryStore(db);store.create_profile(PROFILE,'Private staged chat draft')
        for ref,title,content,metadata in rows:
            store.add_item(PROFILE,'conversation_note',title,content,key=ref,
                           source_type=SOURCE_TYPE,source_ref=ref,metadata=metadata)
        with closing(sqlite3.connect(db)) as connection:
            require(connection.execute('PRAGMA journal_mode=DELETE').fetchone()[0]=='delete')
            actual=connection.execute('SELECT profile_id,item_type,item_key,title,content_json,source_type,source_ref,metadata_json FROM memory_items ORDER BY source_ref').fetchall()
            expected=[(PROFILE,'conversation_note',ref,title,json.dumps(content,ensure_ascii=False,sort_keys=True,separators=(',',':')),
                        SOURCE_TYPE,ref,json.dumps(metadata,ensure_ascii=False,sort_keys=True,separators=(',',':')))
                      for ref,title,content,metadata in sorted(rows)]
            require(actual==expected)
            require(connection.execute("SELECT COUNT(*) FROM memory_items WHERE profile_id='sergio'").fetchone()[0]==0)
        checked=MemoryStore.verify_backup(db)
        require(checked['row_counts']['memory_items']==len(rows))
        require(all(not p.exists() for p in _companions(db)[1:]))
        require(stat.S_IMODE(db.stat().st_mode)==0o600)
        guard_destination(path)
        with db.open('rb') as stream:os.fsync(stream.fileno())
        # Atomic link, no replace, same filesystem. Cleanup removes only our
        # private temporary name; the verified new file remains.
        os.link(db,path,follow_symlinks=False)
    return {**report,'staged_new_file':True,'schema_version':1,'live_activation_performed':False}


def main(argv=None):
    parser=draft.QuietParser(description='New isolated private SQLite stage; never a live merge.')
    parser.add_argument('--expected-draft-sha256',required=True)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--preflight',action='store_true')
    mode.add_argument('--stage-new',metavar='PRIVATE_NEW_PATH')
    parser.add_argument('--confirm-isolated-stage',action='store_true')
    args=parser.parse_args(argv)
    try:
        raw=sys.stdin.buffer.read(draft.MAX_DRAFT_BYTES+1)
        if args.preflight:
            require(not args.confirm_isolated_stage)
            result={**preflight(raw,args.expected_draft_sha256)[1],'staged_new_file':False}
        else:
            result=stage_new(raw,args.expected_draft_sha256,args.stage_new,confirm=args.confirm_isolated_stage)
    except (Exception,):
        # Fixed diagnostics for parser, path, SQLite and validation failures.
        print('Private chat draft staging refused',file=sys.stderr)
        return 2
    print(json.dumps(result,sort_keys=True,separators=(',',':')))
    return 0


if __name__=='__main__':raise SystemExit(main())
