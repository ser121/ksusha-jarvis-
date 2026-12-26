import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch
from http.cookies import SimpleCookie

from fastapi import HTTPException, Response

from backend import main
from backend.sessions import SessionStore, open_session_store


class SessionRevocationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "sessions.sqlite3"
        for name, value in (
            ("SESSION_DB_PATH", str(self.path)),
            ("MEMORY_DB_PATH", str(self.root / "memory.sqlite3")),
            ("MEMORY_LEGACY_JSON_PATH", str(self.root / "data.json")),
            ("AGENT_DB_PATH", str(self.root / "agent.sqlite3")),
            ("APP_API_TOKEN", "fixture-token"),
            ("APP_SESSION_SECRET", "fixture-signing-secret-not-for-production-12345"),
            ("K01_LOGIN_PASSWORD", "фиктивный-длинный-пароль"),
        ):
            patcher = patch.object(main, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def login(self):
        response = Response()
        result = main.create_browser_session(main.SessionLoginRequest(password=main.K01_LOGIN_PASSWORD),
                                             response, Mock(client=Mock(host="fixture")))
        self.assertEqual(result["status"], "authenticated")
        cookies = SimpleCookie(); cookies.load(response.headers["set-cookie"])
        return cookies[main.SESSION_COOKIE_NAME].value

    def test_logout_revokes_only_current_session_and_replay_fails(self):
        a,b = self.login(),self.login()
        self.assertIsNone(main.require_api_token(None,a))
        self.assertIsNone(main.require_api_token(None,b))
        response=Response()
        main.delete_browser_session(response,a)
        with self.assertRaises(HTTPException) as error:
            main.require_api_token(None,a)
        self.assertEqual(error.exception.status_code,401)
        self.assertIsNone(main.require_api_token(None,b))
        self.assertIn("max-age=0",response.headers["set-cookie"].lower())

    def test_signed_but_never_issued_token_is_rejected(self):
        token=main.create_session_token()
        self.assertTrue(main.verify_session_token(token))
        with self.assertRaises(HTTPException) as error:
            main.require_api_token(None,token)
        self.assertEqual(error.exception.status_code,401)

    def test_reopened_allowlist_has_hash_only_and_cleans_expired_records(self):
        store=SessionStore(self.path)
        store.register("fixture-old-token",expires_at=100,now=1)
        self.assertTrue(SessionStore(self.path).is_active("fixture-old-token",99))
        self.assertFalse(SessionStore(self.path).is_active("fixture-old-token",100))
        store.register("fixture-new-token",expires_at=200,now=101)
        with sqlite3.connect(self.path) as connection:
            rows=connection.execute("SELECT token_hash, expires_at FROM browser_sessions").fetchall()
        self.assertEqual(len(rows),1)
        self.assertEqual(len(rows[0][0]),64)
        self.assertNotIn("fixture",rows[0][0])
        if os.name=="posix": self.assertEqual(self.path.stat().st_mode & 0o777,0o600)
        SessionStore(self.path).revoke("fixture-new-token",102)
        self.assertFalse(SessionStore(self.path).is_active("fixture-new-token",103))

    def test_loss_of_session_database_rejects_old_cookies(self):
        token=self.login()
        self.path.unlink()
        with self.assertRaises(HTTPException) as error:
            main.require_api_token(None,token)
        self.assertEqual(error.exception.status_code,401)

    def test_unavailable_session_storage_fails_closed_but_legacy_token_is_independent(self):
        token=self.login()
        with patch.object(main,"SESSION_DB_PATH",str(self.root)):
            with self.assertRaises(HTTPException) as error:
                main.require_api_token(None,token)
            self.assertEqual(error.exception.status_code,503)
            self.assertIsNone(main.require_api_token("fixture-token"))
            with self.assertRaises(HTTPException) as error:
                main.delete_browser_session(Response(),token)
            self.assertEqual(error.exception.status_code,503)

    def test_cyrillic_password_errors_are_controlled_and_valid_password_works(self):
        with self.assertRaises(HTTPException) as error:
            main.create_browser_session(main.SessionLoginRequest(password="неверный пароль"),
                                       Response(),Mock(client=Mock(host="fixture-wrong")))
        self.assertEqual(error.exception.status_code,401)
        self.assertIsNone(main.require_api_token(None,self.login()))

    def test_session_db_cannot_alias_private_memory_or_agent_db(self):
        original=self.root/"memory.sqlite3"
        original.write_bytes(b"synthetic data")
        alias=self.root/"alias.sqlite3"; os.link(original,alias)
        for candidate in (original,alias):
            with self.assertRaises(ValueError):
                open_session_store(candidate,original,self.root/"agent.sqlite3")
        self.assertEqual(original.read_bytes(),b"synthetic data")


if __name__ == "__main__":
    unittest.main()
