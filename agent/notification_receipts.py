"""Pure owner-reviewed terminal-event receipt drafts, never inbox or delivery."""
from datetime import datetime
import hashlib
import json
import re
import sys
import uuid

MAX_REQUEST_BYTES=128*1024
MAX_RECEIPTS=256
MAX_PAGE={"ordinary_v3":20,"staged_v5":8}
OUTCOMES={"ordinary_v3":{"succeeded","failed","cancelled"},
          "staged_v5":{"tool_succeeded","tool_failed","interruption_resolved"}}
KIND="k01-terminal-receipt-draft"
DIGEST=re.compile(r"[0-9a-f]{64}",re.ASCII)
STAMP=re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}\+00:00",re.ASCII)


class ReceiptConflict(ValueError):
    """Fixed refusal code; no payload, identifiers or path echo."""


def _exact(value,fields):
    return type(value) is dict and set(value)==fields


def _digest(value):
    return type(value) is str and DIGEST.fullmatch(value) is not None


def _uuid(value):
    if type(value) is not str or len(value)!=36:return False
    try:return str(uuid.UUID(value))==value
    except ValueError:return False


def _stamp(value):
    if type(value) is not str or STAMP.fullmatch(value) is None:return False
    try:return datetime.fromisoformat(value).isoformat(timespec="microseconds")==value
    except ValueError:return False


def _scope(value):
    if type(value) is not dict or not _uuid(value.get("source_id")):
        raise ReceiptConflict("invalid_scope")
    kind=value.get("kind")
    if kind=="ordinary_v3" and _exact(value,{"kind","source_id"}):return value
    if (kind=="staged_v5" and _exact(value,{"kind","source_id","plan_id","intent_sha256"})
            and _uuid(value["plan_id"]) and _digest(value["intent_sha256"])):return value
    raise ReceiptConflict("invalid_scope")


def _event(value,kind):
    if type(value) is not str or len(value)>80:
        raise ReceiptConflict("invalid_event_id")
    parts=value.split(":")
    if len(parts)!=2 or not _uuid(parts[0]) or parts[1] not in OUTCOMES[kind]:
        raise ReceiptConflict("invalid_event_id")
    return parts[0]


def _canonical(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":")).encode("ascii")


def _snapshot(scope,rows):
    data={"format_version":1,"kind":KIND,"scope":scope,
          "receipts":sorted(rows,key=lambda row:row["event_id"])}
    return {**data,"snapshot_sha256":hashlib.sha256(_canonical(data)).hexdigest()}


def _receipt_rows(prior,expected,scope):
    if prior is None:
        if expected is not None:raise ReceiptConflict("prior_digest_mismatch")
        return {}
    if (not _exact(prior,{"format_version","kind","scope","receipts","snapshot_sha256"})
            or type(prior["format_version"]) is not int or prior["format_version"]!=1
            or prior["kind"]!=KIND or _scope(prior["scope"])!=scope
            or not _digest(expected) or not _digest(prior["snapshot_sha256"])
            or type(prior["receipts"]) is not list or len(prior["receipts"])>MAX_RECEIPTS):
        raise ReceiptConflict("invalid_prior_snapshot")
    rows={};tasks=set()
    for row in prior["receipts"]:
        if not _exact(row,{"event_id","finished_at","acknowledged_at"}):
            raise ReceiptConflict("invalid_prior_receipt")
        task=_event(row["event_id"],scope["kind"])
        if (task in tasks or not _stamp(row["finished_at"]) or not _stamp(row["acknowledged_at"])
                or row["finished_at"]>row["acknowledged_at"]):
            raise ReceiptConflict("invalid_prior_receipt")
        tasks.add(task);rows[row["event_id"]]=row
    canonical=_snapshot(scope,list(rows.values()))
    if canonical!=prior or canonical["snapshot_sha256"]!=expected:
        raise ReceiptConflict("prior_digest_mismatch")
    return rows


def review_receipts(request,*,confirm=False):
    """Deduplicate an explicit selection on one caller-supplied scoped snapshot.

    No source authentication, queue reads, persistence or delivery. The
    supplied source UUID and digest are operator-managed scope labels.
    """
    if confirm is not True:
        raise ReceiptConflict("explicit_review_required")
    if (not _exact(request,{"format_version","scope","prior","expected_prior_sha256",
                           "observed","acknowledge_ids","acknowledged_at"})
            or type(request["format_version"]) is not int or request["format_version"]!=1):
        raise ReceiptConflict("invalid_request")
    scope=_scope(request["scope"]);kind=scope["kind"];stamp=request["acknowledged_at"]
    rows=_receipt_rows(request["prior"],request["expected_prior_sha256"],scope)
    if not _stamp(stamp) or any(row["acknowledged_at"]>stamp for row in rows.values()):
        raise ReceiptConflict("invalid_acknowledgement_time")
    observed=request["observed"];selection=request["acknowledge_ids"]
    if (type(observed) is not list or len(observed)>MAX_PAGE[kind] or
            type(selection) is not list or len(selection)>MAX_PAGE[kind]):
        raise ReceiptConflict("invalid_selection_bound")
    if kind=="staged_v5" and len(rows)>MAX_PAGE[kind]:
        raise ReceiptConflict("receipt_capacity_exceeded")
    known={_event(eid,kind):eid for eid in rows}
    page={}
    for event in observed:
        if not _exact(event,{"event_id","finished_at"}):
            raise ReceiptConflict("invalid_observation")
        eid=event["event_id"];task=_event(eid,kind)
        if eid in page or not _stamp(event["finished_at"]) or event["finished_at"]>stamp:
            raise ReceiptConflict("invalid_observation")
        if task in known and known[task]!=eid:
            raise ReceiptConflict("terminal_identity_conflict")
        if eid in rows and rows[eid]["finished_at"]!=event["finished_at"]:
            raise ReceiptConflict("terminal_identity_conflict")
        known[task]=eid;page[eid]=event
    if kind=="staged_v5" and len(known)>MAX_PAGE[kind]:
        raise ReceiptConflict("receipt_capacity_exceeded")
    selected=set()
    for eid in selection:
        _event(eid,kind)
        if eid not in page or eid in selected:
            raise ReceiptConflict("invalid_selection")
        selected.add(eid)
    new=selected-set(rows)
    limit=min(MAX_RECEIPTS,MAX_PAGE[kind]) if kind=="staged_v5" else MAX_RECEIPTS
    if len(rows)+len(new)>limit:
        raise ReceiptConflict("receipt_capacity_exceeded")
    for eid in new:
        rows[eid]={"event_id":eid,"finished_at":page[eid]["finished_at"],"acknowledged_at":stamp}
    seen=sum(eid in rows for eid in page)
    return {"snapshot":_snapshot(scope,list(rows.values())),
            "report":{"observed_terminal_metadata_count":len(page),
                      "owner_acknowledged_count":seen,"unacknowledged_count":len(page)-seen,
                      "new_receipt_count":len(new),"already_acknowledged_selected_count":len(selected)-len(new),
                      "queue_read":False,"persisted":False,"delivery_attempted":False,
                      "delivery_verified":False,"execution_enabled":False}}


def _pairs(pairs):
    out={}
    for key,value in pairs:
        if key in out:raise ReceiptConflict("invalid_body")
        out[key]=value
    return out


def _reject(_):
    raise ReceiptConflict("invalid_body")


def parse_request(raw,*,confirm=False):
    if type(raw) is not bytes or len(raw)>MAX_REQUEST_BYTES:
        raise ReceiptConflict("invalid_body")
    try:
        value=json.loads(raw.decode("utf-8",errors="strict"),object_pairs_hook=_pairs,
                         parse_constant=_reject,parse_float=_reject)
    except (ValueError,TypeError,OverflowError,RecursionError):
        raise ReceiptConflict("invalid_body") from None
    return review_receipts(value,confirm=confirm)


def main():
    if sys.argv[1:]!=["--confirm-reviewed"]:
        sys.stderr.write("Terminal receipt draft refused: explicit_review_required\n")
        return 2
    try:
        result=parse_request(sys.stdin.buffer.read(MAX_REQUEST_BYTES+1),confirm=True)
    except ReceiptConflict as error:
        sys.stderr.write("Terminal receipt draft refused: "+error.args[0]+"\n")
        return 2
    sys.stdout.buffer.write(_canonical(result)+b"\n")
    return 0


if __name__=="__main__":
    sys.exit(main())
