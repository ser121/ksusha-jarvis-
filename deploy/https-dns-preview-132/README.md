# K-01 DNS-01 HTTPS preview — SOURCE ONLY / НЕ ЗАПУСКАТЬ

Independent fork of #132 source-only preview template (base checkout
66143659eed9b3fa1e11e3f92941efc23bee8382), including audit's corrected Docker
production fingerprint. It targets the verified frozen #132 image (not installed), not #131 or
production. An approved verified offline #132 image load is a separate gate;
the launcher refuses absent or mismatched images and never loads/pulls/builds.
Original projects and templates remain untouched.

## Route and approval gates

Choose a neutral dedicated subdomain of a domain you already own and control.
No domain ownership or DNS route is assumed. The name is public metadata in
DNS and Certificate Transparency; separately approve that publication before
issuance. Let's Encrypt DNS-01 is free but domain/DNS hosting may not be.
Manual DNS-01 uses a TXT record at _acme-challenge.<name>; it does not require
an exposed HTTP/HTTPS app port. Use an already trusted certificate covering
exactly that hostname only. No wildcard, CN fallback, other SAN, IP certificate,
self-signed certificate, test CA, or new trust root.

For future owner-reviewed configuration (not an instruction to apply now):
the dedicated DNS A record should resolve to 127.0.0.1, without a proxy or
public VPS address. Leave AAAA absent: this variant only supports IPv4.
The existing approved Termius local forwarding path is local port 18132 to
the remote VPS loopback 127.0.0.1:18132; neither listener may be reachable
from LAN/public interfaces. Safari would use https://<exact-name>:18132/
with its normal certificate trust and secure cookie. Never ignore certificate
warnings. Test actual iPhone resolution on Wi-Fi/mobile and ordinary network
configuration. Some resolvers reject loopback DNS responses as protection
against rebinding; this is a real blocker, not a reason to disable protection
or alter system-wide DNS. The owner must verify the route/trust. A DNS-only
test without a tunnel should not reach the application. Termius still may be
suspended by iOS; TLS fixes the origin/cookie problem, not background SSH.

## Source contract

The fixed directory is $HOME/k01-https-dns-preview-132-20261227, owner/private
0700. Three launch files need matching source digests and private mode 0600.
Separate pre-existing preview-only credentials and dedicated approved TLS
files must meet the existing mode/ownership requirements (TLS files fixed
container UID 10001, no symlinks or hardlinks). No creation, transfer,
permission broadening or private key generation is performed. Do not copy
production keys or send any credentials/.env contents to chat/GitHub.

Use only source review until distinct approval. The mandatory --fqdn option
accepts a canonical lowercase ASCII dedicated subdomain (at least three
labels, strict label lengths, no URL/IP/localhost/wildcard/trailing dot,
or special-use suffix). A preflight-only invocation accepts only --fqdn
and --preflight-only: it checks local kit, cert validity interval, exact
single DNS SAN and system trust chain with offline OpenSSL plus key pairing.
It makes no DNS, network, Docker or CA request. Ownership and the iPhone's
DNS/trust cannot be checked by this preflight. It refuses missing/untrusted
certificates and missing credentials without exposing their values.

A future full invocation will require all four independent explicit flags:
--approved-https-stage, --owner-dns-control-confirmed,
--iphone-dns-loopback-confirmed, --iphone-existing-trust-confirmed
as well as --fqdn. These are owner attestations, not automatic proof or actual
deployment authorization. No installation command is authorized by this
document. Runtime connects an AF_INET socket strictly to 127.0.0.1:18132,
doesn't resolve the FQDN locally or use proxies; HTTP Host and TLS SNI remain
the exact FQDN, normal hostname/chain validation is enabled, and actual peer
certificate must also contain exactly one matching DNS SAN. Foreign origin,
redirect, wildcard and multi-SAN peer are refused before credential transfer.
Custom TLS roots and SSL key logging variables are removed before launch.

Retains fresh named project k01-https-dns-preview-132-20261227 and fresh
private synthetic volume, network_mode:none, no Docker ports, no image
pull/build, fixed UID 10001, caps drop, read-only root, CPU/RAM/PID/timeout
limits, no external model/voice or real data. The old HTTPS and offline
stages are included in prior-project fingerprint checks. The host raw relay
binds only 127.0.0.1:18132; 480s/12 clients/16 MiB per direction/30s idle.
The independent container timeout is 600s, no restart. Launcher stops
only the exact new container and checks previous container identities.
No automatic deletion/retry.

## Evidence and limits

10 source-only synthetic tests passed: strict hostname/approval refusals;
actual OpenSSL synthetic cert SAN extraction and untrusted-chain refusal;
actual urllib request byte serialization with mocked transport; exact SNI,
Host, hardcoded loopback and non-resolving socket; incorrect peer SAN and
unsafe SSL context refusal; original isolated HostConfig mutation, timeout,
cleanup ordering, socket path and bounded relay tests. Temporary synthetic
certs were generated exclusively for local tests and discarded; not loaded
into any system/browser trust. No listener or real DNS/certificate issuance.
No Docker daemon, actual UDS, relay forwarding, target auto-stop or physical
Safari/iPhone validation. The separate #132 actual browser TLS/TCP tests
remain the only actual browser trust/cookie proof; they do not prove this
future DNS/Termius route.

Before any owner-approved preview, validate real A/AAAA route and chain,
source/cert/volume identity, no public listener, TLS health, no unauthorized
private records, authenticated GET /auth/session, disabled VOICE/AI, logout
and 401. On iPhone test the exact origin without warnings, switch
Termius to Safari, lock/unlock 30/60/120s, Wi-Fi/mobile, reconnect, PWA icon;
no automatic login replay after connection loss. When tunnel stops, app
must be unreachable from other devices, and target cleanup must preserve
the production and previous stage fingerprints. If any gate fails, stop
without retry or insecure fallback. No charges, DNS changes, VPS changes or
new permissions were performed.

References:
- https://letsencrypt.org/docs/challenge-types/
- https://eff-certbot.readthedocs.io/en/stable/using.html
- https://letsencrypt.org/docs/faq/
- https://letsencrypt.org/docs/staging-environment/
- https://thekelleys.org.uk/dnsmasq/docs/dnsmasq-man.html
- https://developer.apple.com/forums/thread/717396

Exact verified target #132: PR 132 commit 66143659eed9b3fa1e11e3f92941efc23bee8382,
OCI image index sha256:53398a04344ef5a3ab6d123a4a909646f9c90f31b4e12dd86ae5a53e18db582e,
config sha256:b3088413bcb32e534f45c5ba8f19d9616e8a927960b9f36dbf43e794f911039b.
Load/verify this exact image only after a distinct approval, not as part of this script.
Additional real loopback TLS test of the FQDN client's contract passed locally:
actual K-01 backend, ephemeral fixture certificate with exact DNS SAN,
strict SNI+Host, actual cookie-jar login/session/disabled voice/logout/401,
failed wrong hostname and untrusted default chain; DNS lookups blocked
in the test client. This is *not* actual DNS resolution/iPhone, a public CA
issuance, or the container UDS/relay verification. Twelve local tests passed (including the exact #132 image pin and source digests).
