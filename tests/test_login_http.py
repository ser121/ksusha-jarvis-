"""Synthetic loopback HTTP regression for credential input and ingress bounds."""
import http.client
from http.cookies import SimpleCookie
import json
from pathlib import Path
import tempfile
import unittest

from test_http_integration import PASSWORD, env_for, local_api, request


MARKER = 'synthetic-password-marker'


def raw_login(port, body, *, media_type='application/json', encoding=None, chunked=False):
    headers = {'Content-Type': media_type}
    if encoding is not None:
        headers['Content-Encoding'] = encoding
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
    try:
        connection.request('POST', '/auth/session', body, headers, encode_chunked=chunked)
        response = connection.getresponse()
        return response.status, response.headers, response.read()
    finally:
        connection.close()


class LoginIngressTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        api = local_api(env_for(self.root))
        self.port = api.__enter__()
        self.addCleanup(api.__exit__, None, None, None)

    def assert_rejected(self, result, status, detail):
        actual, headers, body = result
        self.assertEqual(actual, status)
        self.assertEqual(headers.get('Cache-Control'), 'no-store')
        self.assertIsNone(headers.get('Set-Cookie'))
        self.assertNotIn(MARKER.encode(), body)
        self.assertEqual(json.loads(body), {'detail': detail})
        self.assertFalse((self.root / 'sessions.sqlite3').exists())

    def test_invalid_login_never_reflects_password_or_extra_field(self):
        for value in (
            {'password': MARKER * 100}, {'password': [MARKER]},
            {'password': '', 'extra': MARKER}, {'password': MARKER, 'extra': MARKER},
            {'extra': MARKER}, {'password': '\ud800'},
        ):
            with self.subTest(value_type=type(value['password']).__name__ if 'password' in value else 'missing'):
                self.assert_rejected(raw_login(self.port, json.dumps(value).encode()),
                                     422, 'Invalid login request')
        self.assert_rejected(raw_login(self.port, b'{"password":"'+MARKER.encode()+b'"'),
                             422, 'Invalid login request')
        self.assert_rejected(raw_login(self.port, b'{"password":"'+MARKER.encode()+b'","password":"duplicate"}'),
                             422, 'Invalid login request')

    def test_declared_and_streamed_body_limit(self):
        body = json.dumps({'password': MARKER, 'extra': 'x' * 17000}).encode()
        self.assert_rejected(raw_login(self.port, body), 413, 'Login request too large')
        self.assert_rejected(raw_login(self.port, (body[:8000], body[8000:16000], body[16000:]),
                                       chunked=True), 413, 'Login request too large')

    def test_unsupported_content_type_and_encoding(self):
        body = json.dumps({'password': MARKER}).encode()
        self.assert_rejected(raw_login(self.port, body, media_type='text/plain'),
                             415, 'Expected application/json')
        self.assert_rejected(raw_login(self.port, body, encoding='gzip'),
                             415, 'Unsupported content encoding')

    def test_partial_body_times_out_with_fixed_diagnostic(self):
        with local_api(env_for(self.root), setup_code=(
            'import backend.main as main; main.LOGIN_BODY_TIMEOUT_SECONDS = 0.2'
        )) as port:
            connection = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
            try:
                connection.putrequest('POST', '/auth/session')
                connection.putheader('Content-Type', 'application/json')
                connection.putheader('Content-Length', '200')
                connection.endheaders(b'{"password":"'+MARKER.encode())
                response = connection.getresponse()
                self.assert_rejected((response.status, response.headers, response.read()),
                                     408, 'Login request timed out')
            finally:
                connection.close()

    def test_wrong_password_and_existing_throttle_are_preserved(self):
        body = json.dumps({'password': MARKER}).encode()
        for _ in range(5):
            self.assert_rejected(raw_login(self.port, body), 401, 'Invalid credentials')
        result = raw_login(self.port, json.dumps({'password': PASSWORD}).encode())
        self.assert_rejected(result, 429, 'Too many login attempts. Try again later.')
        self.assertGreater(int(result[1]['Retry-After']), 0)

    def test_normal_login_cookie_auth_and_logout_remain_unchanged(self):
        code, headers, body = raw_login(self.port, json.dumps({'password': PASSWORD}).encode(),
                                        media_type='application/json; charset=utf-8')
        self.assertEqual(code, 200)
        self.assertEqual(headers.get('Cache-Control'), 'no-store')
        self.assertEqual(json.loads(body), {'status':'authenticated','expires_in':43200})
        cookie = SimpleCookie(); cookie.load(headers['Set-Cookie'])
        session = cookie['k01_session']
        self.assertTrue(session['secure'] and session['httponly'])
        self.assertEqual(session['samesite'].lower(), 'strict')
        pair = 'k01_session=' + session.value
        self.assertEqual(request(self.port, '/memory', auth=False, cookie=pair)[0], 200)
        self.assertEqual(request(self.port, '/auth/session', method='DELETE', auth=False, cookie=pair)[0], 200)
        self.assertEqual(request(self.port, '/memory', auth=False, cookie=pair)[0], 401)
