# AGENT in-app terminal-event feed

`GET /agent/notifications/page?filter=all` is an authenticated owner-only,
no-store observation of the existing durable AGENT v3 task queue. It is
not a second reminder list: the existing reminder endpoint supplies
reminder-specific text/due times; this feed covers terminal outcomes for
all supported tools, including reminders, without exposing that text.

Each terminal task contributes exactly one event key of the form
`<task UUID>:<status>`. Status is `succeeded`, `failed` or `cancelled`; a
failed outcome also includes an explicitly owner-marked interrupted job
but does not expose its internal error code. It does not imply that
a worker is currently running or that an owner has been notified.

Records contain only event key, task UUID, allowed tool enum, terminal
status and canonical UTC completion timestamp. No task arguments,
results, exception messages, reminder text, or private memory are read
or transmitted by the projection. Nonterminal queued/running jobs do
not create events.

* Filters: `all` (default), `succeeded`, `failed`, `cancelled`.
* The response includes availability, staging/migration status, schema
  version, filter, exact supplied cursor, next cursor, bounded items and
  observation time. There is no claimed unread/delivery state.
* Newest completion first, with descending immutable UUID as a
  deterministic tie-breaker. At most 20 events per page. Pass
  the exact URL-encoded `next_after` value as `after`, together with the
  same filter. Refresh the first page to see newly completed tasks.
  Pages are observations of live durable rows, not a held historical
  snapshot; deduplicate by event key across refreshes and restarts.
* A v0/v2 queue reports migration required; it is not upgraded. Missing,
  malformed, aliased or unsupported storage, invalid terminal metadata,
  or an exhausted SQLite observation budget returns a generic 503
  without partial events. Noncanonical or mismatched cursors return 422.

The feed uses the existing read-only v3 snapshot/alias/standalone
rollback-journal guard and bounded SQLite progress budget, with no
implicit queue migration, creation, or change. No worker starts from
this request. No durable read/acknowledgment state, push notification,
real operating-system delivery, external messages, background execution,
provider call, purchase or server deployment is implemented here.
Persistent acknowledgement, if later requested, must use separate
approved schema staging, backups and verification. Device delivery and
worker deployment require explicit separate integration and consent.
