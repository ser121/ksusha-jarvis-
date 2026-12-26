"""Pure bounded canonical reviewed-plan artifact transport, never staging or execution."""
import argparse
import json
import re
import sys

from agent.plans import InvalidPlan, MAX_PLAN_BYTES, parse_plan_draft, validate_plan_draft

MAX_ARTIFACT_BYTES=MAX_PLAN_BYTES+512
KIND="k01-plan-draft"
ARTIFACT_FIELDS={"artifact_version","kind","intent_sha256","draft"}
DIGEST=re.compile(r"[0-9a-f]{64}",re.ASCII)


class InvalidArtifact(ValueError):
    """Fixed diagnostic codes; never private plan content."""


def _canonical(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":")).encode("ascii")


def _expected(digest):
    if type(digest) is not str or DIGEST.fullmatch(digest) is None:
        raise InvalidArtifact("invalid_expected_digest")


def _artifact(preview):
    raw=_canonical({"artifact_version":1,"kind":KIND,"intent_sha256":preview["intent_sha256"],
                    "draft":preview["draft"]})+b"\n"
    if len(raw)>MAX_ARTIFACT_BYTES:
        raise InvalidArtifact("artifact_too_large")
    return raw


def export_artifact(raw_draft, *, expected_digest):
    """Validate a reviewed draft and emit canonical envelope bytes only."""
    _expected(expected_digest)
    try:preview=parse_plan_draft(raw_draft)
    except (InvalidPlan,ValueError,TypeError,RecursionError,OverflowError):
        raise InvalidArtifact("invalid_draft") from None
    if preview["intent_sha256"]!=expected_digest:
        raise InvalidArtifact("reviewed_digest_mismatch")
    return _artifact(preview)


def verify_artifact(raw, *, expected_digest):
    """Verify exact bytes, strict schema, canonical plan and independent digest."""
    _expected(expected_digest)
    if type(raw) is not bytes or len(raw)>MAX_ARTIFACT_BYTES:
        raise InvalidArtifact("invalid_artifact_body")
    try:
        # Project strict parser: no duplicate keys, nonfinite values, invalid
        # Unicode or unpaired surrogates. No store instance is constructed.
        from memory.sqlite_store import strict_json_loads
        data=strict_json_loads(raw.decode("ascii",errors="strict"))
        if (type(data) is not dict or set(data)!=ARTIFACT_FIELDS
                or type(data["artifact_version"]) is not int or data["artifact_version"]!=1
                or data["kind"]!=KIND or type(data["intent_sha256"]) is not str
                or DIGEST.fullmatch(data["intent_sha256"]) is None):
            raise InvalidArtifact("invalid_artifact")
        preview=validate_plan_draft(data["draft"])
    except InvalidArtifact:
        raise
    except (InvalidPlan,ValueError,TypeError,RecursionError,OverflowError):
        raise InvalidArtifact("invalid_artifact") from None
    if data["intent_sha256"]!=expected_digest or preview["intent_sha256"]!=expected_digest:
        raise InvalidArtifact("reviewed_digest_mismatch")
    # Canonical envelope includes one final LF. Reject equivalent but
    # noncanonical edits (spacing, sorting, offsets) rather than silently repair.
    if _artifact(preview)!=raw:
        raise InvalidArtifact("noncanonical_artifact")
    return preview


def artifact_report(raw, *, expected_digest):
    preview=verify_artifact(raw,expected_digest=expected_digest)
    return {"status":"verified_artifact","artifact_version":1,"plan_id":preview["draft"]["plan_id"],
            "intent_sha256":preview["intent_sha256"],"step_count":len(preview["draft"]["steps"]),
            "enqueued":False,"execution_enabled":False}


def unpack_artifact(raw, *, expected_digest):
    preview=verify_artifact(raw,expected_digest=expected_digest)
    draft=_canonical(preview["draft"])+b"\n"
    if len(draft)>MAX_PLAN_BYTES:
        raise InvalidArtifact("draft_too_large")
    return draft


class _ArtifactArgumentParser(argparse.ArgumentParser):
    # argparse's default diagnostics interpolate invalid caller-supplied
    # arguments (which may be private text or a host path).
    def error(self, message):
        self.exit(2,"Plan artifact refused: invalid_cli_arguments\n")


def main():
    parser=_ArtifactArgumentParser(prog="python -m agent.plan_artifact",
                                   description=__doc__,allow_abbrev=False)
    parser.add_argument("action",choices=("export","verify","unpack"))
    parser.add_argument("--expect-digest",required=True,
                        help="independently reviewed SHA-256 (not read from artifact)")
    args=parser.parse_args()
    maxi=MAX_PLAN_BYTES if args.action=="export" else MAX_ARTIFACT_BYTES
    try:
        raw=sys.stdin.buffer.read(maxi+1)
        if args.action=="export":
            out=export_artifact(raw,expected_digest=args.expect_digest)
        elif args.action=="unpack":
            out=unpack_artifact(raw,expected_digest=args.expect_digest)
        else:
            out=_canonical(artifact_report(raw,expected_digest=args.expect_digest))+b"\n"
    except InvalidArtifact as error:
        parser.exit(2,"Plan artifact refused: "+error.args[0]+"\n")
    sys.stdout.buffer.write(out)


if __name__=="__main__":
    main()
