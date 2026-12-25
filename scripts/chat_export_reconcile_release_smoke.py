"""Standalone synthetic chat reconciliation/union manifest smoke; no merge."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid

MARKER='K-01 offline synthetic chat reconciliation/read-only union: OK'
DRAFT='chatgpt-conversations-private-text-draft-v1'
UNION='chatgpt-offline-chat-union-preflight-v1'
LEFT='16c64d17-9e97-4ad0-8d15-f03de0d446a0'
RIGHT='29c64d17-9e97-4ad0-8d15-f03de0d446a0'
HIDDEN='synthetic-hidden-union-marker-never-output'
USER=['Синтетическая запись для сравнения']
ANSWER=['Синтетический ответ']


def require(ok,label):
    if not ok:raise RuntimeError('Synthetic chat union smoke failed: '+label)


def canonical(value):
    return (json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('utf-8')


def sha(data):return hashlib.sha256(data).hexdigest()


def digest(path):return sha(path.read_bytes())


def fixture(cid,*,changed=False,divergent=False):
    nodes={}
    for name,parent,role,parts,ts in [('root',None,None,None,None),('system','root','system',[HIDDEN],None),
            ('user','system','user',USER,120),('assistant','user','assistant',ANSWER if not changed else ['Изменённый синтетический ответ'],100)]:
        mid=str(uuid.uuid5(uuid.NAMESPACE_URL,cid+'/'+name+('/divergent' if divergent else '')))
        msg=None if role is None else {'id':mid,'author':{'role':role},'content':{'content_type':'text','parts':parts},'create_time':ts}
        nodes[name]={'id':name,'parent':parent,'message':msg}
    return canonical([{'id':cid,'conversation_id':cid,'title':HIDDEN,'current_node':'assistant','mapping':nodes}])


def env(root):
    return {'PATH':os.defpath,'HOME':str(root),'TMPDIR':str(root),'LANG':'C.UTF-8',
            'PYTHONDONTWRITEBYTECODE':'1','PYTHONUNBUFFERED':'1',
            'MEMORY_DB_PATH':str(root/'ordinary.db'),'MEMORY_LEGACY_JSON_PATH':str(root/'legacy.json'),
            'AGENT_DB_PATH':str(root/'agent.db'),'SESSION_DB_PATH':str(root/'session.db'),
            'AI_REMOTE_DURABLE_BUDGET_PATH':str(root/'budget.db'),
            'AGENT_PLAN_RUNTIME_PATH':str(root/'runtime.db'),
            'AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH':str(root/'runtime-memory.db')}


RUN=r'''
import os,runpy,socket,sqlite3,sys
from pathlib import Path
from urllib.parse import urlparse,unquote
root=Path(os.environ['HOME']).resolve()
protected={Path(os.environ[k]).resolve() for k in ('MEMORY_DB_PATH','MEMORY_LEGACY_JSON_PATH','AGENT_DB_PATH',
    'SESSION_DB_PATH','AI_REMOTE_DURABLE_BUDGET_PATH','AGENT_PLAN_RUNTIME_PATH','AGENT_PLAN_RUNTIME_MEMORY_COPY_PATH')}
original=sqlite3.connect
def forbidden(*args,**kwargs):os._exit(79)
socket.socket.connect=socket.socket.connect_ex=socket.create_connection=forbidden
module=sys.argv[1]
def guarded(db,*args,**kwargs):
    name=os.fspath(db)
    if name.startswith('file:'):
        parsed=urlparse(name)
        if parsed.netloc:os._exit(79)
        name=unquote(parsed.path)
    p=Path(name).resolve()
    if not p.is_relative_to(root) or p in protected or any(str(p)==str(x)+suffix for x in protected
            for suffix in ('-wal','-shm','-journal')):os._exit(79)
    # Comparison commands must actually use an immutable read-only URI.
    if module in ('memory.chat_export_reconcile','memory.chat_export_union'):
        if not os.fspath(db).endswith('?mode=ro&immutable=1') or kwargs.get('uri') is not True:os._exit(79)
    return original(db,*args,**kwargs)
sqlite3.connect=guarded
sys.argv=[module,*sys.argv[2:]]
runpy.run_module(module,run_name='__main__')
'''


def run(root,module,args,data=b'',expected=0,error=b''):
    result=subprocess.run([sys.executable,'-c',RUN,'memory.'+module,*args],input=data,env=env(root),
                          capture_output=True,timeout=20)
    require(result.returncode==expected and result.stderr==error,'isolated CLI outcome')
    require(len(result.stdout)<=8*1024*1024 and HIDDEN.encode() not in result.stdout,'bounded hidden-free output')
    if expected:require(result.stdout==b'','no partial stdout on refusal')
    return result.stdout


def stage(root,name,cid,**variant):
    data=fixture(cid,**variant);input_sha=sha(data)
    selection_sha=sha(canonical({'profile':DRAFT,'input_sha256':input_sha,'selected_conversation_ids':[cid]}))
    args=['--profile',DRAFT,'--select',cid]
    review=json.loads(run(root,'chat_export_draft',args+['--review'],data))
    require(review['selection_sha256']==selection_sha and review['input_sha256']==input_sha,'independent draft review')
    private=run(root,'chat_export_draft',args+['--emit-private-draft','--expected-digest',selection_sha,'--confirm-plaintext'],data)
    draft_sha=sha(private);target=root/name
    receipt=json.loads(run(root,'chat_export_stage',['--expected-draft-sha256',draft_sha,'--stage-new',str(target),'--confirm-isolated-stage'],private))
    require(receipt['message_count']==2 and receipt['staged_new_file'] is True and receipt['live_merge_performed'] is False,'exact isolated stage')
    # Independent row digest binding from explicitly emitted synthetic draft,
    # not from reconciliation implementation nor by reading private databases.
    records={}
    for conv in json.loads(private)['conversations']:
        for item in conv['messages']:
            mid=item['source_message_id'];metadata={'source_conversation_id':cid,'source_message_id':mid,
                'source_input_sha256':input_sha,'source_selection_sha256':selection_sha,'reviewed_draft_sha256':draft_sha}
            content={'role':item['role'],'source_created_at_utc':item['created_at_utc'],'sequence':item['sequence'],'text_parts':item['text_parts']}
            records[mid]=(cid,sha(canonical({'content':content,'provenance':metadata})))
    require(len(records)==2,'independent record provenance')
    return target,records


def reconcile(root,left,right,expected_counts):
    args=['--source',str(left),'--target',str(right),'--source-sha256',digest(left),'--target-sha256',digest(right),'--confirm-offline-copies']
    result=json.loads(run(root,'chat_export_reconcile',args))
    require(result=={**expected_counts,'malformed':0,'source_count':2,'target_count':2,
                     'writes_performed':False,'source_origin_verified':False,'live_merge_performed':False},'exact reconciliation counts')
    return args


def union_args(left,right):
    return ['--left',str(left),'--right',str(right),'--left-sha256',digest(left),'--right-sha256',digest(right),'--confirm-offline-union-preflight']


def union(root,left,right,records,*,identical):
    binding={'profile':UNION,'reviewed_copy_sha256':sorted([digest(left),digest(right)]),
             'records':[{'source_message_id':mid,'source_conversation_id':cid,'exact_record_sha256':d}
                        for mid,(cid,d) in sorted(records.items())]}
    expected={'profile':UNION,'left_count':2,'right_count':2,'left_only':2-identical,'right_only':2-identical,
              'identical':identical,'union_count':4-identical,'conflicting':0,'union_manifest_sha256':sha(canonical(binding)),
              'materialization_supported':False,'requires_multi_draft_schema':identical!=2,'writes_performed':False,
              'source_origin_verified':False,'live_merge_performed':False}
    raw=run(root,'chat_export_union',union_args(left,right))
    require(json.loads(raw)==expected and str(root).encode() not in raw and LEFT.encode() not in raw,'exact count-only manifest binding')
    return expected['union_manifest_sha256']


def snapshot(root):return {p.name:digest(p) for p in root.iterdir()}


def smoke():
    with tempfile.TemporaryDirectory(prefix='k01-chat-union-smoke-',dir='/tmp') as tmp:
        root=Path(tmp);sentinel=root/'ordinary.db';sentinel.write_bytes(b'synthetic ordinary store sentinel')
        left,lr=stage(root,'left.db',LEFT);right,rr=stage(root,'right.db',RIGHT)
        changed,_=stage(root,'changed.db',LEFT,changed=True)
        divergent,_=stage(root,'divergent.db',LEFT,divergent=True)
        clone=root/'clone.db';shutil.copyfile(left,clone);clone.chmod(0o600)
        before=snapshot(root)
        args=reconcile(root,left,clone,{'new':0,'identical':2,'conflicting':0})
        reconcile(root,left,right,{'new':2,'identical':0,'conflicting':0})
        reconcile(root,left,changed,{'new':0,'identical':0,'conflicting':2})
        union(root,left,clone,lr,identical=2)
        a=union(root,left,right,{**lr,**rr},identical=0);b=union(root,right,left,{**rr,**lr},identical=0)
        require(a==b,'order independent union hash')
        refused=b'Offline chat union preflight refused\n';rejected=b'Offline chat reconciliation refused\n'
        run(root,'chat_export_union',union_args(left,changed),expected=2,error=refused)
        run(root,'chat_export_union',union_args(left,divergent),expected=2,error=refused)
        run(root,'chat_export_union',union_args(left,right)[:-1],expected=2,error=refused)
        run(root,'chat_export_union',union_args(left,sentinel),expected=2,error=refused)
        run(root,'chat_export_union',union_args(left,right)+['--out',str(root/'not-created.db')],expected=2,error=b'Private transfer draft refused\n')
        bad=args.copy();bad[bad.index('--source-sha256')+1]='0'*64
        run(root,'chat_export_reconcile',bad,expected=2,error=rejected)
        alias=root/'alias.db';alias.hardlink_to(right)
        run(root,'chat_export_union',union_args(left,alias),expected=2,error=refused);alias.unlink()
        require(snapshot(root)==before,'all staged fingerprints and ordinary sentinel unchanged; no output file')
    print(MARKER)


if __name__=='__main__':
    if sys.argv[1:]!=['--synthetic-only']:
        raise SystemExit('Synthetic-only smoke required')
    smoke()
