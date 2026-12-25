"""Synthetic offline export preview/draft smoke; stdin compatible, no import."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

MARKER = 'K-01 offline synthetic conversation preview/private text draft: OK'
PREVIEW = 'chatgpt-conversations-tree-preview-v1'
DRAFT = 'chatgpt-conversations-private-text-draft-v1'
ID = '16c64d17-9e97-4ad0-8d15-f03de0d446a0'
OTHER = '29c64d17-9e97-4ad0-8d15-f03de0d446a0'
PRIVATE = 'synthetic-hidden-private-marker-never-output'
USER = ['Привет, синтетическая проверка', 'Вторая строка\n']
ASSISTANT = ['Ответ — только тест']


def require(ok, label):
    if not ok:
        raise RuntimeError('Synthetic chat export smoke failed: ' + label)


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode('utf-8')


def message_uuid(cid, nid):
    return str(uuid.uuid5(uuid.NAMESPACE_URL,cid+'/'+nid))


def fixture(cid):
    mapping = {}
    def add(nid, parent, role=None, parts=None, ts=None, **extra):
        message = None if role is None else {'id':message_uuid(cid,nid),'author':{'role':role,'name':PRIVATE},
                    'content':{'content_type':'text','parts':parts or [PRIVATE]},'create_time':ts,**extra}
        mapping[nid] = {'id':nid,'parent':parent,'message':message}
    add('root',None)
    add('system','root','system')
    add('user','system','user',USER,120)
    add('hidden','user','user',metadata={'is_visually_hidden_from_conversation':True})
    add('analysis','hidden','assistant',channel='analysis')
    add('tool','analysis','tool')
    add('recipient','tool','assistant',recipient='private_tool')
    add('assistant','recipient','assistant',ASSISTANT,100,channel='final')
    add('other_branch','user','assistant',channel='final')
    return {'id':cid,'conversation_id':cid,'title':PRIVATE,'mapping':mapping,'current_node':'assistant'}


def environment(root):
    return {'PATH':os.defpath,'HOME':str(root),'TMPDIR':str(root),'LANG':'C.UTF-8',
            'PYTHONDONTWRITEBYTECODE':'1','PYTHONUNBUFFERED':'1',
            'MEMORY_DB_PATH':str(root/'sentinel.db'),'MEMORY_LEGACY_JSON_PATH':str(root/'not-created.json'),
            'AGENT_DB_PATH':str(root/'not-created-agent.db'),'SESSION_DB_PATH':str(root/'not-created-session.db')}


RUN = r'''
import os, runpy, socket, sqlite3, sys
# These modules should never create a database connection or a socket. Exit
# immediately even if an accidental call would otherwise catch an exception.
def forbidden(*args, **kwargs): os._exit(79)
socket.socket = socket.create_connection = forbidden
sqlite3.connect = forbidden
module = sys.argv[1]
sys.argv = [module, *sys.argv[2:]]
runpy.run_module(module, run_name='__main__')
'''


def run(root, module, args, data, expected=0, error=b''):
    result = subprocess.run([sys.executable,'-c',RUN,'memory.'+module,*args],input=data,
                            env=environment(root),capture_output=True,timeout=10)
    require(result.returncode == expected and result.stderr == error, 'bounded CLI outcome without DB/socket use')
    require(len(result.stdout) <= 8*1024*1024, 'bounded stdout')
    if expected:
        require(result.stdout == b'', 'no partial output on refusal')
    require(PRIVATE.encode() not in result.stdout, 'hidden content omitted')
    return result.stdout


def smoke():
    # Ignore inherited TMPDIR and private locations; no fixture is written to a
    # repository or real store. The sentinel must remain byte-identical.
    with tempfile.TemporaryDirectory(prefix='k01-chat-export-smoke-',dir='/tmp') as tmp:
        root=Path(tmp); sentinel=root/'sentinel.db'; sentinel.write_bytes(b'synthetic sentinel, not SQLite')
        data=canonical([fixture(OTHER),fixture(ID)])
        selection=['--select',OTHER,'--select',ID]
        preview_args=['--profile',PREVIEW]
        draft_args=['--profile',DRAFT,*selection]
        inventory=json.loads(run(root,'chat_export_preview',preview_args+['--inventory'],data))
        require(inventory=={'profile':PREVIEW,'mode':'inventory','conversation_count':2,
                            'conversation_ids':[ID,OTHER],'writes_performed':False},'exact metadata inventory')
        expected_messages=[{'sequence':1,'role':'user','created_at_utc':'1970-01-01T00:02:00.000000Z'},
                           {'sequence':2,'role':'assistant','created_at_utc':'1970-01-01T00:01:40.000000Z'}]
        selected=json.loads(run(root,'chat_export_preview',preview_args+selection,data))
        require(selected=={'profile':PREVIEW,'mode':'selected_metadata','writes_performed':False,
                  'conversations':[{'conversation_id':cid,'visible_message_count':2,'messages':expected_messages}
                                   for cid in (ID,OTHER)]},'metadata follows public current path')
        # Independently derive exact integrity binding, not via implementation.
        input_hash=hashlib.sha256(data).hexdigest()
        intent={'profile':DRAFT,'input_sha256':input_hash,'selected_conversation_ids':[ID,OTHER]}
        digest=hashlib.sha256(canonical(intent)).hexdigest()
        reviewed=json.loads(run(root,'chat_export_draft',draft_args+['--review'],data))
        require(reviewed=={'profile':DRAFT,'mode':'review_metadata_only','selection_sha256':digest,
                'input_sha256':input_hash,'selected_conversation_ids':[ID,OTHER],'writes_performed':False,
                'conversations':[{'source_conversation_id':cid,'visible_message_count':2,'messages':expected_messages}
                                 for cid in (ID,OTHER)]},'exact digest review without text')
        emit_args=['--emit-private-draft','--expected-digest',digest,'--confirm-plaintext']
        emitted=run(root,'chat_export_draft',draft_args+emit_args,data)
        expected={'profile':DRAFT,'input_sha256':input_hash,'selection_sha256':digest,
                  'privacy':'private_plaintext','source_kind':'chatgpt_export_shaped_fixture','writes_performed':False,
                  'conversations':[{'source_conversation_id':cid,'messages':[
                      {**expected_messages[0],'source_message_id':message_uuid(cid,'user'),'text_parts':USER},
                      {**expected_messages[1],'source_message_id':message_uuid(cid,'assistant'),'text_parts':ASSISTANT}]}
                      for cid in (ID,OTHER)]}
        require(emitted==canonical(expected),'canonical exact text and provenance bytes')
        require(emitted==run(root,'chat_export_draft',['--profile',DRAFT,'--select',ID,'--select',OTHER]+emit_args,data),
                'selection order does not alter artifact')
        error=b'Private transfer draft refused\n'
        run(root,'chat_export_draft',draft_args+emit_args,data+b' ',2,error)
        run(root,'chat_export_draft',draft_args+emit_args[:-1],data,2,error)
        run(root,'chat_export_draft',['--profile',DRAFT,'--select',ID]+emit_args,data,2,error)
        changed=fixture(ID);changed['mapping']['assistant']['message']['content']['content_type']='multimodal_text'
        run(root,'chat_export_draft',['--profile',DRAFT,'--select',ID,'--review'],canonical([changed]),2,error)
        changed=fixture(ID);changed['mapping']['assistant']['message']['id']=message_uuid(ID,'user')
        run(root,'chat_export_draft',['--profile',DRAFT,'--select',ID,'--review'],canonical([changed]),2,error)
        run(root,'chat_export_preview',preview_args+['--inventory'],canonical([fixture(ID),fixture(ID)]),
            2,b'Conversation export preview refused\n')
        require(set(root.iterdir())=={sentinel} and sentinel.read_bytes()==b'synthetic sentinel, not SQLite',
                'no files created or touched')
    print(MARKER)


if __name__=='__main__':
    if sys.argv[1:] != ['--synthetic-only']:
        raise SystemExit('Synthetic-only smoke required')
    smoke()
