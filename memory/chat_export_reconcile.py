"""Read-only count-only reconciliation of two verified, isolated staged chat copies."""
from contextlib import closing
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys

from . import chat_export_draft as draft
from . import chat_export_preview as source
from . import chat_export_stage as stage
from .folder_schema import BASE_TABLES
from .sqlite_store import MAX_EDIT_CONTENT_BYTES, strict_json_loads
from backend.core_budget import configured_protected_paths, require_budget_separation, _alias, _companions

MAX_DB_BYTES = 32 * 1024 * 1024
MAX_METADATA_BYTES = 2048
ROW_COLUMNS = ('profile_id','item_type','item_key','title','content_json','source_type','source_ref','status','metadata_json')


def require(ok):
    if not ok:
        raise source.PreviewError('Offline chat reconciliation refused')


def path_identity(path):
    require(os.name=='posix' and path.is_absolute() and path==path.resolve() and
            not path.is_relative_to(Path(__file__).resolve().parents[1]))
    parent=path.parent.lstat()
    require(stat.S_ISDIR(parent.st_mode) and parent.st_uid==os.geteuid() and stat.S_IMODE(parent.st_mode)==0o700)
    require_budget_separation(path,agent_worker=True)
    protected=configured_protected_paths()
    for candidate in _companions(path):
        require(not any(_alias(candidate,other) for other in protected))
    for companion in _companions(path)[1:]:
        require(not companion.exists() and not companion.is_symlink())
    info=path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid==os.geteuid() and stat.S_IMODE(info.st_mode)==0o600
            and info.st_nlink==1 and 0<info.st_size<=MAX_DB_BYTES)
    return info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns


def fingerprint(path, identity):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(stream.fileno())
        require((info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns)==identity)
        content=stream.read(MAX_DB_BYTES+1)
        require(len(content)==identity[2])
    require(path_identity(path)==identity)
    return hashlib.sha256(content).hexdigest()


def canonical_json(raw,max_bytes):
    require(type(raw) is str and len(raw.encode('utf-8'))<=max_bytes)
    value=strict_json_loads(raw)
    require(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))==raw)
    return value


def row_projection(row):
    profile,kind,key,title,content_raw,source_type,ref,status,metadata_raw=row
    require(profile==stage.PROFILE and kind=='conversation_note' and source_type==stage.SOURCE_TYPE and
            title=='Staged conversation message' and status=='active' and type(ref) is str and key==ref)
    data=canonical_json(content_raw,MAX_EDIT_CONTENT_BYTES)
    provenance=canonical_json(metadata_raw,MAX_METADATA_BYTES)
    require(type(data) is dict and set(data)=={'role','source_created_at_utc','sequence','text_parts'} and
            type(provenance) is dict and set(provenance)=={'source_conversation_id','source_message_id',
                         'source_input_sha256','source_selection_sha256','reviewed_draft_sha256'})
    cid=source.conversation_id(provenance['source_conversation_id']);mid=source.conversation_id(provenance['source_message_id'])
    require(ref==cid+'/'+mid and type(data['sequence']) is int and 1<=data['sequence']<=stage.MAX_MESSAGES
            and data['role'] in ('user','assistant'))
    stage.exact_time(data['source_created_at_utc'])
    parts=data['text_parts'];require(type(parts) is list and 0<len(parts)<=source.MAX_PARTS and
            all(type(p) is str for p in parts) and sum(len(p) for p in parts)<=source.MAX_TEXT_CHARS)
    require(all(type(provenance[k]) is str and draft.DIGEST.fullmatch(provenance[k]) is not None for k in
                ('source_input_sha256','source_selection_sha256','reviewed_draft_sha256')))
    digest=hashlib.sha256(draft.canonical({'content':data,'provenance':provenance})).hexdigest()
    return mid,cid,data['sequence'],digest,data,provenance


def inventory(path, *, include_provenance=False):
    """Strictly supports only the dedicated v1 profile, not ordinary live MEMORY."""
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
        remaining=5000
        def progress():
            nonlocal remaining
            remaining-=1
            return int(remaining<=0)
        db.set_progress_handler(progress,1000)
        require(db.execute('PRAGMA user_version').fetchone()==(1,))
        schema=db.execute("SELECT type,name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' LIMIT 32").fetchall()
        require(len(schema)<32 and {name for kind,name,_ in schema if kind=='table'}==set(BASE_TABLES))
        require(all(kind in ('table','index') and (kind!='table' or type(sql) is str and sql.startswith('CREATE TABLE '))
                    for kind,_,sql in schema))
        require(db.execute('PRAGMA quick_check(1)').fetchone()==('ok',))
        require(db.execute('PRAGMA foreign_key_check').fetchone() is None)
        require(db.execute('SELECT id FROM profiles ORDER BY id LIMIT 3').fetchall()==[(stage.PROFILE,),('sergio',)])
        require(db.execute('SELECT COUNT(*) FROM memory_suggestions').fetchone()==(0,))
        count=db.execute('SELECT COUNT(*) FROM memory_items').fetchone()[0]
        require(0<count<=stage.MAX_MESSAGES)
        caps=(64,64,128,128,MAX_EDIT_CONTENT_BYTES,128,128,16,MAX_METADATA_BYTES)
        bounds=' OR '.join(f"{col} IS NULL OR length(CAST({col} AS BLOB))>{cap}" for col,cap in zip(ROW_COLUMNS,caps))
        require(db.execute('SELECT 1 FROM memory_items WHERE '+bounds+' LIMIT 1').fetchone() is None)
        rows=db.execute('SELECT '+','.join(ROW_COLUMNS)+' FROM memory_items LIMIT ?', (stage.MAX_MESSAGES+1,)).fetchall()
        require(len(rows)==count)
        result={}; sequences={}; signatures=set(); reconstructed={}
        for row in rows:
            mid,cid,sequence,digest,data,provenance=row_projection(row)
            signatures.add(tuple(provenance[k] for k in ('source_input_sha256','source_selection_sha256','reviewed_draft_sha256')))
            reconstructed.setdefault(cid,[]).append({'sequence':sequence,'source_message_id':mid,'role':data['role'],
                'created_at_utc':data['source_created_at_utc'],'text_parts':data['text_parts']})
            require(mid not in result)
            result[mid]=(cid,digest)
            sequences.setdefault(cid,set())
            require(sequence not in sequences[cid]);sequences[cid].add(sequence)
        require(all(group==set(range(1,len(group)+1)) for group in sequences.values()))
        require(len(signatures)==1 and 0<len(reconstructed)<=source.MAX_SELECTED)
        input_hash,selection_hash,draft_hash=next(iter(signatures))
        intent={'profile':draft.PROFILE,'input_sha256':input_hash,'selected_conversation_ids':sorted(reconstructed)}
        require(hmac.compare_digest(hashlib.sha256(draft.canonical(intent)).hexdigest(),selection_hash))
        rebuilt={'profile':draft.PROFILE,'input_sha256':input_hash,'selection_sha256':selection_hash,
                 'privacy':'private_plaintext','source_kind':'chatgpt_export_shaped_fixture','writes_performed':False,
                 'conversations':[{'source_conversation_id':cid,'messages':sorted(reconstructed[cid],key=lambda m:m['sequence'])}
                                  for cid in sorted(reconstructed)]}
        encoded=draft.canonical(rebuilt)
        require(len(encoded)<=draft.MAX_DRAFT_BYTES and hmac.compare_digest(hashlib.sha256(encoded).hexdigest(),draft_hash))
        if include_provenance:
            return result, {'source_input_sha256':input_hash,'source_selection_sha256':selection_hash,
                            'reviewed_draft_sha256':draft_hash}
        return result


def reconcile(source_path,target_path,source_sha,target_sha,*,confirm=False):
    require(confirm is True and all(type(value) is str and draft.DIGEST.fullmatch(value) is not None
                                   for value in (source_sha,target_sha)))
    paths=(Path(source_path),Path(target_path))
    before=[path_identity(path) for path in paths]
    require(before[0][:2]!=before[1][:2] and not _alias(*paths))
    for path,identity,expected in zip(paths,before,(source_sha,target_sha)):
        require(hmac.compare_digest(fingerprint(path,identity),expected))
    incoming,existing=[inventory(path) for path in paths]
    counts={'new':0,'identical':0,'conflicting':0,'malformed':0}
    for mid,record in incoming.items():
        if mid not in existing:counts['new']+=1
        elif record==existing[mid]:counts['identical']+=1
        else:counts['conflicting']+=1
    for path,identity,expected in zip(paths,before,(source_sha,target_sha)):
        require(hmac.compare_digest(fingerprint(path,identity),expected))
    return {**counts,'source_count':len(incoming),'target_count':len(existing),'writes_performed':False,
            'source_origin_verified':False,'live_merge_performed':False}


def main(argv=None):
    parser=draft.QuietParser(description='Read-only offline staged chat reconciliation; no merge.')
    parser.add_argument('--source',required=True);parser.add_argument('--target',required=True)
    parser.add_argument('--source-sha256',required=True);parser.add_argument('--target-sha256',required=True)
    parser.add_argument('--confirm-offline-copies',action='store_true')
    args=parser.parse_args(argv)
    try:
        result=reconcile(args.source,args.target,args.source_sha256,args.target_sha256,confirm=args.confirm_offline_copies)
    except Exception:
        print('Offline chat reconciliation refused',file=sys.stderr);return 2
    print(json.dumps(result,sort_keys=True,separators=(',',':')));return 0


if __name__=='__main__':raise SystemExit(main())
