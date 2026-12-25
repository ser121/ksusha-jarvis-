"""Smoke-test K-01 exclusively over an isolated runner's loopback interface.

All data and credentials in this file are synthetic test fixtures.
"""
import argparse
from http.cookies import SimpleCookie
import json
import time
import urllib.error
import urllib.request


PASSWORD = "k01-smoke-only-password"
MEMORY_KEY = "release-smoke"
MEMORY_VALUE = "Тест сохранения памяти K-01"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def request(port, path, *, method="GET", body=None, cookie=None):
    if not 1 <= port <= 65535 or not path.startswith("/") or path.startswith("//"):
        raise ValueError("Invalid loopback request")
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", data=data, method=method, headers=headers,
    )
    try:
        response = OPENER.open(req, timeout=4)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        return response.status, response.headers, response.read()


def require(condition, label):
    if not condition:
        raise RuntimeError(f"Smoke check failed: {label}")


def expect_json(port, path, status, **kwargs):
    actual, headers, payload = request(port, path, **kwargs)
    require(actual == status, f"{path} expected HTTP {status}, got {actual}")
    try:
        return headers, json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError(f"Smoke check failed: {path} did not return JSON") from None


def wait_healthy(port):
    for _ in range(45):
        try:
            _, result = expect_json(port, "/health", 200)
            require(result.get("status") == "healthy", "healthy API")
            require(result.get("ai_configured") is False, "no AI provider configured")
            return
        except (OSError, RuntimeError):
            time.sleep(1)
    raise RuntimeError("Smoke check failed: healthy offline API not available")


def authenticated_cookie(headers):
    raw = headers.get("Set-Cookie", "")
    cookies = SimpleCookie()
    cookies.load(raw)
    require(len(cookies) == 1, "exactly one session cookie")
    morsel = next(iter(cookies.values()))
    require(bool(morsel.value), "session cookie has value")
    require(bool(morsel["secure"]) and bool(morsel["httponly"]), "secure HttpOnly cookie")
    require(morsel["samesite"].lower() == "strict", "SameSite=Strict cookie")
    return f"{morsel.key}={morsel.value}"


def smoke(port, phase):
    wait_healthy(port)
    status, _, ui = request(port, "/app/")
    require(status == 200 and b"K-01" in ui, "iPhone app shell")
    private_headers, _ = expect_json(port, "/memory", 401)
    require(private_headers.get("Cache-Control") == "no-store", "private responses are not cacheable")
    expect_json(port, "/auth/session", 401)
    expect_json(port, "/agent/tasks", 401)
    expect_json(port, "/auth/session", 401, method="POST", body={"password": "invalid"})
    headers, login = expect_json(
        port, "/auth/session", 200, method="POST", body={"password": PASSWORD},
    )
    require(login.get("status") == "authenticated", "authenticated login")
    # Explicitly send the secure cookie only to this loopback HTTP smoke test.
    # A real browser must receive and send it over HTTPS.
    cookie = authenticated_cookie(headers)
    _, state = expect_json(port, "/auth/session", 200, cookie=cookie)
    require(state.get("status") == "authenticated", "session status")
    expect_json(port, "/chat", 503, method="POST", cookie=cookie, body={"message": "offline smoke"})
    if phase == "before":
        _, saved = expect_json(
            port, "/memory", 200, method="POST", cookie=cookie,
            body={"key": MEMORY_KEY, "value": MEMORY_VALUE},
        )
        require(saved.get("status") == "saved", "write synthetic SQLite memory")
    _, item = expect_json(port, f"/memory/{MEMORY_KEY}", 200, cookie=cookie)
    require(item == {"key": MEMORY_KEY, "value": MEMORY_VALUE}, "read synthetic SQLite memory")
    voice_headers, voice = expect_json(port, "/voice/capabilities", 200, cookie=cookie)
    require(voice.get("transcription") is False and voice.get("synthesis") is False, "voice provider deliberately disabled")
    require(voice_headers.get("Cache-Control") == "no-store", "voice capabilities not cacheable")
    _, catalog = expect_json(port, "/agent/tools", 200, cookie=cookie)
    require(any(tool.get("name") == "clock.now" for tool in catalog), "read-only tools catalog")
    if phase == "before":
        _, task = expect_json(
            port, "/agent/tasks", 200, method="POST", cookie=cookie,
            body={"tool": "clock.now", "arguments": {}},
        )
        require(task.get("status") == "queued", "queue read-only task")
        _, task = expect_json(port, "/agent/tasks/run-one", 200, method="POST", cookie=cookie)
        require(task.get("status") == "succeeded", "run read-only task")
    _, tasks = expect_json(port, "/agent/tasks", 200, cookie=cookie)
    require(any(task.get("status") == "succeeded" for task in tasks), "persisted agent task")
    logout_headers, logout = expect_json(port, "/auth/session", 200, method="DELETE", cookie=cookie)
    require(logout.get("status") == "signed_out", "logout")
    require("max-age=0" in logout_headers.get("Set-Cookie", "").lower(), "logout clears cookie")
    expect_json(port, "/auth/session", 401, cookie=cookie)
    print(f"K-01 loopback smoke ({phase}): OK")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--phase", choices=("before", "after"), required=True)
    args = parser.parse_args()
    smoke(args.port, args.phase)


if __name__ == "__main__":
    main()
