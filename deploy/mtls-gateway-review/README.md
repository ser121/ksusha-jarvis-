# K-01 — first-factor mTLS HTTPS gateway (source review only)

No software installation, certificate issuance, account creation, DNS or VPS
changes are authorized by this artifact. No deploy command; the template is
deliberately not runnable as provided (synthetic .invalid name and nonexistent
paths, loopback-only listener, no real cert files). A supported nginx binary
with required SSL module is mandatory. Nginx/Caddy/Docker were unavailable in
the development environment. The backend remains a private UDS, never a public
port; all upstream requests must pass TLS client authentication, then exact
TLS/Host checks and a dedicated CA + leaf serial allowlist/CRL. The application
must disable APP_API_TOKEN and continue doing owner authentication with its existing password/session
cookie, never consume identity headers as authentication. Test unauthenticated
application private endpoints 401 even with an accepted device certificate.

## Decisions and limits

A permanent iPhone PWA without Termius or another VPN needs a reachable
gateway. Public application/backend access is not allowed. A separately
approved public gateway may be reachable to scanners but should reveal no app
content/API before client identity is verified. Public gateway exposure is
a real change requiring distinct approval. If any public gateway is forbidden,
there is no direct solution with no existing trusted private route. Existing
V2RayTun config should be left intact: test the normal device route, not
bypass protection. Do not assume compatibility or availability.

Certificate paths: server certificate must be browser-trusted for the exact
origin. User has no domain; free RUVDS DNS is not equivalent to a registered
domain. Let's Encrypt public IP certs are now supported, free and short
lived (~6 days), requiring HTTP-01 or TLS-ALPN-01 validation before issue and
automatic renewal/reload. An existing public IP must be verified, and its
metadata may appear in public CT. No port change/issuance until approval.
Free DDNS (e.g. DuckDNS) and DNS-01 are alternatives but require third-party
account, DNS token and privacy review; no assurance of service or availability.
A permanent route cannot use a changing Quick Tunnel hostname.

Client identity: separate private client-only CA, standalone app-specific
single client certificate with clientAuth EKU, unique serial and expiry,
strict expiry/revocation/CRL, secure issuance/storage and owner-controlled
replacement/deletion. Only the server trusts that client CA. Do not install
the CA on iPhone as a new browser/server trust root. A password-protected
PKCS#12 client identity is distinct from a server trust root; its import
requires owner review and secure private transfer, not chat/public link.
Apple supports identity profiles, but the actual mTLS client identity
selection and persistence in standalone Home Screen web apps are unverified.
No MDM install or change recommended. Loss of phone requires server-side
revocation, connection termination, K-01 session invalidation and replacement
identity; logout alone is not device revocation. Test resumed/ongoing
connections and CRL reload; disabling session tickets/cache alone doesn't
terminate existing sessions.

The template's exact synthetic hostname/port is not the eventual endpoint.
An IP-SAN variant needs an independently reviewed default-server/origin
rule (IP URLs need not send a DNS SNI), not substituting a bare IP into the
DNS hostname template. No credentials in proxy headers, no access logging,
no cache/retry, exact private UDS, no shell/tool grants or provider changes.
Review rate limits, timeouts/body limits against actual API (including file
attachments) and proxy version before launch. The sample limits are not
a whole-project operating policy.

## Checks required before any later approved launch

1. Synthetic isolated nginx version/module/config validation, no live target.
2. Actual TLS wrong/no/foreign/client cert and revoked/unlisted cert: no app
   upstream requests; mismatched SNI/Host/default server refused; accepted
   client alone still receives 401 for private routes before owner login.
3. No public backend port, no alternative hostname bypass, no forwarded
   identity/Authorization trust, no direct private endpoint accessible.
   Actual application login, GET session, Secure/HttpOnly/Strict cookie,
   logout and 401; no private data in PWA cache, nor offline logout replay.
4. Isolated resource/deadline limits, disabled external AI/VOICE/AGENT,
   backup/restore and exact old-container fingerprints; verify only the
   new gateway can be stopped/rolled back. No public 443 use without owner
   approval and checking existing port conflicts.
5. On real iPhone Safari HTTPS no warnings, accepted device identity,
   PWA Add to Home Screen/Open as Web App and 2/2 icon launches, authorized
   session, private API denial after logout, lock/unlock, reconnect, Wi-Fi
   and cellular under normal device VPN configuration. Do not assume
   standalone web app client certificate support. No auto retry/login.
6. Renew server certificate during controlled fixture, reload, validate
   revocation and expired certificates, then verify actual device lifecycle.

Primary documentation:
- https://nginx.org/en/docs/http/ngx_http_ssl_module.html
- https://nginx.org/en/docs/http/ngx_http_proxy_module.html
- https://support.apple.com/guide/deployment/distribute-certificates-depcdc9a6a3f/1/web/1.0
- https://support.apple.com/en-gb/guide/iphone/iphea86e5236/27/ios/27
- https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability
- https://letsencrypt.org/2026/03/11/shorter-certs-certbot
- https://letsencrypt.org/docs/challenge-types/
- https://tailscale.com/docs/reference/faq/other-vpns
- https://ruvds.com/ru/helpcenter/attach-domain/

## Local evidence (no installation)

Python/OpenSSL 3.5.10 standard-library TLS MemoryBIO fixture ran six tests:
normal client cert accepted; same CA but different serial is measurably
distinct (must be rejected at nginx leaf map, not claimed tested in nginx);
missing certificate, foreign CA with same serial, revoked allowed serial,
wrong TLS server name and untrusted server CA rejected by real TLS validation.
The static template test verifies one loopback-only upstream path and required
gates. Disposable synthetic certificates/keys/CRL were generated locally and
then removed with the temporary fixture. No sockets, system trust-store
modifications, actual proxy, live app 401 or physical iPhone were exercised.
Those remain separate acceptance checks above.
