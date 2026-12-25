"""Contract tests only: all Yandex HTTP calls are mocked, never billable."""
import json
from unittest import TestCase
from unittest.mock import MagicMock, patch
from pathlib import Path
import tempfile
import urllib.error

from backend import config, main
from backend.providers import (YandexChatProvider, create_chat_provider,
    ProviderConfigurationError, ProviderError, ProviderInputError,
    YANDEX_PAYG_URL, YANDEX_SUBSCRIPTION_URL)
from memory.sqlite_store import MemoryStore


FOLDER = "fixture-folder"
MODEL = f"gpt://{FOLDER}/aliceai-llm-flash"
KEY = "synthetic-only-key"
IAM = "synthetic-only-iam-token"


class YandexProviderTests(TestCase):
    def make(self, mode, **kwargs):
        return create_chat_provider(mode, "", KEY, MODEL, yandex_folder=FOLDER,
                                    yandex_iam_token=IAM, **kwargs)

    def test_exact_endpoint_headers_and_bounded_output(self):
        for mode,allowed,url,auth in (
            ("yandex_payg",True,YANDEX_PAYG_URL,"Api-Key "+KEY),
            ("yandex_subscription",False,YANDEX_SUBSCRIPTION_URL,"Bearer "+IAM),
        ):
            with self.subTest(mode=mode):
                provider = self.make(mode,allow_yandex_payg=allowed)
                response = MagicMock()
                response.__enter__.return_value.read.return_value = b'{"choices":[{"message":{"content":"fixture"}}]}'
                with patch.object(provider._opener,"open", return_value=response) as send:
                    self.assertEqual(provider.complete([{"role":"user","content":"Привет"}]),"fixture")
                req = send.call_args.args[0]
                self.assertEqual(req.full_url,url+"/chat/completions")
                self.assertEqual(req.get_header("Authorization"),auth)
                self.assertEqual(req.get_header("Openai-project"),FOLDER)
                self.assertEqual(req.get_header("X-data-logging-enabled"),"false")
                payload=json.loads(req.data)
                self.assertEqual(payload["model"],MODEL)
                self.assertEqual(payload["max_tokens"],512)
                self.assertFalse(payload["stream"])
                self.assertEqual(payload["messages"][0]["content"],"Привет")

    def test_explicit_payg_and_mode_binding_and_no_mixed_credentials(self):
        with self.assertRaises(ProviderConfigurationError):
            self.make("yandex_payg")
        for mode,url,cred in (("yandex_subscription",YANDEX_PAYG_URL,IAM),
                              ("yandex_payg",YANDEX_SUBSCRIPTION_URL,KEY),
                              ("yandex_payg","https://other.invalid/v1",KEY)):
            with self.assertRaises(ProviderConfigurationError):
                YandexChatProvider(mode,FOLDER,MODEL,cred,base_url=url,allow_payg=True)
        for folder,model,cred in ((FOLDER,"gpt://other/model",IAM),(FOLDER,MODEL,""),(FOLDER,MODEL,"bad\nhead")):
            with self.assertRaises(ProviderConfigurationError):
                YandexChatProvider("yandex_subscription",folder,model,cred)
        with self.assertRaises(ProviderConfigurationError):
            create_chat_provider("yandex_subscription","",KEY,MODEL,yandex_folder=FOLDER)

    def test_no_retry_or_fallback_on_unauthorized_or_redirect(self):
        provider = self.make("yandex_subscription")
        for status in (401,429,307):
            error = urllib.error.HTTPError(provider.endpoint,status,"private",{},None)
            with patch.object(provider._opener,"open",side_effect=error) as send, self.assertRaises(ProviderError) as caught:
                provider.complete([{"role":"user","content":"fixture"}])
            self.assertEqual(send.call_count,1)
            self.assertNotIn("private",str(caught.exception))
            self.assertTrue(send.call_args.args[0].full_url.startswith(YANDEX_SUBSCRIPTION_URL))

    def test_oversized_input_stops_before_transport(self):
        provider=self.make("yandex_subscription")
        with patch.object(provider._opener,"open") as send, self.assertRaises(ProviderInputError):
            provider.complete([{"role":"user","content":"я"*40000}])
        send.assert_not_called()

    def test_health_is_local_validation_only_and_requires_billing_opt_in(self):
        with patch.multiple(config,AI_PROVIDER="yandex_payg",AI_BASE_URL="",AI_MODEL=MODEL,
                            AI_API_KEY=KEY,AI_YANDEX_FOLDER_ID=FOLDER,AI_YANDEX_ALLOW_PAYG=False):
            self.assertFalse(config.ai_is_configured())
            with patch.object(config,"AI_YANDEX_ALLOW_PAYG",True), patch("urllib.request.OpenerDirector.open") as send:
                self.assertTrue(config.ai_is_configured())
                send.assert_not_called()
        with patch.multiple(config,AI_PROVIDER="yandex_subscription",AI_BASE_URL="",AI_MODEL=MODEL,
                            AI_YANDEX_FOLDER_ID=FOLDER,AI_YANDEX_IAM_TOKEN=""):
            self.assertFalse(config.ai_is_configured())

    def test_personal_memory_not_forwarded_unless_explicit_opt_in(self):
        with tempfile.TemporaryDirectory() as temp:
            store=MemoryStore(Path(temp)/"memory.sqlite3")
            store.add_item("sergio","fact","Проект","private-fixture-saved-memory")
            provider=MagicMock()
            provider.complete.return_value="fixture answer"
            with patch.multiple(main,AI_PROVIDER="yandex_subscription",AI_YANDEX_FORWARD_MEMORY=False,
                                _memory_store=store,AI_MODEL=MODEL), patch.object(main,"ai_is_configured",return_value=True),                  patch.object(main,"create_chat_provider",return_value=provider):
                self.assertEqual(main.chat(main.ChatRequest(message="Проект"))["answer"],"fixture answer")
                msgs=provider.complete.call_args.args[0]
                self.assertNotIn("private-fixture-saved-memory",json.dumps(msgs))
                with patch.object(main,"AI_YANDEX_FORWARD_MEMORY",True):
                    main.chat(main.ChatRequest(message="Проект"))
                    self.assertIn("private-fixture-saved-memory",json.dumps(provider.complete.call_args.args[0]))
