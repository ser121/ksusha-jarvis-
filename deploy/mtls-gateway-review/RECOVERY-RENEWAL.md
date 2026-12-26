# Recovery and renewal review — K-01, SOURCE ONLY

This is a plan for a future separately approved Timeweb .ru domain and a
dedicated mTLS gateway. No domain registration, service order, DNS mutation,
certificate issuance, identity import, application/secret rotation, service
installation, or VPS change has been performed. Existing stage and stable
recovery artifacts remain unchanged. The intentionally nondeployable
nginx.review.conf.txt remains byte-for-byte unchanged. No operational
emergency route or automatic renewal job has been created.

## Fail closed if owner loses iPhone

Before owner-approved activation, arrange a separately reachable existing
RUVDS provider console or SSH from another trusted device. Verify access
including account recovery and authentication outside the phone before relying
on it. Do not add a public admin endpoint, duplicate root credential or
unencrypted emergency key. The console is a separate owner-operated recovery
channel; do not ask for provider password or recovery code in messages.
Prepare an offline encrypted CA/private-key backup and one independent spare
identity with distinct serial, stored offline separately from the active
phone/key and recovery factors. Not a second copy of the active key. Keep
spare outside the live allowlist until explicit recovery activation. Record
public cert metadata (serial, SHA-256, validity) in a private owner-reviewed
inventory without private key, passwords, phone contents or location.

Sequence on actual loss (only owner-approved future actions):
1. Immediately stop only the isolated K-01 gateway listener and verify that
   there are no old gateway processes or surviving upstream connections.
   Do not rely on TLS CRL update alone, graceful Nginx reload, Apple Lost Mode,
   or ordinary app logout. Maintain production containers/data unchanged.
2. On trusted device mark phone lost using Apple Find My if enabled; do not
   share location or credentials. Remote erase is a separate irreversible
   owner decision and may wait for device connectivity.
3. On offline client CA system revoke exact lost serial, produce fresh signed
   CRL, remove lost serial from gateway allowlist, verify trusted CA and
   monotonic CRL number/manifest generation. CA private key never goes to VPS.
4. While gateway stays closed, rotate K-01 browser signing secret and login
   password via owner-controlled private configuration; restart only the exact
   approved app instance, prove all old workers and processes terminate.
   Keep the session SQLite database/other user data intact. The old signing
   secret is retired, never restore it from an old backup. Disable legacy
   APP_API_TOKEN and remove any bypass paths. Ordinary DELETE /auth/session
   only revokes the presented cookie, not all other stolen cookies. #133
   has no verified owner-wide device revocation API; secret rotation is a
   separately reviewed future operator action, not an existing deployed UI.
   Future explicit transactional revoke-all capability may be designed as
   separate work, not assumed implemented. If needed, address any other
   credentials stored on the lost phone via owner review (not automatic).
5. If recovery uses the spare, explicitly activate its serial after checking
   clientAuth EKU, cert/key pairing, expiry, unrevoked status, private transfer,
   and device possession. Else issue a fresh independent device identity
   offline. Do not distribute new server trust roots. Keep mTLS and app
   password independent. Physical iPhone must select the client identity and
   pass Safari/PWA tests. A user with certificate only still gets 401 on
   protected app routes before app login.
6. Reopen only the dedicated gateway after strict synthetic and owner-reviewed
   acceptance: old device/cert denied, old cookies 401 (even with new device),
   old password denied, new identity works, app login/logout works and
   previous production fingerprints match. A restart/config failure keeps
   gateway closed; no insecure fallback or automatic retry.
7. For failed recovery leave gateway unavailable; recover via existing console
   only. Never restore a previous allowed lost serial, older CRL, old app
   secret/password or public bypass even if using an old application release.

## Offline CA and CRL lifecycle

Dedicated client-only CA key stays offline (encrypted, owner-held);
only public CA certificate and CRL are transferred to server. A fixed
client serial allowlist is _additional_ to requiring cryptographic client
certificate validation. Offline CA revocation cannot be unattended on VPS.
For an illustrative 30-day CRL validity use renewal preparation 7 days ahead,
operator warning 7/3/1 days, hard fail closed at expiry or stale state.
Choose actual windows only after owner verifies ability to refresh offline.
A CA/client certificate expiry cannot be hidden behind a good server cert.
Do not rotate CA automatically or trust unrelated issuers.

Proposed future local publisher/preflight contract (not implemented):
- dedicated private owner-controlled working area, no network/auto-discovery;
  explicit selected current generation and independently reviewed SHA-256.
  Bounded read of regular files, owner/mode, no symlink/hardlink/path aliases.
  Cert/CRL/allowlist maximum sizes and count must be fixed; reject malformed,
  duplicate or ambiguous fields, invalid key pair, incorrect CA fingerprint,
  wrong EKU, expired/not-yet-valid certificates. Verify CRL signature and
  issuer, parse update timestamps and serial set; require lastUpdate not
  unreasonably future, nextUpdate > trusted UTC and configured minimum margin.
  Do not hide clock uncertainty. Review use of a monotonic trusted time source.
- Construct a new immutable generation with exact CA, CRL and leaf allowlist
  from reviewed input. Require strictly greater CRL number under that CA
  and signed CRL containing all prior still-applicable revocations, persistent
  rejected-serial deny inventory plus approved leaf allowlist; identical
  digest/generation is a no-op, conflicting generation or rollback refused.
  CA rotation requires explicit separate operation and reviewed complete
  old/new deny policy. Track highest committed generation independently of
  restorable app backups; do not infer newest CRL from mtime.
- Use lock around generation commit, same filesystem, create-only temp dir,
  fsync all files and dir, verify exact manifest against prepared bytes, then
  atomic switch of one generation reference. No file-by-file live replacement:
  CRL/allowlist and other security artifacts must transition together. Verify
  exact Nginx config from immutable generation _before_ activation, then
  reload/restart only the reviewed gateway. Actual Docker bind/symlink
  semantics, service paths/ownership, Nginx version and rollback need a real
  isolated rehearsal before installation. No production script now.
- During loss/revocation keep gateway stopped; ensure no old workers,
  TLS sessions, HTTP keepalives, streams or app processes survive. An Nginx
  HUP reload is graceful and may serve prior connections; malformed config
  may leave the old instance running. Use an explicit verified stop/restart
  for emergency revoke. A normal renewal can only use bounded graceful
  drain after tested worker_shutdown_timeout; session tickets/cache off is
  not enough to terminate existing connections. A health check with the
  new cert cannot prove that the old worker is gone.
- New handshake negative tests (revoked/foreign/no cert, wrong SNI/Host,
  rejected serial), private app 401/session boundaries; confirmed old
  connections terminated. No rollback to an older CRL or lost allowlist,
  even if it is signed and not expired. If validation or reload fails, stop
  gateway and require owner recovery, no fallback to previous authorization.

## Server TLS renewal and Timeweb domain

Timeweb registrar DNS TXT editing UI is known; Timeweb Cloud API scopes
do not establish registrar TXT API availability or name-level scope. Primary
proposal: DNS-01 on a neutral registered subdomain with a separately verified
narrowly scoped TXT writer/delegated validation zone/account, if available.
Do not use broad registrar credentials on VPS. Delegation/automation/CA
requests require separate consent. Keep a domain-registration/renewal payment
decision independent of certificate renewal; free certificate does not mean
free domain.

If no narrowly scoped DNS mechanism is available, use manual DNS-01 with
owner review or separately approved public port 80 ACME-only challenge handler
(no app proxy, no redirect/auth bypass, exact challenge path, all other
requests denied). No new port now; current 80/443 use unknown. Do not weaken
mTLS to renew. Let's Encrypt staging certificates are not iPhone-trusted.

After owner approves a tested mechanism, plan bounded ACME renewal:
- Existing maintained ACME client; no install or certificate issuance now.
  Inspect exact issued origin SAN, validity, trusted public chain, key pair,
  private mode/ownership, no duplicate SAN/wildcard unless separately approved.
  Automatic check once daily (e.g. ACME-client scheduler with randomized
  start), bounded timeout, no unbounded retry or provider control expansion.
  Inspect actual expiration instead of assuming 90 days. Use early window
  relative to actual certificate validity; alert e.g. 14/7/3/1 days when
  duration permits, and hard stop before/at expiry if replacement unverified.
  No renewal job may trigger paid domain renewal or add DNS authority.
- On successful renewal, use ACME deploy hook (not successful exit from
  a no-op check) to stage separate immutable certificate/key generation;
  check exact certificate hostname, chain, remaining life (e.g. >24 h
  safety margin for short intervals, select against actual certificate life),
  key pair, permissions, source hash, and separately current CRL generation.
  Preserve first-factor client validation and app auth; no key exposure,
  Nginx config dump with secrets, or service outside dedicated gateway.
- Atomic generation reference, bounded worker replacement and login/negative
  gates; verify live peer certificate from approved local route and expiration
  (no ignoring warnings). Server cert rollback allowed only if known safe,
  valid and uncompromised and preserving newest CRL/allowed serials and rotated
  app secret. If validation fails with current valid uncompromised server
  cert and verified current security generation, keep prior generation only
  while verified validity remains; at any stale/missing/invalid CRL, cert,
  key compromise or unverified effective security controls, stop gateway.
  Separate watchdog must track certificate, CRL and active worker generation;
  failure/unavailable monitoring cannot silently imply safety. This watchdog
  and renew hook are not implemented or installed, and need isolated rehearsal.
- Alerts locally/report only; no secrets or personal content, no external
  messaging permissions or paid services added by this plan.

## Actual synthetic evidence

Existing source-only TLS fixture now adds real in-memory regressions:
(1) fresh session rejects a revoked client cert but an already established
TLS stream still carries bytes until actively closed;
(2) older signed otherwise valid CRL accepts the previously revoked cert if
restored, demonstrating why signature validation alone does not provide
rollback protection; (3) OpenSSL verifies current CRL signature and rejects
wrong CA, stale CRL (client cert still valid), and insufficient remaining
server certificate life. No listener or installed gateway.

Actual #133 ASGI session fixture verifies two issued cookies, logout revokes
only its own cookie, old signing secret and password replaced in process
reject old cookies/old password without deleting or altering session DB
before fresh login; new login succeeds; restoring old secret alone permits
stolen token again. It runs exact source 7c1c0ec0c1daab033c0d58c7c2d83200e4261c49
with clean relevant modules and temporary synthetic DB, available FastAPI
0.141.1 (not locked 0.168.4); independent ASGI evidence, not a completed
rotation/restart, Nginx integration or dependency-pinned suite. No network.

Current source-only synthetic TLS/ASGI checks cannot prove atomic publication,
actual CRL propagation/reload, full old-worker termination, permanent renewal
scheduling, device credential enrollment, exact domain/DNS or physical
Safari/Home Screen mTLS. The Timeweb DNS/registration, owner approvals,
independent recovery console/device, secure CA/spare handling and real
iPhone acceptance are required before production. If standalone mTLS doesn't
work without weakening policy, refuse launch and investigate supported
alternatives, not switch off first-factor checks.

Primary documentation:
- https://nginx.org/en/docs/control.html
- https://nginx.org/en/docs/ngx_core_module.html
- https://docs.openssl.org/master/man1/openssl-crl/
- https://eff-certbot.readthedocs.io/en/stable/using.html
- https://letsencrypt.org/docs/challenge-types/
- https://support.apple.com/en-us/101593
- https://support.apple.com/guide/deployment/distribute-certificates-depcdc9a6a3f/1/web/1.0
