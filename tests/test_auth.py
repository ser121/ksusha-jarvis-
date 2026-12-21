import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend.main import (
    require_api_token, create_session_token, verify_session_token,
    create_browser_session, SessionLoginRequest, read_browser_session,
)


class ApiAuthenticationTests(unittest.TestCase):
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
                create_browser_session(SessionLoginRequest(password="short-password"), None)
        self.assertEqual(context.exception.status_code, 503)


    def test_browser_login_rejects_wrong_password(self):
        from fastapi import Response
        with patch("backend.main.K01_LOGIN_PASSWORD", "p" * 20), patch("backend.main.APP_SESSION_SECRET", "s" * 48):
            with self.assertRaises(HTTPException) as context:
                create_browser_session(SessionLoginRequest(password="wrong-password"), Response())
        self.assertEqual(context.exception.status_code, 401)

    def test_browser_login_sets_secure_http_only_cookie(self):
        from fastapi import Response
        with patch("backend.main.K01_LOGIN_PASSWORD", "p" * 20), patch("backend.main.APP_SESSION_SECRET", "s" * 48):
            response = Response()
            result = create_browser_session(SessionLoginRequest(password="p" * 20), response)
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

    def test_malformed_session_tokens_are_rejected(self):
        with patch("backend.main.APP_SESSION_SECRET", "s" * 48):
            for token in ("", "not-a-token", "a.b.c", "%%%"):
                self.assertFalse(verify_session_token(token, now=1001))


if __name__ == "__main__":
    unittest.main()
