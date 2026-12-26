"""Synthetic private transfer bytes; no actual private history or DB writes."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch
from memory import chat_export_draft as draft
from memory import chat_export_preview as source
from test_chat_export_preview import fixture, ID, OTHER, PRIVATE, raw, ROOT


def text_fixture(cid=ID):
    value=fixture(cid)
    for nid,node in value['mapping'].items():
        if node['message'] is not None:
            node['message']['id']=str(uuid.uuid5(uuid.NAMESPACE_URL,cid+'/'+nid))
    value['mapping']['u']['message']['content']['parts']=['Привет','synthetic\nline']
    value['mapping']['a']['message']['content']['parts']=['Ответ']
    value['mapping']['next']['message']['content']['parts']=['Финал']
    return value


class PrivateDraftTests(unittest.TestCase):
    def test_review_omits_text_and_emission_preserves_order_ids_and_parts(self):
        data=raw(text_fixture(OTHER),text_fixture())
        selection=[OTHER,ID]
        report=draft.review(data,selection)
        self.assertNotIn('Привет',str(report));self.assertNotIn(PRIVATE,str(report))
        self.assertEqual(report['input_sha256'],hashlib.sha256(data).hexdigest())
        exact={'profile':draft.PROFILE,'input_sha256':hashlib.sha256(data).hexdigest(),
               'selected_conversation_ids':[ID,OTHER]}
        independently=hashlib.sha256((json.dumps(exact,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest()
        self.assertEqual(report['selection_sha256'],independently)
        output=draft.emit_private_draft(data,selection,independently,confirm_plaintext=True)
        self.assertEqual(output,draft.emit_private_draft(data,[ID,OTHER],independently,confirm_plaintext=True))
        self.assertEqual(output,draft.canonical(json.loads(output)))
        self.assertNotIn(PRIVATE.encode(),output)
        for conv in json.loads(output)['conversations']:
            cid=conv['source_conversation_id'];messages=conv['messages']
            self.assertEqual([m['source_message_id'] for m in messages],[text_fixture(cid)['mapping'][nid]['message']['id'] for nid in ('u','a','next')])
            self.assertEqual([m['text_parts'] for m in messages],[['Привет','synthetic\nline'],['Ответ'],['Финал']])
            self.assertEqual([m['role'] for m in messages],['user','assistant','user'])
            self.assertGreater(messages[0]['created_at_utc'],messages[1]['created_at_utc'])

    def test_changed_bytes_selection_digest_confirmation_and_duplicates(self):
        data=raw(text_fixture(),text_fixture(OTHER));digest=draft.review(data,[ID])['selection_sha256']
        for changed,ids,hashvalue,allow in ((data+b' ',[ID],digest,True),(data,[OTHER],digest,True),
                                            (data,[ID],'0'*64,True),(data,[ID],digest,False),
                                            (data,[ID,ID],digest,True),(data,[ID],None,True)):
            with self.assertRaises(source.PreviewError):draft.emit_private_draft(changed,ids,hashvalue,confirm_plaintext=allow)
        changed=text_fixture();changed['mapping']['a']['message']['id']=changed['mapping']['u']['message']['id']
        with self.assertRaises(source.PreviewError):draft.review(raw(changed),[ID])
        changed=text_fixture();del changed['mapping']['a']['message']['id']
        with self.assertRaises(source.PreviewError):draft.review(raw(changed),[ID])
        changed=text_fixture();changed['mapping']['next']['message']['content']['content_type']='multimodal_text'
        with self.assertRaises(source.PreviewError):draft.review(raw(changed),[ID])
        with patch.object(draft,'MAX_DRAFT_BYTES',64),self.assertRaises(source.PreviewError):draft.review(data,[ID])

    def test_actual_cli_review_and_explicit_bytes_no_files_or_partial_on_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);sentinel=root/'sentinel.db';sentinel.write_bytes(b'host sentinel')
            env={**os.environ,'HOME':str(root),'MEMORY_DB_PATH':str(sentinel),'AI_API_KEY':PRIVATE,
                 'HTTPS_PROXY':'http://synthetic.invalid:1','PYTHONDONTWRITEBYTECODE':'1'}
            command=[sys.executable,'-m','memory.chat_export_draft','--profile',draft.PROFILE,'--select',ID]
            data=raw(text_fixture())
            def run(args,data=data):
                return subprocess.run(command+args,input=data,env=env,cwd=ROOT,capture_output=True,timeout=10)
            report=run(['--review']);self.assertEqual(report.returncode,0);self.assertEqual(report.stderr,b'')
            self.assertNotIn('Привет'.encode(),report.stdout)
            digest=json.loads(report.stdout)['selection_sha256']
            args=['--emit-private-draft','--expected-digest',digest,'--confirm-plaintext']
            emitted=run(args);self.assertEqual(emitted.returncode,0);self.assertEqual(emitted.stderr,b'')
            self.assertEqual(emitted.stdout,draft.emit_private_draft(data,[ID],digest,confirm_plaintext=True))
            self.assertNotIn(PRIVATE.encode(),emitted.stdout)
            for opts,changed in ((args,data+b' '),(args[:-1],data),(['--review','--confirm-plaintext'],data),
                                 (['--emit-private-draft','--expected-digest',PRIVATE,'--confirm-plaintext'],data),
                                 (['--review','--unexpected',PRIVATE],data)):
                denied=run(opts,changed);self.assertEqual(denied.returncode,2)
                self.assertEqual(denied.stdout,b'');self.assertEqual(denied.stderr,b'Private transfer draft refused\n')
            self.assertEqual(sentinel.read_bytes(),b'host sentinel');self.assertEqual(set(root.iterdir()),{sentinel})


if __name__=='__main__':unittest.main()
