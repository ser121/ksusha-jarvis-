# K-01 certificate renewal candidate validator — source-only prototype

This is a nondeploying, in-memory verifier. It has no CLI, filesystem reader,
network, signing or publishing capability, no schedule, gateway process or
production integration. No user certificate/CA key/DNS/Timeweb/VPS was read
or changed; tests generate synthetic keys and certificates solely in process.
It uses cryptography 50.0.0 already present in the development environment
(with maintained X.509 server-chain verification). Nothing installed and no
dependency/runtime/permission changes made to K-01. It will refuse to import
if the required existing library/version is missing; a future approved
integration needs a pinned supported dependency and isolated tests.

## Contract

The pure validate(candidate, trust, previous, now, bootstrap_confirmed=False)
function accepts only explicit typed values from a future trusted caller:

- Candidate: positive generation, bounded canonical DER public server leaf,
  ordered tuple of 0–4 public intermediates, canonical signed public CRL,
  exactly sorted unique positive leaf serial allowlist (1–16). No private
  keys or file paths. Cert <=32 KiB each, CRL <=128 KiB, <=256 revoked serials.
- Trust: exact approved canonical lowercase ASCII dedicated DNS name (at
  least 3 labels, no wildcards/IP/URL/IDNA/special-use suffix), independent
  pre-approved server root public DER and SHA-256 pin, distinct offline
  client-only root public DER and SHA-256 pin. Root certs require CA/key
  usage, valid self-signature and time; client root must be direct CA with
  pathLen=0 and CRL-sign usage. Independent trust cannot be derived from a
  candidate, and this prototype does not authenticate the caller's pins.
- Previous: independently trusted stored generation floor, containing
  previous bundle/CRL/trust digests, CRL number, validated signed CRL issuance
  (`thisUpdate`) as whole-second UTC, allowed and revoked serial lists. This is
  a private metadata record; repr omits identities/digests and issuance time.
  The added issuance field is part of the prototype's floor contract. A prior
  shape without it is unsupported; there is no implicit migration or reset.
  No implicit initialization; only generation 1 with separately explicit
  bootstrap flag and no previous floor. Bootstrapping real existing state
  or claiming rollback detection with a caller-provided stale floor would
  be insecure. A real floor must be durably authenticated and protected
  separately from restorable app backups.
- Now: independently trusted UTC datetime, exact seconds, no implicit
  clock/network. Validation is relative to that time. A stale/rolled-back
  clock supplied by caller cannot be detected here; actual publisher must
  verify time and fail closed on uncertainty.

Validation:
- Exact dedicated server DNS SAN (single entry), trusted path in presented
  order, no missing/extra/duplicate intermediates, serverAuth verification,
  RSA 2048–4096 or supported NIST P curves, SHA-2 signatures only.
  Current server leaf, intermediate and both roots with >=24h remaining.
  Explicit root pin is an independent trust decision, not a demonstration
  of platform/iPhone trust. Prototype does not validate server private key
  pairing or actual client device certificate possession/enrollment.
- Signed full CRL from exact dedicated CA with exact authority key ID and
  CRL number. Verify its validity/time, >=24h remaining and total lifetime
  <=31 days; reject wrong issuer/signature, ambiguous/unsupported CRL
  extensions, delta/indirect/remove-from-CRL records, duplicate entries and
  inconsistent chronology (each revocation date must be no later than its
  signed CRL issuance; an InvalidityDate must not postdate that revocation).
  No weak hash algorithms. Do not silently drop prior revocations.
- Same generation accepted only with exactly identical valid floor/digest
  (no-op). Otherwise exact next generation required. CRL number may stay
  the same only with identical CRL bytes/serial inventory/issuance (e.g. server
  renewal). New CRL number and independently stored signed issuance cannot go
  backward; a strictly higher number may carry a changed valid inventory at
  the same whole-second issuance (X.509 time precision), but an unchanged
  number can never carry changed bytes. All prior revocations must remain.
  This issuance floor does not replace the independently trusted current clock. Removing a previously allowlisted device without a matching
  revocation is refused. No allowed serial may be in the CRL.
  A deliberately conservative bounded inventory eventually requires a
  separately reviewed CA rotation/archive policy; no automatic pruning.
  New allowlisted serial numbers are only candidate data, not permission
  to activate a new device. Owner approval is still required.

Returns validation status, generation, allowlisted/revoked counts, and a
next_floor object with its representation suppressed. Refusals use fixed
diagnostic codes, not domain names, cert bytes, keys or serials. This does
not authorize activation. For audit output use only status/version/counts,
not dataclasses.asdict or raw floor/objects.

## Evidence

12/12 synthetic in-memory tests, including exact bootstrap/replay, server
renewal preserving unchanged CRL, valid ordered chain, refusal of missing/
unused/wrong chain, wrong/multiple/wildcard SAN, wrong EKU, expired/not-yet-
valid/short cert and CRL, wrong issuer/signature, delta/duplicates, revoked
allowlist, serial removal without revocation, conflict/rollback/missing
prior floor, bounds and redacted errors. Independent source review reproduced
signed revocation after CRL issue, backward issue time at a higher CRL number,
and two real X.509 parser exceptions escaping the fixed refusal boundary
(unsupported certificate version and unsupported GeneralName). The revised
synthetic fixtures cover these refusal cases, a valid same-second higher CRL
number, malformed issuance floor, and both actual parser failures returning
only `CERT_OR_CRL_INVALID`.

Test uses ephemeral generated in-process synthetic identities only; there
is no production CA issuance, local certificate file, trust installation,
socket, provider call or new dependency. It does not prove atomic disk
publication, actual Nginx CRL reload/old-worker shutdown, server key pair,
scheduled renewal, browser/system CA trust, lost-device recovery or physical
Safari/PWA mTLS. Those are separate owner-approved gates. In particular,
a correctly issued new certificate/CRL does not terminate an old TLS
connection. See the separate recovery review artifact for that fixture.

Any real deployment/renewal mechanism must retain the latest independently
protected floor and clock, verify cert/key files and private modes, validate
approved host and device identities, atomically publish one generation,
close old processes for revocation, verify live gateway and negative
authorization tests, and fail closed. No auto-publication here.
