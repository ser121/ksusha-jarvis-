# K-01 iPhone app prototype

This directory contains the mobile-first PWA client for K-01.

## Current client behavior

- Dark, JARVIS-inspired mobile interface with Home, Chat, Memory, Work, and Control sections.
- Owner login form exchanges the configured password for a server-issued HttpOnly session cookie.
- On page load, the client checks the session using `GET /auth/session`.
- Logout calls `DELETE /auth/session`.
- Chat sends messages to the protected `POST /chat` endpoint and keeps a bounded conversation history in memory for the current page session.
- Memory folders display authorized active SQLite records. Debounced ranked API search sends private text in a POST JSON body (never in a GET fallback URL), preserves relevance order, indicates corpus truncation, cancels stale requests and labels local snapshot fallback explicitly.
- Pending memory suggestions open in a separate owner review panel. Full content and provenance are displayed, decisions require a separate confirmation, conflicts/network uncertainty re-read the server without an automatic retry. Review state is cleared on close, view change, logout and pagehide.
- No provider API key, application API token, login password, or session signing secret is stored in browser code.

## Deployment requirements

Serve the PWA and FastAPI backend on the same origin over HTTPS, for example by routing `/app/` to the static PWA files and `/auth/` plus `/chat` to FastAPI. Keep the cookie same-site and secure. The API also applies a process-local defense-in-depth throttle: five failed login attempts per client IP in a 15-minute window trigger HTTP 429 with `Retry-After`. This in-memory guard resets on process restart and is not shared across workers or instances. A production reverse proxy or WAF must enforce a shared per-IP rate limit before public exposure; configure trusted proxy handling so the app receives the real client IP, and do not trust arbitrary client-supplied forwarding headers.

### Owner account recovery

There is deliberately no public password-reset endpoint. If the owner forgets the password, use the hosting provider's private environment-variable console to set a new strong `K01_LOGIN_PASSWORD` (16+ characters) and rotate `APP_SESSION_SECRET` (32+ random characters), then restart/redeploy the service. Rotating the session secret invalidates every existing browser session. Never send either secret through chat, commit them to Git, or place them in the PWA. If the hosting platform is unavailable, recovery requires regaining control of that hosting account first.

Configure these values only in the server environment:
- `K01_LOGIN_PASSWORD`: at least 16 characters.
- `APP_SESSION_SECRET`: at least 32 characters.
- AI provider settings and `APP_API_TOKEN`, if used.

On iPhone, once hosted over HTTPS, open the PWA in Safari, use Share, then Add to Home Screen.

## Not implemented yet

- Production deployment and live HTTPS origin.
- Face ID / Passkeys.
- Shared production rate limiting and an approved owner recovery procedure.
- Persistent client-side chat history.
- Editing existing memory records with version checks.
- Actual server-side speech recognition/synthesis (local microphone recording is available).

The PWA is not a production service until deployment, environment configuration, rate limiting, and end-to-end checks are complete.
