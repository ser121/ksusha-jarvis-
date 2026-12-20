# Local setup and security notes

1. Install Python 3.12 or newer.
2. Install dependencies with `pip install -r requirements.txt`.
3. Set `AI_API_KEY`, `AI_BASE_URL`, and `AI_MODEL` in the process environment.
4. Start locally with `uvicorn backend.main:app --host 127.0.0.1 --port 8000`.
5. Check `/health` and use `/docs` for API exploration.

## Do not expose the current API publicly

The memory CRUD routes currently have no authentication. Binding to localhost limits access to the local machine. Before any remote/mobile deployment, implement authentication, HTTPS, rate limiting, and a deliberate backup/restore strategy.

## Memory behavior

Saved memory is included as reference context in chat, with a size limit. The current version does not autonomously write new facts from conversations; this is intentional until a user-confirmation flow exists. Never store API keys, passwords, access tokens, or other credentials in memory.
