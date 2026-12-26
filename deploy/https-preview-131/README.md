# Temporary HTTPS preview for frozen #131 — SOURCE ONLY / DO NOT LAUNCH

The owner reported successful offline Docker testing of #131 and a failed
browser session on HTTP via an iPhone SSH forward. The old stage stays
untouched. This alternative preview design is not an installation approval,
not the new development candidate image, and not a production route.

## Required gate: existing trusted certificate and route

The proposal connects only through a dedicated IPv4 loopback relay and an
existing approved SSH forward. The server certificate must already be valid
for the **exact browser origin `https://127.0.0.1:18132`**, unexpired and
trusted both by the host and iPhone. The common public HTTPS certificate for a
VPS hostname does not match the loopback IP. No assertion that a suitable
certificate exists. If it does not, the preflight refuses before any Docker
operation: do not install a new root, accept a warning, downgrade HTTP cookie
protection, or copy a production private key to make this step pass. Do not
share certificate keys, passwords, cookies or environment contents in chat.

A separate existing trusted hostname/reverse proxy may be the more practical
next design for stable iPhone access, but its identity, topology, reachability,
certificate, privacy and allowed access must be reviewed and approved first.
No DNS, TLS trust, proxy, firewall, SSH service or public ingress changes are
part of this proposal. No paid service or external AI call.

## Prepared scope

Fresh named synthetic project/volume, exact already-loaded frozen image #131,
no Docker pull or build, `network_mode: none`, no published Docker ports,
fixed non-root UID, readonly filesystem, CPU/RAM/PID limits, no real data or
provider/token. Dedicated TLS files are read-only and must already exist
with approved permissions, and the launcher does not change mode/ownership or
create credentials. Host relay is loopback-only, bounded 12 clients / 16 MiB
per direction / 30s idle; relay deadline 480s, independent container timeout
600s (TERM then KILL after 5s), no restart policy. The launcher checks ownership,
image IDs, source hashes and runtime isolation before start; after completion
it stops only the exact new container and checks previous container identities.
No deletion or cleanup of existing projects. An unplanned error requires
manual inspection, not a blind retry. Even a successful run would not persist
through iOS suspending Termius: iOS can disconnect the SSH tunnel; the fixed
server deadline remains. No unsupported promise of background connectivity.

The `--preflight-only` mode is source-only certificate/kit review: no Docker
or network calls, requires private directory/inputs and existing host trust.
Do not supply an approval flag merely to test preflight. Executing the full
launcher requires a distinct explicit owner approval, confirmed iPhone trust,
exact hashes and a reviewed fresh directory/volume. No execution commands for
installation are authorized by this document.

## Evidence and limits

Local fixture tests exercise refusal without approval or certificate,
synthetic manifest/HostConfig mutation refusals, correct Docker CPU field,
and exact production/prior-stage fingerprint template. Containers without a
healthcheck report `none` (including stopped prior stages); a non-null
health object missing `Status` still fails in the Docker template. The shared Go template regression runs
only when the real Go toolchain is available; local source assertions do not
replace that test. Bounded byte pump, path refusal and cleanup ordering; GNU timeout test observed
exit 124. Actual #131 Uvicorn TLS over Unix socket could not execute because
AF_UNIX socket creation is forbidden in the isolated developer executor. No
Docker daemon is available there; full launcher, live forward, physical iPhone
and auto-stop of target containers **not verified**. Separately, the integrated
app passed real local TLS/TCP in Chromium at three mobile viewport sizes with
trust only in disposable test NSS state and certificate error bypass disabled;
this validates cookie behavior, **not** the UDS relay/target installation.

See [checkpoint](../../docs/CHECKPOINT_2026-12-27_0129.md).

Optional exact #131 `K01-https-131-asgi-smoke.py` has separately passed the
actual ASGI app contract with synthetic credentials (no socket listener):
Secure/HttpOnly/Strict cookie, HTTPS GET session, HTTP cookie withheld,
voice disabled, logout, and independently verified synthetic certificate
SAN/chain; untrusted CA and wrong name refused. The accompanying
`K01-https-131-uds-smoke.py` is an unexecuted real-transport test due to the
AF_UNIX guard described above. These two source-only fixtures require an
independent exact #131 checkout and `--synthetic-only`; never copy them,
fixture credentials, or certificates to production.

Primary references: [Apple app background execution](https://developer.apple.com/documentation/xcode/configuring-background-execution-modes),
[Apple certificate trust on iOS](https://support.apple.com/en-us/102390).
