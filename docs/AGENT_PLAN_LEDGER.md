# Explicit offline AGENT v4 plan ledger (candidate)

This is an isolated successor schema and local **staging-only** atomic
plan enqueue. The ordinary v0/v2/v3 TaskStore/API, local worker, status
page and release smoke assembly do not support v4. Do not point the
application or worker at a v4 file. Do not modify the working VPS.

## Operator workflow on synthetic or authorized offline copies only

1. Prepare and independently verify a v3 staged queue copy in a private
   owner-controlled directory, with a 0600 rollback-journal SQLite file.
2. Stage into an exclusively new separate path:
   `python -m agent.queue_controls --plans --source v3-copy.db --staging v4-copy.db`.
   The new destination parent must be an owner-controlled directory
   (not writable by group/others). Earlier v0/v2/v3 files remain unchanged. Configured runtime AGENT,
   MEMORY, legacy and SESSION destinations are not accepted as v4 staging.
3. Validate an owner-chosen plan with the existing
   `python -m agent.plans < plan.json` preview. Inspect the complete
   canonical plan, then explicitly confirm its exact digest:
   `python -m agent.plan_ledger --queue v4-copy.db --intent-sha256 <reviewed-digest> --confirm-staged-plan-enqueue < plan.json`.
   This writes only the selected existing offline v4 copy; it does not
   start or run a tool. Never use a configured runtime file, symlink,
   hardlinked file, WAL queue or a queue with worker companions.
4. Existing explicit memory recovery commands with the offline v4 copy
   export a format-5 bundle; verify and restore into a **new** directory.
   Restored v4 remains offline-only.

## Contract

The dedicated immutable journal binds a canonical plan UUID to exact
normalized intent JSON, SHA-256 digest and deterministic UUIDv5 step task
mapping. Owner confirmation includes the exact digest from preview.
Each plan has 1–8 selected `clock.now` / `memory.search_count` steps,
validated explicit times, priorities and in-plan DAG. A copy accepts at
most 128 plans and the existing global dependency edge limit of 1,000.

A single SQLite immediate transaction validates the existing staged
ledger and graph, then inserts the intent, all tasks, their mappings and
all dependency edges, or none. All new tasks are **queued and paused**.
An exact canonical retry of the same UUID/intent returns the same
mapping with `already_staged`; changed arguments, priority, due date,
steps or dependencies with the same UUID fail closed. No result or
argument is printed by the enqueue report. An error is not automatically
retried. Concurrent requests serialize in SQLite; no runner can consume
this queue.

The new task and dependency table names prevent a cached v3 writer
from mutating the successor. All ordinary runtime schema validators
refuse v4. Journal/mapping update, delete and replacement are guarded by
SQLite triggers; exact schema and semantic verification checks canonical
intent/digest, mapping, paused task content and edges, foreign keys and
graph limits. Deliberate same-owner raw database replacement/tampering
is outside this local trust boundary: triggers/checks are not
cryptographic authorization or protection from root.

Backup format 5 binds AGENT schema 4, exact plan/step counts, existing
status/control/dependency counts and file hashes. Manifest parsing is
strict (no duplicate keys or nonfinite values, max 64 KiB). Restore re-verifies
the copy and never overwrites an existing destination. Format 1–4
cannot masquerade as format 5; an older runtime cannot execute restored
v4 data. Existing plan intents contain owner-provided query text and must
remain private like existing task arguments; only aggregate counts are
printed in backup reports. No automatic migration, runtime activation,
API enqueue, provider, external tools or push notification is added.

Remaining work: independent runtime-v4 design and tests, explicit
owner approval for migration/activation, compatible worker claim/control
logic preserving immutable original intent, authenticated confirmation
API and UI, and verified Docker release integration. No production
deployment or execution is implied by a staged enqueue or restore.
