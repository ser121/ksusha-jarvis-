# K-01 deployment guide

This guide prepares a single-owner K-01 deployment. Do not execute the deployment examples on a working VPS without separate owner approval and a verified preflight/rollback. This guide does not publish the service.

## Container

Build the image from the repository root:

```bash
docker build -t k01:latest .
```

Run it with a persistent writable volume mounted at `/data`:

```bash
docker run --name k01 \
  --restart unless-stopped \
  -p 127.0.0.1:8000:8000 \
  -v k01-data:/data \
  -e PORT=8000 \
  -e MEMORY_DB_PATH=/data/k01.sqlite3 \
  -e MEMORY_LEGACY_JSON_PATH=/data/data.json \
  -e AGENT_DB_PATH=/data/agent.sqlite3 \
  -e SESSION_DB_PATH=/data/sessions.sqlite3 \
  -e AI_API_KEY \
  -e AI_BASE_URL \
  -e AI_MODEL \
  -e K01_LOGIN_PASSWORD \
  -e APP_SESSION_SECRET \
  k01:latest
```

Pass secrets through the host's secret manager or protected environment configuration. Do not put real values in shell history, source control, container build arguments, or this document. The application container runs as an unprivileged user. The separate SQLite MEMORY, AGENT and browser-session hash allowlist databases and WAL/journal files must remain on protected persistent storage mounted at `/data`. A missing session allowlist invalidates old cookies. Never restore an older session allowlist to resume old sessions; rotate the signing secret and require login after recovering storage. The portable snapshot can include AGENT via explicit --agent; use a verified snapshot for all real data before deployment. Session state is deliberately excluded.

The PWA is served by FastAPI at `/app/`. It uses same-origin requests for `/auth/session` and `/chat`; keep the PWA and API behind the same HTTPS origin. The root `/` endpoint remains a small API status response.

## Required server configuration

Set these server-side environment variables:

- `AI_API_KEY`: provider credential.
- `AI_BASE_URL`: OpenAI-compatible API base URL, without the `/chat/completions` suffix.
- `AI_MODEL`: exact model identifier at the provider.
- `K01_LOGIN_PASSWORD`: unique owner password, at least 16 characters.
- `APP_SESSION_SECRET`: cryptographically random secret, at least 32 characters.

`APP_API_TOKEN` is optional for browser-cookie access and should only be configured if a trusted legacy/API client needs it. Never expose it to the browser.

## HTTPS and reverse proxy

1. Bind the container only to localhost or a private container network.
2. Put a maintained reverse proxy or hosting-platform HTTPS edge in front of it.
3. Redirect HTTP to HTTPS and forward requests to the container.
4. Preserve the same public origin for `/app/`, `/auth/`, and `/chat`.
5. Configure a shared rate limit at the proxy/WAF for `POST /auth/session`. The application has a process-local five-failures-per-15-minute guard, but that is only defense in depth and is not shared across workers or instances.
6. Configure trusted proxy handling at the hosting layer so the application receives the real client IP. Do not trust arbitrary user-supplied forwarding headers.
7. Set request-size and connection/time limits appropriate for the AI provider response timeout.

Do not expose the service publicly until HTTPS, persistent storage, server secrets, and shared proxy rate limiting are configured.

## First deployment checklist

- [ ] Choose a hosting provider and region.
- [ ] Create a persistent volume mounted at `/data`.
- [ ] Configure the five required environment variables in the host's secret settings.
- [ ] Add HTTPS and same-origin routing.
- [ ] Add shared proxy/WAF rate limiting for login.
- [ ] Confirm the container health endpoint `/health`.
- [ ] Open `/app/` over HTTPS and test login, session refresh, logout, and chat.
- [ ] Confirm the SQLite database survives a container restart.
- [ ] Confirm backups are created and can be restored.
- [ ] Review the legacy JSON migration dry run before importing any existing memory.

## Existing memory migration

The image intentionally excludes `memory/data.json` and local SQLite files. Do not bake personal memory into a public container image.

If an existing deployment has legacy JSON memory, its source must be in the protected persistent volume. The container defaults to `MEMORY_LEGACY_JSON_PATH=/data/data.json` and `MEMORY_DB_PATH=/data/k01.sqlite3`; the migration CLI reads the same configured paths. The working API refuses memory access while that configured JSON source needs migration. After explicit approval, inspect the dry run and follow the backup-first procedure in the root README. An absent legacy file is allowed on a fresh instance, but invoking the migration command on a missing file is an error. Do not run `--apply` until the source keys, count, checksum, and backup destination have been reviewed. Keep the original JSON and the backup.

## Recovery

There is no public password-reset endpoint. To recover owner access, use the hosting provider's protected environment settings to rotate `K01_LOGIN_PASSWORD` and `APP_SESSION_SECRET`, then restart the service. Rotating the session secret invalidates existing browser sessions. Never send these values through chat or commit them to Git.

## Current limitations

- Single-owner authentication only.
- Process-local login throttling is not a substitute for shared proxy rate limiting.
- Face ID/Passkeys and persistent client chat history are not implemented. Live MEMORY review/search and VOICE STT/TTS PWA are prepared in draft PRs; real provider, HTTPS and iPhone are not verified.
- This guide is deployment preparation, not evidence that a production service has been deployed or verified.


## Подготовка кандидата в GitHub Actions

До любой установки используйте отдельный workflow [подготовки кандидата](RELEASE_AUTOMATION.md). Он строит и проверяет образ в одноразовой среде, но не изменяет VPS. Ограниченный SSH-probe не предоставляет права развёртывания.
