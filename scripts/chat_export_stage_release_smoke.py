"""Standalone synthetic chat draft stage + recovery smoke; no actual history."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import uuid

MARKER = 'K-01 offline synthetic private chat stage/backup/restore: OK'
PROFILE = 'chatgpt-conversations-private-text-draft-v1'
STAGED = 'chat_export_staged'
CID = '16c64d17-9e97-4ad0-8d15-f03de0d446a0'
HIDDEN = 'synthetic-hidden-stage-marker-never-output'
USER = ['Синтетическая запись', 'Вторая строка']
ASSISTANT = ['Синтетический ответ']


def require(ok,label):
    if not ok:
        raise RuntimeError('Synthetic chat stage smoke failed: '+label)


def canonical(value):
    return (json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('utf-8')


def mid(name):
    return str(uuid.uuid5(uuid.NAMESPACE_URL,CID+'/'+name))


def fixture():
    nodes={}
    for name,parent,role,parts,ts in [('root',None,None,None,None),('system','root','system',[HIDDEN],None),
            ('user','system','user',USER,120),('assistant','user','assistant',ASSISTANT,100)]:
        message=None if role is None else {'id':mid(name),'author':{'role':role},
            'content':{'content_type':'text','parts':parts},'create_time':ts}
        nodes[name]={'id':name,'parent':parent,'message':message}
    return canonical([{'id':CID,'conversation_id':CID,'current_node':'assistant','title':HIDDEN,'mapping':nodes}])


def env(root):
    return {'PATH':os.defpath,'HOME':str(root),'TMPDIR':str(root),'LANG':'C.UTF-8',
            'PYTHONDONTWRITEBYTECODE':'1','PYTHONUNBUFFERED':'1',
            'MEMORY_DB_PATH':str(root/'ordinary.db'),'MEMORY_LEGACY_JSON_PATH':str(root/'legacy.json'),
            'AGENT_DB_PATH':str(root/'agent.db'),'SESSION_DB_PATH':str(root/'session.db'),
            'AI_REMOTE_DURABLE_BUDGET_PATH':str(root/'budget.db'),
            'AGENT_PLAN_RUNTIME_PATH':str(root/'runtime.db'),
            'AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH':str(root/'runtime-memory.db')}


RUN = r'''
import os,runpy,socket,sqlite3,sys
from pathlib import Path
from urllib.parse import urlparse,unquote
root=Path(os.environ['HOME']).resolve()
protected={Path(os.environ[k]).resolve() for k in ('MEMORY_DB_PATH','MEMORY_LEGACY_JSON_PATH','AGENT_DB_PATH',
    'SESSION_DB_PATH','AI_REMOTE_DURABLE_BUDGET_PATH','AGENT_PLAN_RUNTIME_PATH','AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH')}
original=sqlite3.connect
def forbidden(*args,**kwargs):os._exit(79)
socket.socket.connect=socket.socket.connect_ex=socket.create_connection=forbidden
def guarded(db,*args,**kwargs):
    name=os.fspath(db)
    if name.startswith('file:'):
        parsed=urlparse(name)
        if parsed.netloc:os._exit(79)
        name=unquote(parsed.path)
    p=Path(name).resolve()
    if not p.is_relative_to(root) or p in protected or any(str(p)==str(x)+suffix for x in protected
            for suffix in ('-wal','-shm','-journal')):os._exit(79)
    return original(db,*args,**kwargs)
sqlite3.connect=guarded
module=sys.argv[1];sys.argv=[module,*sys.argv[2:]]
if module=='fault':
    from memory import chat_export_stage as stage
    original_add=stage.MemoryStore.add_item
    calls=0
    def injected(self,*args,**kwargs):
        global calls
        calls+=1
        if calls==2:raise RuntimeError('synthetic second record fault')
        return original_add(self,*args,**kwargs)
    stage.MemoryStore.add_item=injected
    raise SystemExit(stage.main(sys.argv[1:]))
runpy.run_module(module,run_name='__main__')
'''


def run(root,module,args,data=b'',expected=0,error=b''):
    result=subprocess.run([sys.executable,'-c',RUN,module,*args],input=data,env=env(root),
                          capture_output=True,timeout=20)
    require(result.returncode==expected and result.stderr==error,'isolated CLI outcome')
    require(len(result.stdout)<=8*1024*1024 and HIDDEN.encode() not in result.stdout,'bounded redacted output')
    if expected:require(result.stdout==b'','no stdout on refusal')
    return result.stdout


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_db(path,input_hash,selection_hash,draft_hash):
    require(path.is_file() and path.stat().st_mode&0o777==0o600 and path.stat().st_nlink==1,'private standalone file')
    require(not any(Path(str(path)+suffix).exists() for suffix in ('-wal','-shm','-journal')),'no sidecars')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        require(db.execute('PRAGMA integrity_check').fetchone()==('ok',),'SQLite integrity')
        require(db.execute('PRAGMA foreign_key_check').fetchall()==[],'foreign keys')
        require(db.execute('PRAGMA journal_mode').fetchone()==('delete',),'standalone mode')
        require(db.execute('PRAGMA user_version').fetchone()==(1,),'staged schema version')
        require(db.execute('SELECT id FROM profiles ORDER BY id').fetchall()==[(STAGED,),('sergio',)],'dedicated profile')
        require(db.execute("SELECT COUNT(*) FROM memory_items WHERE profile_id='sergio'").fetchone()==(0,),'default owner remains empty')
        records=db.execute('SELECT profile_id,item_type,item_key,source_type,source_ref,content_json,metadata_json FROM memory_items').fetchall()
        require(len(records)==2,'exact message count')
        actual={row[4]:row for row in records}
        for seq,name,parts,ts in ((1,'user',USER,'1970-01-01T00:02:00.000000Z'),
                                  (2,'assistant',ASSISTANT,'1970-01-01T00:01:40.000000Z')):
            ref=CID+'/'+mid(name);row=actual.get(ref)
            require(row is not None and row[:5]==(STAGED,'conversation_note',ref,'chat_export_staged_reviewed_draft',ref),'exact provenance')
            require(json.loads(row[5])=={'role':name,'source_created_at_utc':ts,'sequence':seq,'text_parts':parts},'exact staged text and time')
            require(json.loads(row[6])=={'source_conversation_id':CID,'source_message_id':mid(name),
                   'source_input_sha256':input_hash,'source_selection_sha256':selection_hash,
                   'reviewed_draft_sha256':draft_hash},'exact reviewed digest metadata')
        require(db.execute('SELECT COUNT(*) FROM memory_suggestions').fetchone()==(0,),'no suggestions')
    return fingerprint(path)


def recovery_report(raw,action):
    head,separator,body=raw.partition(b'\n')
    require(separator and head==('Memory recovery '+action+': verified').encode(),'verified recovery receipt')
    value=json.loads(body)
    require(value['format_version']==1 and value['legacy_entries'] is None and set(value['files'])=={'memory.sqlite3'},'memory-only recovery')
    require(value['row_counts']['memory_items']==2 and value['row_counts']['profiles']==2,'exact recovery counts')
    return value


def smoke():
    with tempfile.TemporaryDirectory(prefix='k01-chat-stage-smoke-',dir='/tmp') as tmp:
        root=Path(tmp);sentinel=root/'ordinary.db';sentinel.write_bytes(b'synthetic ordinary store sentinel')
        target=root/'stage.db';failed=root/'failed.db'
        data=fixture();input_hash=hashlib.sha256(data).hexdigest()
        intent={'profile':PROFILE,'input_sha256':input_hash,'selected_conversation_ids':[CID]}
        selection_hash=hashlib.sha256(canonical(intent)).hexdigest()
        draft_args=['--profile',PROFILE,'--select',CID]
        reviewed=json.loads(run(root,'memory.chat_export_draft',draft_args+['--review'],data))
        require(reviewed['selection_sha256']==selection_hash and reviewed['input_sha256']==input_hash,'independent input/selection digests')
        private=run(root,'memory.chat_export_draft',draft_args+['--emit-private-draft','--expected-digest',selection_hash,'--confirm-plaintext'],data)
        draft_hash=hashlib.sha256(private).hexdigest()
        args=['--expected-draft-sha256',draft_hash]
        preflight=json.loads(run(root,'memory.chat_export_stage',args+['--preflight'],private))
        require(preflight=={'conversation_count':1,'message_count':2,'draft_sha256':draft_hash,'source_origin_verified':False,
                           'live_merge_performed':False,'staged_new_file':False},'exact metadata preflight')
        require(set(root.iterdir())=={sentinel},'preflight no files')
        error=b'Private chat draft staging refused\n'
        for path in (sentinel,root/'legacy.json',root/'agent.db',root/'session.db',root/'budget.db',root/'runtime.db',root/'runtime-memory.db',root/'agent.db-wal'):
            run(root,'memory.chat_export_stage',args+['--stage-new',str(path),'--confirm-isolated-stage'],private,2,error)
        run(root,'memory.chat_export_stage',args+['--stage-new',str(failed),'--confirm-isolated-stage'],private+b' ',2,error)
        run(root,'memory.chat_export_stage',args+['--stage-new',str(failed)],private,2,error)
        run(root,'fault',args+['--stage-new',str(failed),'--confirm-isolated-stage'],private,2,error)
        require(set(root.iterdir())=={sentinel},'refusal/injected failure leaves no files')
        stage=json.loads(run(root,'memory.chat_export_stage',args+['--stage-new',str(target),'--confirm-isolated-stage'],private))
        require(stage=={**preflight,'staged_new_file':True,'schema_version':1,'live_activation_performed':False},'exact isolated stage receipt')
        original=verify_db(target,input_hash,selection_hash,draft_hash)
        run(root,'memory.chat_export_stage',args+['--stage-new',str(target),'--confirm-isolated-stage'],private,2,error)
        require(fingerprint(target)==original,'no overwrite')
        bundle=root/'bundle';restored=root/'restored'
        report=recovery_report(run(root,'memory.recovery',['backup','--db',str(target),'--out',str(bundle),'--no-legacy']),'backup')
        copy=bundle/'memory.sqlite3';copy_hash=verify_db(copy,input_hash,selection_hash,draft_hash)
        require(report['files']['memory.sqlite3']==copy_hash,'verified backup checksum')
        manifest_hash=fingerprint(bundle/'manifest.json')
        require(recovery_report(run(root,'memory.recovery',['verify','--bundle',str(bundle)]),'verify')==report,'backup independently verified')
        require(recovery_report(run(root,'memory.recovery',['restore','--bundle',str(bundle),'--out',str(restored)]),'restore')==report,'restored manifest matches')
        require(verify_db(restored/'memory.sqlite3',input_hash,selection_hash,draft_hash)==copy_hash and
                fingerprint(restored/'manifest.json')==manifest_hash,'restored exact bytes and scope')
        require(fingerprint(target)==original and fingerprint(copy)==copy_hash and fingerprint(bundle/'manifest.json')==manifest_hash,'original and backup unchanged')
        require(sentinel.read_bytes()==b'synthetic ordinary store sentinel' and set(root.iterdir())=={sentinel,target,bundle,restored},'no other store/file created')
    print(MARKER)


if __name__=='__main__':
    if sys.argv[1:]!=['--synthetic-only']:
        raise SystemExit('Synthetic-only smoke required')
    smoke()
