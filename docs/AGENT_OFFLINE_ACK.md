# Explicit isolated v3 terminal acknowledgement store

This source-checkout-only command is a local operator prototype for
persistent acknowledgements of the existing v3 terminal feed. Unlike
the pure receipt draft, the explicit command records an acknowledgement
in its own private SQLite ledger. It is not enabled by default, is
excluded from the deployed image, and adds no HTTP route, PWA unread
state, runtime permission, worker, OS notification, push or provider.
Nothing is acknowledged merely by reading a feed or inspecting a ledger.

## Local operator workflow (synthetic isolated copy only)

Select an existing, separately approved staged **v3** queue in its
own private owner-controlled POSIX directory and another existing
private directory (0700) for the new ledger. Both must be outside
ordinary configured AGENT/MEMORY/legacy/SESSION/budget/runtime-copy
directories and source checkout, and not under /data. Paths are absolute
and canonical, with no symlink or hardlink. Do not select real user
data or the working VPS.

```sh
python -m offline.notification_ack init \
  --queue /private/synthetic-queue/queue3.db \
  --ledger /private/synthetic-receipts/receipts.sqlite3 --confirm-init
```

This is the **only** operation that creates storage. It verifies the
existing v3 terminal feed and creates a new 0600 SQLite ledger plus
a 0600 empty stable `.ack.lock` companion, exclusively. Existing files,
old queue schemas, missing queues or paths, aliases and unreviewed
sidecars are refused. No source file or worker state is modified.

After explicitly reviewing a terminal event from the current existing
metadata feed, copy exactly its `event_key` and canonical `finished_at`.
For a page other than the first also supply the exact original
`--filter` and `--after` cursor. Example identifiers are illustrative:

```sh
python -m offline.notification_ack ack \
  --queue /private/synthetic-queue/queue3.db \
  --ledger /private/synthetic-receipts/receipts.sqlite3 \
  --event-key '00000000-0000-0000-0000-000000000001:succeeded' \
  --finished-at '2027-01-15T07:00:00.000000+00:00' --confirm-ack
```

The command acquires the existing private ledger lock, verifies the
actual current read-only v3 snapshot and reuses the bounded metadata
projection of the ordinary terminal feed. The exact key and completion
time must be present in that page; queued/running, unknown IDs, altered
timestamps and mismatched cursors cannot be acknowledged. If the event
moved to a different page, review the current page and use its cursor.
No arbitrary task payload or profile is accepted. The read-only queue
transaction stays open across the separate ledger transaction.

A new receipt records only event key, finished timestamp and first
acknowledgement UTC timestamp. The same key and completion time, when
explicitly reviewed again, return the original persisted receipt with
`already_acknowledged`; no duplicate or timestamp rewrite. Conflicting
terminal state/time for an acknowledged task is refused. The local
clock cannot precede the terminal time, ledger creation or prior
acknowledgements. There is no automatic retry.

Explicit inspection shows stored metadata only:

```sh
python -m offline.notification_ack inspect \
  --queue /private/synthetic-queue/queue3.db \
  --ledger /private/synthetic-receipts/receipts.sqlite3 --confirm-read
```

The ledger is bounded to 256 receipts, 256 KiB SQLite and 512 KiB own
rollback journal. Exact schema and quick check, canonical UUID/UTC,
immutable source and receipt triggers, unique event/task identities,
mode=rw only on the already-existing ledger and EXTRA synchronous
transaction are verified. No auto migration/eviction/requeue, no
ledger or lock creation from ack/inspect. A nonblocking per-ledger
POSIX lock is never unlinked by the command. A competing operation
refuses without retry. A pre-existing journal/WAL/SHM is refused rather
than repaired; recover ambiguous state separately. An interrupted init
may leave an incomplete ledger/lock pair; no automatic cleanup.

The source binding is a SHA-256 of its canonical local path and exact
device/inode identity. It permits new terminal rows in the same
isolated queue, but refuses a different path, copied or replaced inode.
It is not a signature, an immutable content hash, or proof of human
identity; the trust boundary is the locally authorized OS owner, stable
private directories, and no concurrently modifying unauthorized owner
or privileged process. Acknowledgement means an explicitly confirmed
operator receipt, **not** proof of reading or delivery. Returned
`persisted:true` describes stored ledger state, not that inspection
wrote anything. `queue_mutated:false`, `delivery_attempted:false`,
`delivery_verified:false`, `execution_enabled:false` remain explicit.

## Backup/recovery boundaries

This separate experimental ledger and lock are not part of MEMORY/
AGENT portable recovery bundles. No backup or restore is automated.
Before any approved real integration, design and verify a separately
quiesced private ledger backup/restore with its exact source identity,
permission checks and checksums; never copy a hot journal, delete a lock,
overwrite an existing ledger or automatically rebind restored receipts
to a different queue. If an acknowledgement result is uncertain,
inspect the existing ledger explicitly before another user-confirmed
attempt. No real data, deployment, account authorization, delivery,
OS permissions or mobile notification claims follow from the synthetic
tests. The ordinary terminal API remains read-only and unchanged in
shape; durable owner-authenticated application acknowledgement, backup
integration and actual iPhone delivery are separate approvals/gates.
