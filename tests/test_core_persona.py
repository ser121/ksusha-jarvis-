"""Synthetic CORE style configuration; actual local HTTP, no external model calls."""
import json
from pathlib import Path
import tempfile
import threading
from http.server import ThreadingHTTPServer
from unittest import TestCase
from unittest.mock import patch

from backend import config, core_budget, core_limits, main, providers
from memory.sqlite_store import MemoryStore
from test_http_integration import FakeModelHandler, env_for, local_api, request

PROFILE = '{"schema_version":1,"tone":"warm","detail":"brief","grammar":"feminine"}'
DEFAULT = ("Ты Ксюша K-01, персональный искусственный интеллектуальный помощник. "
           "Общайся на русском языке, если пользователь не попросил другой язык. "
           "Отвечай естественно, понятно и по существу. Не выдумывай факты.")
PROMPT = (DEFAULT + " Используй доброжелательный, спокойный тон. "
          "Предпочитай краткие ответы, сохраняя необходимые условия и факты. "
          "При рассказе о себе используй женский род в русском языке.")
PROFILE_V2 = '{"schema_version":2,"tone":"warm","detail":"brief","grammar":"feminine","expression":"playful"}'
V2_GUARD = ("Этот стиль касается только формы ответа, а не содержания задачи, фактов, "
            "безопасности, разрешений или согласия. "
            "В рабочих, технических и серьёзных задачах отвечай кратко, профессионально и точно, "
            "с необходимыми деталями, без флирта и отвлекающих шуток. "
            "Если собеседник просит прекратить шутки или кокетство, немедленно перейди на нейтральный тон. "
            "Не выдавай эмоциональные выражения за собственные реальные чувства, "
            "не заявляй о привязанности, ревности, исключительных отношениях или праве на близость. "
            "Не дави, не вызывай чувство вины, не наказывай молчанием и не задерживай работу из-за выбранного стиля.")
PLAYFUL = ("В явно неформальной беседе допустимы выразительные шутки, кокетство, несексуальный флирт, "
           "игровое несогласие и театральное «обиделась», только если это уместно, "
           "понятно как шутка и приветствуется собеседником.")
PROMPT_V2 = PROMPT + " " + PLAYFUL + " " + V2_GUARD
PRIVATE = 'synthetic-private-persona-marker-never-forwarded'


class PersonaTests(TestCase):
    def test_exact_default_and_deterministic_portable_labels(self):
        self.assertEqual(config.persona_prompt(''), DEFAULT)
        self.assertEqual(config.persona_prompt('{"grammar":"neutral","detail":"balanced","tone":"natural","schema_version":1}'), DEFAULT)
        self.assertEqual(config.persona_prompt(PROFILE), PROMPT)
        self.assertEqual(config.persona_prompt(json.dumps(json.loads(PROFILE),sort_keys=True)), PROMPT)
        formal=config.persona_prompt('{"schema_version":1,"tone":"formal","detail":"detailed","grammar":"neutral"}')
        self.assertIn('сдержанный деловой тон',formal)
        self.assertIn('объясняй важные детали последовательно',formal)
        self.assertTrue(formal.startswith(DEFAULT))

    def test_optional_v2_expression_is_fixed_and_work_guard_is_always_last(self):
        self.assertEqual(config.persona_prompt(PROFILE_V2), PROMPT_V2)
        self.assertEqual(config.persona_prompt(json.dumps(json.loads(PROFILE_V2),sort_keys=True)), PROMPT_V2)
        base=json.loads(PROFILE_V2)
        for expression, fragment in (
            ("plain", ""), ("light_humor", "лёгкие шутки и самоирония"),
            ("direct", "прямо и разговорно"), ("playful", "игровое несогласие и театральное «обиделась»"),
        ):
            with self.subTest(expression=expression):
                text=config.persona_prompt(json.dumps({**base,"expression":expression}))
                self.assertTrue(text.startswith(PROMPT+" "))
                self.assertTrue(text.endswith(V2_GUARD))
                if fragment:self.assertIn(fragment,text)
                else:self.assertEqual(text,PROMPT+" "+V2_GUARD)

    def test_strict_invalid_and_unknown_fields_never_echo_content(self):
        for raw in (' ', '[]', '{}', PROFILE+'x', PROFILE.replace('1','true',1),
                    PROFILE.replace('1','2',1), PROFILE.replace('"warm"','"'+PRIVATE+'"'),
                    PROFILE.replace('"warm"','[]'), PROFILE.replace('"warm"','"\\ud800"'),
                    PROFILE.replace('"warm"','NaN'), PROFILE[:-1]+',"tone":"formal"}',
                    PROFILE[:-1]+',"prompt":"'+PRIVATE+'"}', PROFILE[:-1]+',"path":"/tmp/'+PRIVATE+'"}',
                    PROFILE[:-1]+',"memory":true}', PROFILE+' '*513,
                    PROFILE_V2.replace('"playful"','"'+PRIVATE+'"'),
                    PROFILE_V2.replace('"playful"','true'),
                    PROFILE_V2.replace('"playful"','{}'),
                    PROFILE_V2.replace('"playful"','"\\ud800"'),
                    PROFILE_V2[:-1]+',"expression":"plain"}',
                    PROFILE_V2[:-1]+',"emotion_history":true}',
                    PROFILE_V2.replace('"schema_version":2','"schema_version":1'),
                    PROFILE_V2+' '*513):
            with self.subTest(raw=raw),self.assertRaises(config.PersonaConfigurationError) as caught:
                config.persona_prompt(raw)
            self.assertEqual(str(caught.exception),'Invalid CORE personality profile')
            self.assertNotIn(PRIVATE,str(caught.exception))
        with patch.object(config,'AI_PERSONA_PROFILE','{"prompt":"'+PRIVATE+'"}'), \
             patch.object(config,'create_chat_provider') as make:
            self.assertFalse(config.ai_is_configured());make.assert_not_called()
        with patch.object(config,'AI_PERSONA_PROFILE','{"prompt":"'+PRIVATE+'"}'), \
             patch.object(main,'ai_is_configured',return_value=True), \
             patch.object(main,'create_chat_provider') as make, patch.object(main,'get_memory_store') as memory:
            with self.assertRaises(main.HTTPException) as caught: main.chat(main.ChatRequest(message='fixture'))
            self.assertEqual(caught.exception.status_code,503);self.assertNotIn(PRIVATE,str(caught.exception.detail))
            make.assert_not_called();memory.assert_not_called()

    def test_identical_fixed_system_message_reaches_real_adapter_payloads_no_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=MemoryStore(Path(tmp)/'synthetic-memory.db')
            store.add_item('sergio','fact','fixture',PRIVATE)
            # Use named production adapter classes with transport mocked at the
            # last step. No sockets/credentials/paid model or durable data.
            for provider_mode,url,model,payg,generic in (
                ('openai_compatible','https://fixture.invalid/v1','fixture-model',False,True),
                ('yandex_subscription','','gpt://fixture-folder/fixture-model',False,False),
                ('yandex_payg','','gpt://fixture-folder/fixture-model',True,False)):
                settings={'AI_PROVIDER':provider_mode,'AI_BASE_URL':url,'AI_MODEL':model,
                          'AI_API_KEY':'synthetic-key','AI_YANDEX_IAM_TOKEN':'synthetic-iam',
                          'AI_YANDEX_FOLDER_ID':'fixture-folder','AI_YANDEX_ALLOW_PAYG':payg,
                          'AI_YANDEX_FORWARD_MEMORY':False,'AI_OPENAI_ALLOW_REMOTE':generic,
                          'AI_OPENAI_ALLOW_PAYG':generic,'AI_OPENAI_FORWARD_MEMORY':False}
                for selected,prompt in ((PROFILE,PROMPT),(PROFILE_V2,PROMPT_V2)):
                    limiter=core_limits.RemoteAttemptLimiter(attempts=1,window_seconds=60,concurrency=1)
                    with self.subTest(mode=provider_mode,version=json.loads(selected)["schema_version"]), patch.multiple(config,**settings,AI_PERSONA_PROFILE=selected), \
                         patch.multiple(main,**settings,_memory_store=store), \
                         patch.object(core_limits,'REMOTE_LIMITER',limiter),patch.object(core_budget,'configured_budget',return_value=None), \
                         patch.object(providers.OpenAICompatibleProvider,'_send',autospec=True,return_value='synthetic answer') as send:
                        result=main.chat(main.ChatRequest(message='fixture'))
                        self.assertEqual(result['answer'],'synthetic answer');self.assertEqual(send.call_count,1)
                        request_body=json.loads(send.call_args.args[1].data)
                        self.assertEqual(request_body['messages'],[{'role':'system','content':prompt},{'role':'user','content':'fixture'}])
                        self.assertNotIn(PRIVATE,str(request_body))
                        self.assertEqual(request_body['max_tokens'],512)
                        self.assertEqual(limiter.observation()['attempts_remaining'],0)

    def test_actual_loopback_http_auth_default_and_invalid_no_transport(self):
        model=ThreadingHTTPServer(('127.0.0.1',0),FakeModelHandler)
        model.payloads=[];model.reply=(200,{'choices':[{'message':{'content':'synthetic model answer'}}]})
        thread=threading.Thread(target=model.serve_forever,daemon=True);thread.start()
        self.addCleanup(model.server_close);self.addCleanup(thread.join,5);self.addCleanup(model.shutdown)
        settings={'AI_API_KEY':'synthetic-key','AI_BASE_URL':f'http://127.0.0.1:{model.server_port}/v1','AI_MODEL':'fixture-model'}
        for selected,expected in (('',DEFAULT),(PROFILE,PROMPT),(PROFILE_V2,PROMPT_V2),(PROFILE_V2.replace('playful',PRIVATE),None),('{"prompt":"'+PRIVATE+'"}',None)):
            with self.subTest(selected=selected),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);model.payloads.clear()
                with local_api(env_for(root,**settings,AI_PERSONA_PROFILE=selected)) as port:
                    code,headers,_=request(port,'/chat',method='POST',body={'message':'fixture'},auth=False)
                    self.assertEqual((code,headers['Cache-Control']),(401,'no-store'))
                    self.assertEqual(model.payloads,[])
                    code,_,health=request(port,'/health',auth=False)
                    self.assertEqual(code,200);self.assertEqual(health['ai_configured'],expected is not None)
                    code,headers,ready=request(port,'/core/readiness')
                    self.assertEqual((code,headers['Cache-Control']),(200,'no-store'))
                    self.assertEqual(ready['provider_configured'],expected is not None)
                    self.assertNotIn(PRIVATE,str(ready));self.assertNotIn('warm',str(ready))
                    code,headers,result=request(port,'/chat',method='POST',body={'message':'fixture'})
                    self.assertEqual(headers['Cache-Control'],'no-store')
                    if expected is None:
                        self.assertEqual(code,503);self.assertNotIn(PRIVATE,str(result));self.assertEqual(model.payloads,[])
                        self.assertFalse((root/'memory.sqlite3').exists())
                    else:
                        self.assertEqual(code,200);self.assertEqual(len(model.payloads),1)
                        self.assertEqual(model.payloads[0]['messages'][0],{'role':'system','content':expected})

    def test_explicit_neutral_downgrade_and_owner_memory_review_loopback(self):
        expected = DEFAULT + ' ' + config._PERSONA_DETAIL['brief'] + ' ' + config._PERSONA_GRAMMAR['feminine'] + ' ' + V2_GUARD + ' ' + config._PERSONA_NEUTRAL
        self.assertEqual(config.persona_prompt(PROFILE_V2, neutral=True), expected)
        self.assertNotIn(PLAYFUL, expected)
        self.assertEqual(config.persona_prompt(PROFILE_V2), PROMPT_V2)
        self.assertIn(config._PERSONA_NEUTRAL, config.persona_prompt('', neutral=True))
        with self.assertRaises(config.PersonaConfigurationError): config.persona_prompt('{"prompt":"unexpected"}', neutral=True)
        model=ThreadingHTTPServer(('127.0.0.1',0),FakeModelHandler)
        model.payloads=[];model.reply=(200,{'choices':[{'message':{'content':'synthetic answer'}}]})
        thread=threading.Thread(target=model.serve_forever,daemon=True);thread.start()
        self.addCleanup(model.server_close);self.addCleanup(thread.join,5);self.addCleanup(model.shutdown)
        settings={'AI_API_KEY':'synthetic-key','AI_BASE_URL':f'http://127.0.0.1:{model.server_port}/v1','AI_MODEL':'fixture-model','AI_PERSONA_PROFILE':PROFILE_V2}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with local_api(env_for(root,**settings)) as port:
                base='/v2/memory/suggestions'; note={'item_type':'preference','title':'Fixture preference','content':PRIVATE,'source_type':'user_manual'}
                self.assertEqual(request(port,base,method='POST',body=note,auth=False)[0],401)
                code,_,data=request(port,base,method='POST',body=note); self.assertEqual(code,200)
                decision=base+'/'+data['id']+'/decision'
                items=request(port,base+'/review')[2]['items']; self.assertEqual(items[0]['source_type'],'user_manual')
                self.assertEqual(items[0]['content'],PRIVATE);self.assertEqual(request(port,'/v2/memory')[2],[])
                self.assertEqual(request(port,'/chat',method='POST',body={'message':'fixture','presentation_mode':'neutral'},auth=False)[0],401)
                for invalid in ('playful',PRIVATE,True,None):
                    code,_,result=request(port,'/chat',method='POST',body={'message':'fixture','presentation_mode':invalid});self.assertEqual(code,422);self.assertNotIn(PRIVATE,str(result))
                self.assertEqual(model.payloads,[])
                self.assertEqual(request(port,'/chat',method='POST',body={'message':'fixture','presentation_mode':'neutral'})[0],200)
                self.assertEqual(model.payloads[-1]['messages'][0]['content'],expected);self.assertNotIn(PRIVATE,str(model.payloads[-1]))
                self.assertEqual(request(port,decision,method='POST',body={'approve':True},auth=False)[0],401)
                self.assertEqual(request(port,decision,method='POST',body={'approve':True})[0],200)
                self.assertEqual(request(port,'/chat',method='POST',body={'message':'fixture','presentation_mode':'neutral'})[0],200)
                self.assertEqual(model.payloads[-1]['messages'][0]['content'],expected);self.assertIn(PRIVATE,str(model.payloads[-1]))
                self.assertEqual(request(port,'/chat',method='POST',body={'message':'fixture'})[0],200)
                self.assertEqual(model.payloads[-1]['messages'][0]['content'],PROMPT_V2)
                self.assertEqual(len(request(port,'/v2/memory')[2]),1)

    def test_owner_only_persona_observation_fixed_labels_no_model_call(self):
        model=ThreadingHTTPServer(('127.0.0.1',0),FakeModelHandler);model.payloads=[]
        model.reply=(200,{'choices':[{'message':{'content':'synthetic'}}]})
        thread=threading.Thread(target=model.serve_forever,daemon=True);thread.start()
        self.addCleanup(model.server_close);self.addCleanup(thread.join,5);self.addCleanup(model.shutdown)
        default={'status':'default','schema_version':0,'tone':'natural','detail':'balanced','grammar':'neutral','expression':'plain'}
        configured1={'status':'configured','schema_version':1,'tone':'warm','detail':'brief','grammar':'feminine','expression':'plain'}
        configured2={**configured1,'schema_version':2,'expression':'playful'}
        invalid={k:(None if k!='status' else 'invalid') for k in default}
        settings={'AI_API_KEY':'synthetic-key','AI_BASE_URL':f'http://127.0.0.1:{model.server_port}/v1','AI_MODEL':'fixture-model'}
        for raw,expected in (('',default),(PROFILE,configured1),(PROFILE_V2,configured2),('{"prompt":"'+PRIVATE+'"}',invalid)):
            with self.subTest(raw=raw),tempfile.TemporaryDirectory() as tmp:
                with patch.object(config,'AI_PERSONA_PROFILE',raw),patch.object(config,'create_chat_provider') as make:
                    self.assertEqual(config.describe_persona(),expected);make.assert_not_called()
                root=Path(tmp)
                with local_api(env_for(root,**settings,AI_PERSONA_PROFILE=raw)) as port:
                    code,headers,_=request(port,'/core/persona',auth=False);self.assertEqual((code,headers['Cache-Control']),(401,'no-store'))
                    code,headers,result=request(port,'/core/persona');self.assertEqual((code,headers['Cache-Control']),(200,'no-store'));self.assertEqual(result,expected)
                    self.assertNotIn(PRIVATE,str(result));self.assertEqual(request(port,'/core/persona?unexpected=1')[0],422)
                    self.assertEqual(request(port,'/core/persona',method='POST',body={'expression':'playful'})[0],405)
                    self.assertEqual(model.payloads,[]);self.assertFalse((root/'memory.sqlite3').exists())
