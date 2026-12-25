import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile

from backend import main
from backend.providers import (
    OpenAICompatibleProvider, ProviderConfigurationError, ProviderError, ProviderTimeout, chat_endpoint,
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
        for result in (b"\xff", {"choices": None}, {"choices": []},
                       {"choices": [{"message": {"content": None}}]},
                       {"choices": [{"message": {"content": " "}}]}):
            self.server.reply = (200, result)
            with self.subTest(result=result), self.assertRaisesRegex(ProviderError, "Invalid response"):
                self.provider.complete([])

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
