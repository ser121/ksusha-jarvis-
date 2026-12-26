import unittest
import tempfile
from pathlib import Path
from unittest.mock import Mock
from unittest.mock import patch

from fastapi import HTTPException

from backend.main import (
    require_api_token, create_session_token, verify_session_token,
    create_browser_session, SessionLoginRequest, read_browser_session,
    _login_retry_after, _record_login_failure, _clear_login_failures,
)


class ApiAuthenticationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.session_path = Path(directory.name) / "sessions.sqlite3"
        patcher = patch("backend.main.SESSION_DB_PATH", str(self.session_path))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_unconfigured_token_fails_closed_with_503(self):
        with patch("backend.main.APP_API_TOKEN", ""):
            with self.assertRaises(HTTPException) as context:
                require_api_token("anything")
        self.assertEqual(context.exception.status_code, 503)

    def test_missing_token_is_rejected(self):
        with patch("backend.main.APP_API_TOKEN", "test-secret"):
            with self.assertRaises(HTTPException) as context:
                require_api_token(None)
        self.assertEqual(context.exception.status_code, 401)

    def test_wrong_token_is_rejected(self):
        with patch("backend.main.APP_API_TOKEN", "test-secret"):
            with self.assertRaises(HTTPException) as context:
                require_api_token("wrong-secret")
        self.assertEqual(context.exception.status_code, 401)

    def test_valid_token_is_accepted(self):
        with patch("backend.main.APP_API_TOKEN", "test-secret"):
            self.assertIsNone(require_api_token("test-secret"))


    def test_signed_session_is_accepted_and_expires(self):
        with patch("backend.main.APP_SESSION_SECRET", "s" * 48):
            token = create_session_token(now=1000)
            self.assertTrue(verify_session_token(token, now=1001))
            self.assertFalse(verify_session_token(token, now=1000 + 12 * 60 * 60))
            self.assertFalse(verify_session_token(token + "tampered", now=1001))

    def test_cookie_session_authenticates_private_api(self):
        with patch("backend.main.APP_SESSION_SECRET", "s" * 48):
            token = create_session_token(now=1000)
            from backend.sessions import SessionStore
            SessionStore(self.session_path).register(token, 1000 + 12 * 60 * 60, 1000)
            with patch("backend.main.time.time", return_value=1001):
                self.assertIsNone(require_api_token(None, token))

    def test_session_auth_fails_closed_without_strong_signing_secret(self):
        with patch("backend.main.APP_SESSION_SECRET", "short"):
            self.assertFalse(verify_session_token("anything"))

    def test_authenticated_session_status_endpoint(self):
        self.assertEqual(read_browser_session(), {"status": "authenticated", "expires_in": 12 * 60 * 60})

    def test_browser_login_rejects_weak_configured_password(self):
        with patch("backend.main.K01_LOGIN_PASSWORD", "short-password"), \
             patch("backend.main.APP_SESSION_SECRET", "s" * 48):
            with self.assertRaises(HTTPException) as context:
                create_browser_session(SessionLoginRequest(password="short-password"), None, Mock(client=Mock(host="test-client")) )
        self.assertEqual(context.exception.status_code, 503)


    def test_browser_login_rejects_wrong_password(self):
        from fastapi import Response
        with patch("backend.main.K01_LOGIN_PASSWORD", "p" * 20), patch("backend.main.APP_SESSION_SECRET", "s" * 48):
            with self.assertRaises(HTTPException) as context:
                create_browser_session(SessionLoginRequest(password="wrong-password"), Response(), Mock(client=Mock(host="test-client")) )
        self.assertEqual(context.exception.status_code, 401)

    def test_browser_login_sets_secure_http_only_cookie(self):
        from fastapi import Response
        with patch("backend.main.K01_LOGIN_PASSWORD", "p" * 20), patch("backend.main.APP_SESSION_SECRET", "s" * 48):
            response = Response()
            result = create_browser_session(SessionLoginRequest(password="p" * 20), response, Mock(client=Mock(host="test-client")) )
        self.assertEqual(result["status"], "authenticated")
        cookie = response.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("secure", cookie)
        self.assertIn("samesite=strict", cookie)
        self.assertIn("max-age=43200", cookie)


    def test_logout_clears_session_cookie(self):
        from fastapi import Response
        response = Response()
        from backend.main import delete_browser_session
        result = delete_browser_session(response)
        self.assertEqual(result["status"], "signed_out")
        cookie = response.headers["set-cookie"].lower()
        self.assertIn("max-age=0", cookie)
        self.assertIn("httponly", cookie)
        self.assertIn("secure", cookie)
        self.assertIn("samesite=strict", cookie)


    def test_login_throttle_blocks_after_five_failures(self):
        client = "throttle-test"
        _clear_login_failures(client)
        for attempt in range(5):
            _record_login_failure(client, now=1000 + attempt)
        self.assertGreater(_login_retry_after(client, now=1005), 0)
        self.assertEqual(_login_retry_after(client, now=1000 + 15 * 60), 0)
        _clear_login_failures(client)

    def test_login_success_clears_previous_failures(self):
        from fastapi import Response
        client = "successful-login-test"
        _clear_login_failures(client)
        _record_login_failure(client, now=1000)
        with patch("backend.main.K01_LOGIN_PASSWORD", "p" * 20), patch("backend.main.APP_SESSION_SECRET", "s" * 48), patch("backend.main.time.time", return_value=1001):
            response = Response()
            result = create_browser_session(SessionLoginRequest(password="p" * 20), response, Mock(client=Mock(host=client)))
        self.assertEqual(result["status"], "authenticated")
        self.assertEqual(_login_retry_after(client, now=1002), 0)
        _clear_login_failures(client)

    def test_login_endpoint_returns_429_after_limit(self):
        from fastapi import Response
        client = "blocked-login-test"
        _clear_login_failures(client)
        for attempt in range(5):
            _record_login_failure(client, now=2000 + attempt)
        with patch("backend.main.K01_LOGIN_PASSWORD", "p" * 20), patch("backend.main.APP_SESSION_SECRET", "s" * 48), patch("backend.main.time.monotonic", return_value=2005):
            with self.assertRaises(HTTPException) as context:
                create_browser_session(SessionLoginRequest(password="wrong-password"), Response(), Mock(client=Mock(host=client)))
        self.assertEqual(context.exception.status_code, 429)
        self.assertIn("Retry-After", context.exception.headers)
        _clear_login_failures(client)

    def test_malformed_session_tokens_are_rejected(self):
        with patch("backend.main.APP_SESSION_SECRET", "s" * 48):
            for token in ("", "not-a-token", "a.b.c", "%%%"):
                self.assertFalse(verify_session_token(token, now=1001))


if __name__ == "__main__":
    unittest.main()
