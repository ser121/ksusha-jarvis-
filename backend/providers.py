"""Replaceable CORE chat adapter; never logs credentials or provider bodies."""
import ipaddress
import http.client
import json
from typing import Protocol
import urllib.error
import urllib.parse
import urllib.request


MAX_PROVIDER_RESPONSE_BYTES = 2 * 1024 * 1024


class ProviderError(Exception):
    status_code = 502


class ProviderConfigurationError(ProviderError):
    status_code = 503


class ProviderTimeout(ProviderError):
    status_code = 504


class ChatProvider(Protocol):
    def complete(self, messages: list[dict], *, temperature: float = 0.7) -> str: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward a bearer credential or personal context to a redirected URL.
        return None


def chat_endpoint(base_url: str) -> str:
    if not base_url or any(ch.isspace() or ord(ch) < 32 for ch in base_url):
        raise ProviderConfigurationError("Invalid AI provider URL")
    try:
        parts = urllib.parse.urlsplit(base_url)
        host = parts.hostname
        port = parts.port
    except ValueError:
        raise ProviderConfigurationError("Invalid AI provider URL") from None
    if not host or parts.username is not None or parts.password is not None or parts.query or parts.fragment:
        raise ProviderConfigurationError("AI provider URL must not include credentials, query, or fragment")
    if port is not None and not 1 <= port <= 65535:
        raise ProviderConfigurationError("Invalid AI provider port")
    if parts.scheme != "https":
        if parts.scheme != "http":
            raise ProviderConfigurationError("AI provider URL must use HTTPS or local loopback HTTP")
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = host.lower() == "localhost"
        if not loopback:
            raise ProviderConfigurationError("Non-local AI provider URLs must use HTTPS")
    path = parts.path.rstrip("/")
    if not path.endswith("/chat/completions"):
        path += "/chat/completions"
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, "", ""))


class OpenAICompatibleProvider:
    """OpenAI-compatible chat-completions transport, independent of model vendor."""

    def __init__(self, base_url: str, api_key: str, model: str, *, timeout: float = 60):
        if not api_key or not model or any(ch in api_key for ch in "\r\n"):
            raise ProviderConfigurationError("AI provider is not configured")
        if not 0 < timeout <= 120:
            raise ProviderConfigurationError("Invalid AI provider timeout")
        self.endpoint = chat_endpoint(base_url)
        self.model = model
        self._api_key = api_key
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect())

    def complete(self, messages: list[dict], *, temperature: float = 0.7) -> str:
        payload = {"model": self.model, "messages": messages, "temperature": temperature}
        req = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._api_key}"},
            method="POST",
        )
        try:
            with self._opener.open(req, timeout=self.timeout) as response:
                raw = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as error:
            status = error.code
            error.close()
            if 300 <= status < 400:
                raise ProviderError("AI provider redirected the request; check its configured URL") from None
            raise ProviderError(f"AI provider returned HTTP {status}") from None
        except urllib.error.URLError as error:
            if isinstance(error.reason, TimeoutError):
                raise ProviderTimeout("AI provider timed out") from None
            raise ProviderError("Could not connect to AI provider") from None
        except TimeoutError:
            raise ProviderTimeout("AI provider timed out") from None
        except (OSError, ValueError, http.client.HTTPException):
            raise ProviderError("Could not connect to AI provider") from None

        if len(raw) > MAX_PROVIDER_RESPONSE_BYTES:
            raise ProviderError("AI provider response exceeded the size limit")
        try:
            result = json.loads(raw)
            answer = result["choices"][0]["message"]["content"]
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("Empty or non-text response")
        except (KeyError, IndexError, TypeError, ValueError, UnicodeDecodeError):
            raise ProviderError("Invalid response from AI provider") from None
        return answer
