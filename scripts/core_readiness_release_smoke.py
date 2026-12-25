"""Synthetic owner-only CORE readiness check, compatible with stdin/network-none."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

TOKEN = 'synthetic-core-readiness-owner-only-token'
SECRET = 'synthetic-core-readiness-provider-key'
URL = 'https://synthetic.invalid/private-provider-path'
MODEL = 'synthetic-private-model'
MARKER = 'K-01 CORE readiness owner HTTP read-only/default-off/exhausted/rollover: OK'


def require(ok, label):
    if not ok:
        raise RuntimeError('Synthetic CORE readiness smoke failed: ' + label)


def fixture_env(root):
    return {'PATH': os.defpath, 'HOME': str(root), 'TMPDIR': str(root), 'LANG': 'C.UTF-8',
            'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUNBUFFERED': '1',
            'MEMORY_DB_PATH': str(root/'memory.db'), 'MEMORY_LEGACY_JSON_PATH': str(root/'legacy.json'),
            'AGENT_DB_PATH': str(root/'agent.db'), 'SESSION_DB_PATH': str(root/'sessions.db'),
            'VOICE_PROVIDER': 'disabled', 'AI_PROVIDER': 'openai_compatible', 'APP_API_TOKEN': TOKEN}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def http(port, route, expected, *, auth=True, private=True, timeout=3):
    headers = {'Accept': 'application/json'}
    if auth:
        headers['X-API-Key'] = TOKEN
    req = urllib.request.Request(f'http://127.0.0.1:{port}{route}', headers=headers)
    try:
        response = OPENER.open(req, timeout=timeout)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        require(response.status == expected, 'expected HTTP status')
        if private:
            require(response.headers.get('Cache-Control') == 'no-store', 'private response no-store')
        raw = response.read(64 * 1024 + 1)
        require(len(raw) <= 64 * 1024, 'bounded response')
        try:
            body = json.loads(raw)
        except (ValueError, TypeError):
            raise RuntimeError('Invalid synthetic readiness JSON') from None
        for hidden in (TOKEN, SECRET, URL, 'synthetic.invalid', MODEL, 'synthetic-query-marker'):
            require(hidden not in str(body), 'no private synthetic markers')
        return body


SERVER = r'''
import sys, urllib.request, uvicorn
# The server consumes an already bound loopback FD. Any client-side provider
# urllib attempt is an unconditional failure, including caught exceptions.
def no_open(*args, **kwargs):
    import os
    os._exit(79)
urllib.request.OpenerDirector.open = no_open
uvicorn.run('backend.main:app', fd=int(sys.argv[1]), log_level='warning', access_log=False)
'''


@contextmanager
def server(root, **settings):
    env = fixture_env(root)
    env.update(settings)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(('127.0.0.1', 0)); listener.listen(16)
        port, fd = listener.getsockname()[1], listener.fileno()
        child = subprocess.Popen([sys.executable, '-c', SERVER, str(fd)], env=env,
                                 pass_fds=(fd,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            require(child.poll() is None, 'isolated server running without provider attempt')
            try:
                health = http(port, '/health', 200, auth=False, private=False, timeout=1)
            except OSError:
                time.sleep(.1)
                continue
            require(health.get('status') == 'healthy', 'existing health healthy')
            break
        else:
            raise RuntimeError('Synthetic readiness server did not start')
        yield port, health
        require(child.poll() is None, 'no provider transport attempted')
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill(); child.wait(timeout=5)


SEED = r'''
import sys
from pathlib import Path
from backend.core_budget import stage_new, DurableAttemptBudget
path, epoch = Path(sys.argv[1]), int(sys.argv[2])
stage_new(path, 1, (), clock=lambda: epoch)
DurableAttemptBudget(path, (), clock=lambda: epoch).reserve()
'''


def seed(root, epoch):
    path = root/'private-budget.db'
    result = subprocess.run([sys.executable, '-c', SEED, str(path), str(epoch)],
                            env=fixture_env(root), capture_output=True, timeout=10)
    require(result.returncode == 0, 'synthetic exhausted ledger staged')
    return path


def snapshot(root):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir()}


def check_metadata(body, root, *, configured, selected, remaining, day, remote=False):
    require(set(body) == {'provider_configured','provider_mode','transport','consent_flags',
            'process_attempt_limit','durable_attempt_limit','provider_billing_verified',
            'currency_cap_verified','provider_connectivity_verified'}, 'exact public projection')
    require(body['provider_configured'] is configured and body['provider_mode']=='openai_compatible'
            and body['transport']==('remote' if remote else 'unverified'), 'local configuration only')
    require(body['consent_flags'] == {'generic_remote_data':remote,'generic_possible_charges':remote,
            'generic_saved_memory':False,'yandex_payg':False,'yandex_saved_memory':False}, 'separate default-deny consents')
    require(body['durable_attempt_limit'] == {'selected':selected,'available':selected,
            'daily_limit':1 if selected else None,'attempts_remaining':remaining,'utc_day':day}, 'durable projection')
    require(body['process_attempt_limit'] == {'available':True,'max_attempts':12,'attempts_remaining':12,
            'window_seconds':600,'max_concurrency':2,'in_flight':0}, 'no process attempts consumed')
    require(all(body[k] is False for k in ('provider_billing_verified','currency_cap_verified',
            'provider_connectivity_verified')), 'no provider or currency claims')
    require(str(root) not in str(body) and 'private-budget.db' not in str(body), 'no private ledger path')


def smoke():
    with tempfile.TemporaryDirectory(prefix='k01-readiness-smoke-') as tmp:
        base = Path(tmp)
        root = base/'default'; root.mkdir(mode=0o700)
        with server(root) as (port, health):
            http(port, '/core/readiness', 401, auth=False)
            http(port, '/core/readiness?private=synthetic-query-marker', 422)
            require(health['ai_configured'] is False, 'default health disabled')
            check_metadata(http(port, '/core/readiness', 200), root, configured=False,
                           selected=False, remaining=None, day=None)
        require(not snapshot(root), 'default creates no files')
        root = base/'selected'; root.mkdir(mode=0o700)
        now = int(time.time())
        path = seed(root, now)
        before = snapshot(root)
        require(set(before) == {path.name}, 'only private ledger staged')
        remote = dict(AI_API_KEY=SECRET, AI_BASE_URL=URL, AI_MODEL=MODEL,
                      AI_OPENAI_ALLOW_REMOTE='true', AI_OPENAI_ALLOW_PAYG='true',
                      AI_REMOTE_DURABLE_BUDGET_PATH=str(path))
        with server(root, **remote) as (port, health):
            require(health['ai_configured'] is True, 'configured status is not actual billing')
            # Midnight rollover is valid without a mutation. Stay robust if UTC
            # midnight passes between fixture creation and the request.
            result = http(port, '/core/readiness', 200)
            day = result['durable_attempt_limit']['utc_day']
            expected_day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
            today = datetime.now(timezone.utc).date().isoformat()
            require(day in (expected_day, today), 'UTC observation day')
            check_metadata(result, root, configured=True, selected=True,
                           remaining=0 if day == expected_day else 1, day=day, remote=True)
        require(snapshot(root) == before, 'selected observation never changes ledger')
        with server(root, **{**remote, 'MEMORY_DB_PATH':str(path)}) as (port, _):
            result = http(port, '/core/readiness', 503)
            require(str(root) not in str(result) and path.name not in str(result), 'alias redacted')
        require(snapshot(root) == before, 'alias refusal never changes ledger')
        root = base/'rollover'; root.mkdir(mode=0o700)
        path = seed(root, now-86400)
        before = snapshot(root)
        with server(root, AI_REMOTE_DURABLE_BUDGET_PATH=str(path)) as (port, health):
            require(health['ai_configured'] is False, 'selected before activation')
            result = http(port, '/core/readiness', 200)
            day = result['durable_attempt_limit']['utc_day']
            require(day in (datetime.fromtimestamp(now,timezone.utc).date().isoformat(),
                            datetime.now(timezone.utc).date().isoformat()), 'projected current UTC day')
            check_metadata(result, root, configured=False, selected=True, remaining=1, day=day)
        require(snapshot(root) == before, 'rollover is projection not reset')
    print(MARKER)


if __name__ == '__main__':
    if sys.argv[1:] != ['--synthetic-only']:
        raise SystemExit('Synthetic-only smoke required')
    smoke()
