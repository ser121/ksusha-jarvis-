# First-stage #125 sandbox — prepared, not authorized or deployed

The frozen release is commit
`0d8fb3ce698ea190768bd3fb29d3a17e10adffe8` (PR #125). This template is
deliberately separate from that release's image and from any existing VPS
Compose configuration. It is not a script that starts or changes the server.
It does not open a port, install a worker, use a provider or import data.

## Phase 0 — owner input and separate approval

The existing SSH connectivity probe is not permission to inspect or deploy.
Use the owner's approved read-only inventory first. Check architecture
(linux/amd64), Docker/Compose version and supported flags, capacity for old
image plus new image, private backups, restored copies, and temporary
staging. Identify all existing workloads, mounts, databases and proxy; no
private values or full docker inspect output. Stop if the current
installation, existing writer, backup completeness, resource reserve or
ownership is uncertain. Do not change working VPS, access or billing.

Obtain explicit owner approval for the next exact operation before it is
performed. Preserve the running image and configuration locally in a
protected location; backup all real stores after an agreed writer-quiescence
window and independently verify restoration to a separate private location.
Do not restore the browser session store as an active allowlist.
No real backup is demonstrated by this template.

## Phase 1 — private fresh synthetic startup

Use only the exact independently verified saved ZIP for #125. Its archive
SHA-256 and manifest SHA-256 are in the release evidence; the independent
offline verifier must pass before any permitted image loading. Compare
the resulting local image ID and platform with the expected record:
`sha256:19f6349894625885b65c3f88adaa26005cca0649d277afa89fdd1cfff97e3f0e`,
linux/amd64. If a target Docker image store represents the verified OCI
index differently, stop and explicitly reconcile the verified platform
manifest/config instead of accepting an unknown image. Never pull a
tag from a registry or rebuild in this phase.

Template: [deploy/k01-stage-125.compose.yml](../deploy/k01-stage-125.compose.yml).

- Select a new unique stage-instance suffix, and confirm the resulting
  project, its private volume and container names do not already exist.
  Do not reuse the working project, any existing stage, any external volume,
  any production directory or any prior login/session secret.
- Provide the approved CPU/memory limits and independent private synthetic
  password (>=16 characters) and session signing secret (>=32 characters)
  using a protected mode-0600 operator environment file, never in Git, chat,
  terminal history or logs. Do not print a Compose config containing secrets.
  Use quiet validation only after approval. No default credentials exist.
- The Compose file uses `pull_policy: never`, `network_mode: none`, no
  published ports, no external volume, no bind mount, one private namespaced
  fresh volume, read-only image, non-root UID, no new privileges, no
  capabilities, bounded resources, no restart policy, and explicit blank or
  disabled CORE, VOICE and staged-plan execution settings.
- No command is run automatically by this document. Only after owner
  review of the inventory, exact target stage, image/volumes and resource
  budget may the operator validate and start the stage.
- Check health from inside the container loopback only; expected healthy
  and `ai_configured=false`. Verify auth (401 unauthenticated), no-store,
  login/logout, synthetic memory persistence after a deliberate staged
  container recreation, private isolated backup/restore and safe task
  queue. Do not send real text, credentials, microphone audio or enable
  any external provider. No automatic worker.
- A mismatch or failed health/auth/backup/resource check stops acceptance.
  The original workloads remain untouched. Keep the fresh stage volume
  for review; do not delete any data or run broad cleanup.

This phase intentionally cannot be opened from an iPhone. A second,
separately approved staging route will need an exact private HTTPS proxy
design after inventory, including shared login throttling, certificates,
same-origin routing and session protection. One permitted CORE request
is a separate approval after subscription/limit/expiry are checked.
Do not enable networking, provider credentials, external voice or
change production routing by editing this offline template.

## Rollback and promotion gates

Before any later route switch, verify original image and configuration
are available and original data preserved; review exact migration targets,
verified source and restored data checks, and health/auth. Initially keep
new writes and worker disabled under an agreed window. If failure occurs,
revert the agreed route to original image/config/data without overwriting
source or backup, recheck health/auth; keep traffic closed if rollback
fails. If new writes already occurred, never blindly revert a database:
stop and explicitly reconcile/version the data with owner approval.
Every production switch, restore/write, or removal needs its own
authorization. Work on the isolated stage does not authorize promotion.

## Test status

This is a concrete deny-by-default Compose preparation, not a confirmed
Compose run. Unit contract tests check its structure and frozen tag. The separate GitHub-hosted candidate runner attempts quiet Compose syntax validation with synthetic configuration if Compose is available; no launch or pull. Actual target Compose validation/start/recreate, sizing and volume ownership must still be proven on the separately approved stage.
