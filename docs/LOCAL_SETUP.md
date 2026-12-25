# Local setup and security notes

Use Python 3.12+ and Node.js 20+ for browser-module tests. Install Python
dependencies in a virtual environment. For offline development do not
configure real provider credentials. For an explicitly approved live
model use protected environment configuration.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

If using a private `.env` file, pass `--env-file .env` to uvicorn
or set variables in the process environment; merely creating the file
does not load it automatically. Never commit secrets, memory data,
agent data or backup artifacts. Do not execute shell instructions
copied from untrusted files.

## Authentication and endpoints

Public: GET / and /health. Health indicates process status and whether
model configuration exists, not provider connectivity.

Private: /chat, /memory, /v2/memory, /agent, /voice/capabilities and
session status. A valid separate `APP_API_TOKEN` via X-API-Key or a
single-owner 12-hour Secure HttpOnly SameSite=Strict cookie is required.
Browser authentication requires a password of at least 16 characters,
a separate session signing secret of at least 32 characters and HTTPS.
Invalid or missing credentials fail closed. Logout clears browser cookie/UI state and revokes that issued session
on the server. An independent `SESSION_DB_PATH` holds token hashes and expiration.
Loss of this database invalidates prior sessions rather than restoring them.

## Data

SQLite is authoritative. API and migration CLI both use the same
`MEMORY_DB_PATH` and `MEMORY_LEGACY_JSON_PATH`, and the AGENT queue
uses a distinct `AGENT_DB_PATH`. Container defaults are /data/k01.sqlite3,
/data/data.json and /data/agent.sqlite3. Set protected values consistently
when running migrations (or pass explicit --db and --source). Use dry-run
and a verified backup before any actual migration; the API blocks
unmigrated legacy memory. See [MEMORY_RECOVERY.md](MEMORY_RECOVERY.md).

No background runner, external voice provider or deployment starts
automatically. Do not expose a production service without the approved
[deployment plan](RELEASE_AUTOMATION.md), HTTPS, shared proxy rate limiting,
protected data and recovery plan. [TESTING.md](TESTING.md) covers offline
verification. [STATUS.md](STATUS.md) is the current readiness record.
