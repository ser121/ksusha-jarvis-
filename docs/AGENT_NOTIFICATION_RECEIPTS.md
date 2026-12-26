# Explicit offline terminal-event receipt drafts

The existing v3 notification feed and staged-v5 terminal report are
read-only observations. This separate pure utility is a first
acknowledgement-state contract, not an inbox, a queue migration, an
HTTP route, a notification sender or an enabled AGENT tool.

It accepts only metadata explicitly supplied and reviewed by the owner.
It does not read or authenticate an actual event feed, open any
filesystem path, discover a queue, alter a task, authorize an action,
request OS permission, poll, contact a provider or deliver anything.
Only an explicit selected terminal event receives an owner-acknowledgement
receipt draft. Nonterminal queued/running states are not terminal events
and cannot be acknowledged through this contract.

## Manual offline workflow

An authorized operator chooses a private, stable source UUID for one
exact isolated source copy, and keeps it with that copy. This is a label,
not proof of source identity: never reuse a source UUID for a different
queue/copy. The ordinary v3 scope contains exactly
`{"kind":"ordinary_v3","source_id":"<uuid>"}`. The staged-v5 scope also
requires the exact reviewed plan ID and intent digest:
`{"kind":"staged_v5","source_id":"<uuid>","plan_id":"<uuid>","intent_sha256":"<sha256>"}`.

Manually copy only the stable identifier and canonical completion
timestamp from the already-reviewed terminal metadata. Map v3
`event_key` to `event_id`; staged-v5 reports already use `event_id`.
Never paste complete task records, arguments, results, reminder text,
errors, notes or private memory into this utility. The strict input
shape is:

```json
{
  "format_version": 1,
  "scope": {"kind":"ordinary_v3","source_id":"05afed1b-83e4-4ba2-a034-53085415b17a"},
  "prior": null,
  "expected_prior_sha256": null,
  "observed": [
    {"event_id":"00000000-0000-0000-0000-000000000001:succeeded",
     "finished_at":"2027-01-15T07:00:00.000000+00:00"}
  ],
  "acknowledge_ids": ["00000000-0000-0000-0000-000000000001:succeeded"],
  "acknowledged_at":"2027-01-15T07:10:00.000000+00:00"
}
```

These are synthetic examples only. Feed the reviewed request explicitly
to the local CLI:

```sh
python -m agent.notification_receipts --confirm-reviewed < reviewed-request.json
```

It emits an aggregate report and a canonical, sorted `snapshot` with
receipt IDs, finished timestamps, first owner-supplied acknowledgement
timestamps, exact scope and `snapshot_sha256`. It does **not** create
or overwrite a file. To carry the state across restart, the operator
must separately retain the snapshot privately and independently retain
its checksum; then explicitly supply the snapshot as `prior` and that
independently retained checksum as `expected_prior_sha256` in the
next reviewed request. The checksum is an integrity check, not a
signature, source provenance verification or authorization to mutate
the live queue. A new copy without prior metadata cannot claim prior
acknowledgements. Replaying a selected ID against the same snapshot
retains its first acknowledgement timestamp and produces no additional
receipt; supplying that ID with a changed completion time or a second
terminal outcome for the same task is refused.

The report's acknowledgement and unacknowledged counts apply only to
the explicitly supplied observed page, not to an unread inbox or all
tasks. `new_receipt_count` and `already_acknowledged_selected_count`
distinguish new selections from replay. `persisted:false`,
`queue_read:false`, `execution_enabled:false`,
`delivery_attempted:false` and `delivery_verified:false` are explicit:
no durable state was written by the utility, and it neither attempts
nor verifies delivery. These flags say nothing about delivery by other
systems. The timestamp is the owner-supplied review time, not
independent evidence of who saw an event or when it was actually
delivered. An interrupted staged step can be acknowledged as an
`interruption_resolved` terminal event without implying tool completion.

## Strict bounds and refusal

* Maximum 128 KiB UTF-8 request; exact fields; duplicate JSON keys,
  nonfinite numbers, floats, invalid UUID/digest/timestamp, malformed
  text and unexpected fields are refused.
* At most 20 observations/selections per v3 request, at most 8 per
  staged-v5 request. At most 256 v3 receipt entries (refuse overflow,
  never evict); staged-v5 at most 8 distinct task IDs, including
  previously acknowledged and currently supplied metadata.
* v3 terminal suffixes: `succeeded`, `failed`, `cancelled`; staged
  suffixes: `tool_succeeded`, `tool_failed`, `interruption_resolved`.
  Exact lowercase canonical UUIDs and UTC timestamps with six
  fractional digits and +00:00. Completion cannot postdate the review,
  and review time cannot precede previous acknowledgement timestamps.
* Selected IDs must belong to the supplied observed page. Repeated
  IDs within a single page or selection are rejected, as are conflicting
  status or timestamp, changed source scope, altered prior checksum,
  unsupported formats and path-like CLI arguments. Fixed diagnostic
  codes never echo user data. No implicit file access or persistence.

Synthetic unit tests and actual separate CLI subprocesses verify
idempotency, exact scope/digest, conflicts, capacity, no file/SQLite/
network calls, and no store changes. Durable application acknowledgement
still requires a separately approved isolated schema/recovery design
and UI integration. OS delivery, real notifications, deployment and
user/VPS changes are not enabled.
