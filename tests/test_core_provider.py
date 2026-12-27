import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile

from backend import main,config
from backend.providers import (
    OpenAICompatibleProvider, ProviderConfigurationError, ProviderError, ProviderInputError, ProviderTimeout, chat_endpoint, create_chat_provider,
)
from memory.sqlite_store import MemoryStore


class FixtureServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), FixtureHandler)
        self.requests = []
        self.reply = (200, {"choices": [{"message": {"content": "Локальный ответ"}}]})


class FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.requests.append((self.path, self.headers.get("Authorization"), json.loads(raw)))
        status, result = self.server.reply
        self.send_response(status)
        if status == 307:
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/forwarded")
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        if isinstance(result, bytes):
            self.wfile.write(result)
        else:
            self.wfile.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))


class CoreProviderTests(unittest.TestCase):
    def setUp(self):
        self.server = FixtureServer()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join, 5)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}/v1"
        self.provider = OpenAICompatibleProvider(self.base, "synthetic-token", "fixture-model")

    def test_openai_compatible_contract_on_loopback(self):
        result = self.provider.complete([{"role": "user", "content": "Привет"}])
        self.assertEqual(result, "Локальный ответ")
        path, authorization, payload = self.server.requests[0]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(authorization, "Bearer synthetic-token")
        self.assertEqual(payload["model"], "fixture-model")
        self.assertEqual(payload["max_tokens"],512)
        self.assertIs(payload["stream"],False)
        self.assertEqual(payload["messages"][0]["content"], "Привет")

    def test_redirect_is_never_followed(self):
        self.server.reply = (307, {})
        with self.assertRaisesRegex(ProviderError, "redirected"):
            self.provider.complete([])
        self.assertEqual(len(self.server.requests), 1)

    def test_provider_error_body_is_not_exposed(self):
        self.server.reply = (401, {"error": "private response"})
        with self.assertRaises(ProviderError) as error:
            self.provider.complete([])
        self.assertEqual(str(error.exception), "AI provider returned HTTP 401")

    def test_malformed_provider_responses_are_rejected(self):
        for result in (b"\xff", b'{"choices":[{"message":{"content":"\\ud800"}}]}',
                       {"choices":[{"message":{"content":"x"*10001}}]}, {"choices": None}, {"choices": []},
                       {"choices": [{"message": {"content": None}}]},
                       {"choices": [{"message": {"content": " "}}]}):
            self.server.reply = (200, result)
            with self.subTest(result=result), self.assertRaisesRegex(ProviderError, "Invalid response"):
                self.provider.complete([])

    def test_ambiguous_nonfinite_and_recursive_provider_json_are_rejected(self):
        for result in (
            b'{"choices":null,"choices":[{"message":{"content":"ambiguous"}}]}',
            b'{"choices":[{"message":{"content":"first","content":"second"}}]}',
            b'{"choices":[{"message":{"content":"OK"}}],"usage":NaN}',
            b'{"choices":[{"message":{"content":"OK"}}],"usage":1e9999}',
            b'{"choices":[{"message":{"content":"OK"}}],"unused":"\\ud800"}',
            b'{"choices":[{"message":{"content":"OK"}}],"unused":' + b'['*20000 + b']'*20000 + b'}',
        ):
            self.server.reply = (200, result)
            before = len(self.server.requests)
            with self.assertRaisesRegex(ProviderError, "^Invalid response from AI provider$"):
                self.provider.complete([])
            self.assertEqual(len(self.server.requests), before + 1)

    def test_response_size_limit(self):
        import backend.providers as providers
        with patch.object(providers, "MAX_PROVIDER_RESPONSE_BYTES", 10):
            with self.assertRaisesRegex(ProviderError, "size limit"):
                self.provider.complete([])

    def test_timeout_is_mapped_without_leaking_details(self):
        with patch.object(self.provider._opener, "open", side_effect=TimeoutError("secret detail")):
            with self.assertRaises(ProviderTimeout) as error:
                self.provider.complete([])
        self.assertEqual(str(error.exception), "AI provider timed out")

    def test_configuration_rejects_plain_http_remote_and_embedded_credentials(self):
        for url in ("http://example.test/v1", "https://user:pass@example.test/v1",
                    "https://example.test/v1?secret=x", "https://example.test/v1#fragment",
                    "file:///tmp/fixture", "https://example.test:99999/v1"):
            with self.subTest(url=url), self.assertRaises(ProviderConfigurationError):
                chat_endpoint(url)
        self.assertEqual(chat_endpoint("https://example.test/v1/"), "https://example.test/v1/chat/completions")
        self.assertEqual(chat_endpoint("http://[::1]:8000/v1/chat/completions"), "http://[::1]:8000/v1/chat/completions")

    def test_generic_remote_requires_independent_explicit_opt_ins(self):
        base="https://synthetic.invalid/v1"
        with patch("urllib.request.OpenerDirector.open") as send:
            for opts in ({},{"allow_remote":True},{"allow_remote_charges":True},
                         {"allow_remote":1,"allow_remote_charges":True}):
                with self.subTest(opts=opts),self.assertRaises(ProviderConfigurationError):
                    OpenAICompatibleProvider(base,"fixture-key","fixture",**opts)
            remote=OpenAICompatibleProvider(base,"fixture-key","fixture",allow_remote=True,allow_remote_charges=True)
            self.assertEqual(remote.endpoint,base+"/chat/completions")
            # A hostname, even localhost, is not a literal loopback exemption.
            for url in ("http://localhost:8000/v1","https://localhost:8000/v1","https://127.0.0.2.example.invalid/v1"):
                with self.subTest(url=url),self.assertRaises(ProviderConfigurationError):
                    OpenAICompatibleProvider(url,"fixture-key","fixture")
            send.assert_not_called()
        with patch.multiple(config,AI_PROVIDER="openai_compatible",AI_BASE_URL=base,AI_API_KEY="fixture-key",AI_MODEL="fixture",
                            AI_OPENAI_ALLOW_REMOTE=False,AI_OPENAI_ALLOW_PAYG=False):
            self.assertFalse(config.ai_is_configured())
            with patch.object(config,"AI_OPENAI_ALLOW_REMOTE",True):
                self.assertFalse(config.ai_is_configured())
                with patch.object(config,"AI_OPENAI_ALLOW_PAYG",True),patch("urllib.request.OpenerDirector.open") as send:
                    self.assertTrue(config.ai_is_configured())
                    send.assert_not_called()

    def test_generic_transport_ignores_environment_proxy_and_bounds_request(self):
        with patch.dict(os.environ,{"http_proxy":"http://127.0.0.1:1","https_proxy":"http://127.0.0.1:1","no_proxy":""}):
            provider=OpenAICompatibleProvider(self.base,"fixture-key","fixture")
            self.assertEqual(provider.complete([{"role":"user","content":"fixture"}]),"Локальный ответ")
        self.assertEqual(len(self.server.requests),1)
        with patch.object(provider._opener,"open") as send:
            for messages in ([{"role":"user","content":"я"*40000}], [{"role":"user","content":"\ud800"}]):
                with self.assertRaises(ProviderInputError):
                    provider.complete(messages)
            with self.assertRaises(ProviderInputError):
                provider.complete([],temperature=float("nan"))
            send.assert_not_called()

    def test_generic_remote_memory_requires_third_opt_in_and_positive_relevance(self):
        from unittest.mock import MagicMock
        base="https://synthetic.invalid/v1"
        with tempfile.TemporaryDirectory() as directory:
            store=MemoryStore(Path(directory)/"fixture.sqlite3")
            store.add_item("sergio","fact","Проект","relevant-fixture")
            store.add_item("sergio","fact","Финансы","irrelevant-synthetic-fixture")
            provider=MagicMock()
            provider.complete.return_value="fixture answer"
            with patch.multiple(main,AI_PROVIDER="openai_compatible",AI_BASE_URL=base,AI_API_KEY="fixture-key",AI_MODEL="fixture",
                                AI_OPENAI_ALLOW_REMOTE=True,AI_OPENAI_ALLOW_PAYG=True,AI_OPENAI_FORWARD_MEMORY=False,
                                _memory_store=store),patch.object(main,"ai_is_configured",return_value=True),patch.object(main,"create_chat_provider",return_value=provider):
                with patch.object(store,"list_chat_candidates",side_effect=AssertionError("memory not approved for remote")):
                    main.chat(main.ChatRequest(message="Проект"))
                    self.assertNotIn("relevant-fixture",json.dumps(provider.complete.call_args.args[0]))
                with patch.object(main,"AI_OPENAI_FORWARD_MEMORY",True):
                    main.chat(main.ChatRequest(message="Проект"))
                    payload=json.dumps(provider.complete.call_args.args[0])
                    self.assertIn("relevant-fixture",payload)
                    self.assertNotIn("irrelevant-synthetic-fixture",payload)
                # The forwarding flag alone cannot bypass the actual constructor gate.
                with patch.object(main,"AI_OPENAI_ALLOW_REMOTE",False),patch.object(main,"create_chat_provider",side_effect=create_chat_provider):
                    with self.assertRaises(main.HTTPException) as error:
                        main.chat(main.ChatRequest(message="Проект"))
                    self.assertEqual(error.exception.status_code,503)

    def test_context_projection_owner_only_bounded_and_excludes_large_rows(self):
        import memory.sqlite_store as sqlite_store
        with tempfile.TemporaryDirectory() as directory:
            store=MemoryStore(Path(directory)/"fixture.sqlite3")
            store.add_item("sergio","fact","Large","я"*12000,importance=1)
            store.create_profile("other","Synthetic")
            store.add_item("other","fact","Other","other-private",importance=1)
            for i in range(3):
                store.add_item("sergio","fact",f"Title {i}","bounded",importance=i/3)
            archived=store.add_item("sergio","fact","Archived","archived",importance=1)
            store.archive_item(archived,changed_by="sergio")
            with patch.object(sqlite_store,"MAX_CHAT_CANDIDATES",2):
                result=store.list_chat_candidates("sergio")
            self.assertEqual([x["title"] for x in result],["Title 2","Title 1"])
            self.assertTrue(all("metadata" not in x and "source_ref" not in x for x in result))

    def test_actual_chat_route_uses_provider_and_selected_memory(self):
        with tempfile.TemporaryDirectory() as directory:
            store = MemoryStore(Path(directory) / "fixture.sqlite3")
            store.add_item("sergio", "fact", "Проект", "синтетическая память", key="project")
            with patch.object(main, "_memory_store", store), patch.object(main, "ai_is_configured", return_value=True), \
                 patch.object(main, "AI_BASE_URL", self.base), patch.object(main, "AI_API_KEY", "synthetic-token"), \
                 patch.object(main, "AI_MODEL", "fixture-model"):
                answer = main.chat(main.ChatRequest(message="Проект"))
        self.assertEqual(answer["answer"], "Локальный ответ")
        messages = self.server.requests[0][2]["messages"]
        self.assertTrue(any("синтетическая память" in msg["content"] for msg in messages))


if __name__ == "__main__":
    unittest.main()
