# Local setup and security notes

1. Install Python 3.12 or newer.
2. Install dependencies with `pip install -r requirements.txt`.
3. Set `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`, and a separate random `APP_API_TOKEN` in the process environment.
4. Start locally with `uvicorn backend.main:app --host 127.0.0.1 --port 8000`.
5. Check `/health` and use `/docs` for API exploration.

## API authentication

The `/chat` and `/memory` routes require the `X-API-Key` header matching `APP_API_TOKEN`. If `APP_API_TOKEN` is missing, these private routes fail closed with HTTP 503. Missing or invalid tokens receive HTTP 401. The `/` and `/health` routes are public.

## Do not expose the current API publicly

Before remote/mobile deployment, implement HTTPS, rate limiting, secure secret storage, monitoring, and a deliberate backup/restore strategy. An API token alone does not replace HTTPS.

## Memory behavior

Saved memory currently lives in `memory/data.json` and is included as bounded reference context in chat. The current version does not autonomously write new facts from conversations; this is intentional until a user-confirmation flow exists. Never store API keys, passwords, access tokens, or other credentials in memory.

See [MASTER_PLAN.md](MASTER_PLAN.md) for the unified architecture and roadmap.
