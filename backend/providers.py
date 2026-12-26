"""Replaceable CORE chat adapter; never logs credentials or provider bodies."""
import ipaddress
import http.client
import json
import re
from typing import Protocol
import urllib.error
import urllib.parse
import urllib.request

from . import core_limits, core_budget


MAX_PROVIDER_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_PROVIDER_ANSWER_BYTES = 40 * 1024
MAX_PROVIDER_ANSWER_CHARS = 10000
MAX_GENERIC_REQUEST_BYTES = 64 * 1024
MAX_GENERIC_OUTPUT_TOKENS = 512


class ProviderError(Exception):
    status_code = 502


class ProviderConfigurationError(ProviderError):
    status_code = 503


class ProviderTimeout(ProviderError):
    status_code = 504


class ProviderInputError(ProviderError):
    status_code = 422


class ProviderRateLimit(ProviderError):
    status_code = 429


class ChatProvider(Protocol):
    def complete(self, messages: list[dict], *, temperature: float = 0.7) -> str: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward a bearer credential or personal context to a redirected URL.
        return None


def is_literal_loopback(endpoint: str) -> bool:
    """Only numeric loopback addresses are exempt from remote consent; no DNS probe."""
    try:
        host = urllib.parse.urlsplit(endpoint).hostname
        return bool(host and "%" not in host and ipaddress.ip_address(host).is_loopback)
    except (TypeError, ValueError):
        return False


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
        if not is_literal_loopback(base_url):
            raise ProviderConfigurationError("Non-local AI provider URLs must use HTTPS")
    path = parts.path.rstrip("/")
    if not path.endswith("/chat/completions"):
        path += "/chat/completions"
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def _strict_provider_json(raw: bytes):
    """Reject ambiguous or malformed provider JSON, including ignored fields."""
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    def reject_constant(_):
        raise ValueError("Non-finite JSON value")

    value = json.loads(raw.decode("utf-8", errors="strict"),
                       object_pairs_hook=unique_pairs, parse_constant=reject_constant)
    # The response is already byte-bounded. This also rejects float exponent
    # overflow and escaped unpaired surrogates, even in unused response fields.
    json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8", errors="strict")
    return value


class OpenAICompatibleProvider:
    """OpenAI-compatible chat-completions transport, independent of model vendor."""

    def __init__(self, base_url: str, api_key: str, model: str, *, timeout: float = 60,
                 allow_remote: bool = False, allow_remote_charges: bool = False):
        if (not isinstance(api_key,str) or not re.fullmatch(r"[!-~]{1,8192}",api_key)
                or not isinstance(model,str) or not 1<=len(model)<=256
                or any(ord(ch)<32 for ch in model)):
            raise ProviderConfigurationError("AI provider is not configured")
        if not 0 < timeout <= 120:
            raise ProviderConfigurationError("Invalid AI provider timeout")
        self.endpoint = chat_endpoint(base_url)
        if not is_literal_loopback(self.endpoint) and (allow_remote is not True or allow_remote_charges is not True):
            raise ProviderConfigurationError("Remote CORE requires explicit data and billing consent")
        self._remote = not is_literal_loopback(self.endpoint)
        if self._remote and core_limits.REMOTE_LIMITER is None:
            raise ProviderConfigurationError("Invalid remote CORE limit configuration")
        try:
            self._durable_budget = core_budget.configured_budget() if self._remote else None
        except core_budget.BudgetUnavailable:
            raise ProviderConfigurationError("Remote CORE durable attempt budget unavailable") from None
        self.model = model
        self._api_key = api_key
        self.timeout = timeout
        # Do not silently use HTTP(S)_PROXY environment credentials/paths.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def _headers(self) -> dict:
        return {"Content-Type": "application/json", "Authorization": f"Bearer {self._api_key}"}

    def _body(self, messages: list[dict], temperature: float) -> bytes:
        try:
            raw = json.dumps({"model": self.model, "messages": messages, "temperature": temperature,
                              "max_tokens": MAX_GENERIC_OUTPUT_TOKENS, "stream": False},
                             ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (ValueError,TypeError,RecursionError):
            raise ProviderInputError("Invalid model request") from None
        if len(raw)>MAX_GENERIC_REQUEST_BYTES:
            raise ProviderInputError("Model request is too large; shorten the conversation")
        return raw

    def complete(self, messages: list[dict], *, temperature: float = 0.7) -> str:
        req = urllib.request.Request(
            self.endpoint,
            data=self._body(messages, temperature),
            headers=self._headers(),
            method="POST",
        )
        if not self._remote:
            return self._send(req)
        limiter = core_limits.REMOTE_LIMITER
        if limiter is None:
            raise ProviderConfigurationError("Invalid remote CORE limit configuration")
        try:
            with limiter.lease():
                if self._durable_budget is not None:
                    self._durable_budget.reserve()
                return self._send(req)
        except core_budget.BudgetExhausted as error:
            raise ProviderRateLimit(str(error)) from None
        except core_budget.BudgetUnavailable:
            raise ProviderConfigurationError("Remote CORE durable attempt budget unavailable") from None
        except core_limits.RemoteLimitReached as error:
            raise ProviderRateLimit(str(error)) from None

    def _send(self, req: urllib.request.Request) -> str:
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
            result = _strict_provider_json(raw)
            answer = result["choices"][0]["message"]["content"]
            if (not isinstance(answer,str) or not answer.strip() or len(answer)>MAX_PROVIDER_ANSWER_CHARS
                    or len(answer.encode("utf-8",errors="strict"))>MAX_PROVIDER_ANSWER_BYTES):
                raise ValueError("Empty, non-text or oversized response")
        except (KeyError, IndexError, TypeError, ValueError, RecursionError):
            raise ProviderError("Invalid response from AI provider") from None
        return answer


YANDEX_PAYG_URL = "https://ai.api.cloud.yandex.net/v1"
YANDEX_SUBSCRIPTION_URL = "https://apps.ai.api.cloud.yandex.net/v1"
YANDEX_PROVIDER_MODES = {"yandex_payg", "yandex_subscription"}
MAX_YANDEX_REQUEST_BYTES = 64 * 1024
MAX_YANDEX_OUTPUT_TOKENS = 512


class YandexChatProvider(OpenAICompatibleProvider):
    """Fixed-endpoint, explicitly selected billing mode; no cross-mode fallback."""

    def __init__(self, mode: str, folder: str, model: str, credential: str, *,
                 base_url: str = "", allow_payg: bool = False):
        if mode not in YANDEX_PROVIDER_MODES:
            raise ProviderConfigurationError("Invalid Yandex provider mode")
        if mode == "yandex_payg" and allow_payg is not True:
            raise ProviderConfigurationError("Yandex pay-as-you-go is not explicitly enabled")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", folder):
            raise ProviderConfigurationError("Invalid Yandex project configuration")
        if not re.fullmatch(r"gpt://" + re.escape(folder) + r"/[a-zA-Z0-9][a-zA-Z0-9._/-]{0,127}", model) or "//" in model[len("gpt://"):]:
            raise ProviderConfigurationError("Yandex model must use the configured folder")
        if not isinstance(credential, str) or not re.fullmatch(r"[!-~]{1,8192}", credential):
            raise ProviderConfigurationError("Invalid Yandex credential configuration")
        endpoint = YANDEX_PAYG_URL if mode == "yandex_payg" else YANDEX_SUBSCRIPTION_URL
        # A stale config from another billing mode fails closed, not redirects.
        if base_url not in ("", endpoint, endpoint + "/"):
            raise ProviderConfigurationError("Yandex endpoint does not match the selected billing mode")
        # A named mode is separately validated above; selecting subscription
        # or explicitly consenting to PAYG is its existing billing contract.
        super().__init__(endpoint, credential, model, allow_remote=True, allow_remote_charges=True)
        self.mode = mode
        self.folder = folder
        # Do not silently use HTTP(S)_PROXY environment credentials/paths.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def _headers(self) -> dict:
        scheme = "Api-Key" if self.mode == "yandex_payg" else "Bearer"
        return {"Content-Type": "application/json",
                "Authorization": f"{scheme} {self._api_key}",
                "OpenAI-Project": self.folder,
                "x-data-logging-enabled": "false"}

    def _body(self, messages: list[dict], temperature: float) -> bytes:
        try:
            raw = json.dumps({"model": self.model, "messages": messages, "temperature": temperature,
                              "max_tokens": MAX_YANDEX_OUTPUT_TOKENS, "stream": False},
                             ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (ValueError, TypeError, RecursionError):
            raise ProviderInputError("Invalid model request") from None
        if len(raw) > MAX_YANDEX_REQUEST_BYTES:
            raise ProviderInputError("Model request is too large; shorten the conversation")
        return raw


def create_chat_provider(mode: str, base_url: str, api_key: str, model: str, *,
                         yandex_folder: str = "", yandex_iam_token: str = "",
                         allow_yandex_payg: bool = False,
                         allow_generic_remote: bool = False,
                         allow_generic_charges: bool = False) -> ChatProvider:
    if mode == "openai_compatible":
        return OpenAICompatibleProvider(base_url, api_key, model,
                    allow_remote=allow_generic_remote, allow_remote_charges=allow_generic_charges)
    if mode in YANDEX_PROVIDER_MODES:
        credential = api_key if mode == "yandex_payg" else yandex_iam_token
        return YandexChatProvider(mode, yandex_folder, model, credential,
                                  base_url=base_url, allow_payg=allow_yandex_payg)
    raise ProviderConfigurationError("Unknown AI provider mode")
