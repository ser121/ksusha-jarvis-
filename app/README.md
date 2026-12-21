# K-01 iPhone app prototype

This directory contains the first mobile-first, installable web-app shell for K-01.

## Current status

- Responsive dark K-01 interface for iPhone.
- Chat layout and local prototype interactions.
- PWA manifest and offline shell cache.
- No provider API key or server credential is stored in the browser.
- No real AI request is sent yet. The interface explicitly reports that the backend is not connected.

## Preview

Open `index.html` through an HTTPS static host. Service workers and PWA installation require a secure context (HTTPS, or localhost during development).

On iPhone, open the hosted page in Safari, use Share, then Add to Home Screen.

## Security boundary

Do not put `AI_API_KEY`, `APP_API_TOKEN`, or any provider credential in this directory. The browser client must authenticate to the K-01 backend using a short-lived user session. The backend alone reads provider secrets from its environment.

The next implementation step is a proper session-authentication flow and a deployment target. Until those exist, this is only an interface prototype and does not connect to Qwen or SQLite.
