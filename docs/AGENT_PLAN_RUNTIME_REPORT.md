# Explicit staged-plan terminal outcome report

The existing `/agent/plan-runtime/status` continues to provide all step
states and timestamps; its response format and the ordinary queue and
notification endpoints are unchanged.

`POST /agent/plan-runtime/report` is a separate **read-only owner request**
for stable terminal event metadata of one exact staged v5 plan. It uses
the existing default-off runtime bridge, exact private-copy/path/alias
checks, bounded operation gate, owner key/session authentication,
`Cache-Control: no-store`, strict 1 KiB JSON body and no query string.

Request body (identity from the reviewed plan):

```json
{"plan_id":"<canonical plan UUID>","intent_sha256":"<reviewed digest>"}
```

Works in explicitly configured observe or confirmed mode; disabled mode,
wrong intent and unavailable/corrupt/aliased storage are refused by the
same guards. It never activates, starts a tool, changes read/unread
state, resolves a claim, retries, or sends a notification.

Response contains `plan_id`, `activated_at` (or null), `events` (at most
eight), and counts keyed by the exact outcome enums below. Events are
derived from durable execution rows, sorted by terminal UTC timestamp,
then step ID. The stable event ID is `<task UUID>:<outcome>`, enabling a
future client to deduplicate repeat observations and restored copies.
There is no delivery, unread, acknowledgement or push state.

Each event exposes only event/step/task ID, terminal status, fixed
outcome enum, start and terminal UTC timestamps, and a
`tool_attempt_finished` boolean:

* `tool_succeeded` (`succeeded`, true): a tool attempt finished successfully.
* `tool_failed` (`failed`, true): a tool attempt ended in recorded failure.
* `interruption_resolved` (`failed`, false): the owner explicitly resolved
  an interrupted running claim. The terminal timestamp is the **resolution
  time**, not evidence that a tool finished.

Unactivated, queued and unresolved running steps do not create events.
The report contains no tool arguments, memory query, result, raw error
code, path or external data. Existing semantic journal verification
still validates the private staged data internally; only safe fixed
metadata is projected to the owner.

This is not ordinary task notifications, an operating-system alert,
automatic polling, a background service, or deployment. No persistent
acknowledgement state is added. An actual production configuration and
device notification integration remain explicit separate owner work.
