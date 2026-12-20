import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend.main import require_api_token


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


if __name__ == "__main__":
    unittest.main()
