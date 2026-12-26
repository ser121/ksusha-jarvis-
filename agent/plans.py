"""Bounded deterministic draft validator for explicitly selected local read-only tools.

No queue or provider access, task execution, model planning, or persistent plan ID.
"""
import hashlib
import heapq
import json
import re
import sys

from agent.dependency_graph import canonical_id
from agent.queue_schema import CONTROL_TOOLS, PRIORITY_MAX
from agent.tasks import due_text
from agent.tools import ToolRegistry

MAX_PLAN_STEPS = 8
MAX_PLAN_BYTES = 24 * 1024
STEP_ID = re.compile(r"[a-z][a-z0-9_-]{0,31}",re.ASCII)
EXPLICIT_ISO = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])",re.ASCII)
PLAN_FIELDS = {"format_version","plan_id","steps"}
STEP_FIELDS = {"id","tool","arguments","due_at","priority","predecessor_ids"}


class InvalidPlan(ValueError):
    """Fixed diagnostic codes; do not include private input or provider errors."""

    def __init__(self,code):
        super().__init__(code)
        self.code=code


def _step_id(value):
    return type(value) is str and STEP_ID.fullmatch(value) is not None


def _due(value):
    if type(value) is not str or len(value)>64 or EXPLICIT_ISO.fullmatch(value) is None:
        raise InvalidPlan("invalid_due_at")
    try:
        return due_text(value)
    except (ValueError,TypeError,OverflowError):
        raise InvalidPlan("invalid_due_at") from None


def validate_plan_draft(data):
    """Normalize exact structured owner intent; return no execution permission."""
    if (type(data) is not dict or set(data)!=PLAN_FIELDS or
            type(data["format_version"]) is not int or data["format_version"]!=1 or
            not canonical_id(data["plan_id"])):
        raise InvalidPlan("invalid_plan")
    if type(data["steps"]) is not list or not 1<=len(data["steps"])<=MAX_PLAN_STEPS:
        raise InvalidPlan("invalid_step_count")
    registry=ToolRegistry()
    by_id={}
    for step in data["steps"]:
        if type(step) is not dict or set(step)!=STEP_FIELDS or not _step_id(step["id"]):
            raise InvalidPlan("invalid_step")
        if step["id"] in by_id:
            raise InvalidPlan("duplicate_step")
        if type(step["tool"]) is not str or step["tool"] not in CONTROL_TOOLS:
            raise InvalidPlan("unsupported_tool")
        if type(step["priority"]) is not int or not 0<=step["priority"]<=PRIORITY_MAX:
            raise InvalidPlan("invalid_priority")
        if type(step["arguments"]) is not dict:
            raise InvalidPlan("invalid_arguments")
        try:
            args=registry.validate(step["tool"],step["arguments"])
            if "query" in args:
                query=args["query"]
                if len(query.encode("utf-8"))>640 or any(ord(char)<32 or ord(char)==127 for char in query):
                    raise ValueError("Invalid query")
        except (ValueError,TypeError,UnicodeError):
            raise InvalidPlan("invalid_arguments") from None
        predecessors=step["predecessor_ids"]
        if (type(predecessors) is not list or len(predecessors)>=MAX_PLAN_STEPS
                or not all(_step_id(p) for p in predecessors)
                or len(set(predecessors))!=len(predecessors) or step["id"] in predecessors):
            raise InvalidPlan("invalid_dependencies")
        by_id[step["id"]]={"id":step["id"],"tool":step["tool"],"arguments":args,
                          "due_at":_due(step["due_at"]),"priority":step["priority"],
                          "predecessor_ids":sorted(predecessors)}
    # Stable deterministic topological ordering (not a promise of worker order).
    indegree={}
    successors={name:[] for name in by_id}
    for name,step in by_id.items():
        parents=step["predecessor_ids"]
        if any(parent not in by_id for parent in parents):
            raise InvalidPlan("unknown_dependency")
        indegree[name]=len(parents)
        for parent in parents:
            successors[parent].append(name)
    ready=[name for name,degree in indegree.items() if degree==0]
    heapq.heapify(ready)
    execution_order=[]
    earliest={}
    while ready:
        name=heapq.heappop(ready)
        step=by_id[name]
        execution_order.append(name)
        earliest[name]=max((step["due_at"],*(earliest[parent] for parent in step["predecessor_ids"])))
        for successor in successors[name]:
            indegree[successor]-=1
            if indegree[successor]==0:
                heapq.heappush(ready,successor)
    if len(execution_order)!=len(by_id):
        raise InvalidPlan("dependency_cycle")
    canonical={"format_version":1,"plan_id":data["plan_id"],
               "steps":[by_id[name] for name in sorted(by_id)]}
    digest=hashlib.sha256(json.dumps(canonical,ensure_ascii=True,sort_keys=True,
                                    separators=(",",":")).encode("ascii")).hexdigest()
    return {"status":"validated_draft","enqueued":False,"plan_enqueue_supported":False,
            "intent_sha256":digest,"draft":canonical,
            "topological_order":execution_order,
            "earliest_eligible_at":{name:earliest[name] for name in sorted(earliest)}}


def parse_plan_draft(raw):
    """Strict bounded JSON input for the local CLI and owner HTTP preview."""
    if type(raw) is not bytes or len(raw)>MAX_PLAN_BYTES:
        raise InvalidPlan("invalid_body")
    try:
        # Reuse project strict duplicate/Unicode/non-finite JSON rejection;
        # this utility never opens a memory or queue store.
        from memory.sqlite_store import strict_json_loads
        data=strict_json_loads(raw.decode("utf-8",errors="strict"))
    except (ValueError,TypeError,RecursionError,OverflowError):
        raise InvalidPlan("invalid_body") from None
    return validate_plan_draft(data)


def main():
    """Explicit local validation, reading only a bounded JSON document on stdin."""
    if len(sys.argv)!=1:
        sys.stderr.write("Usage: python -m agent.plans < plan.json\n")
        return 2
    try:
        preview=parse_plan_draft(sys.stdin.buffer.read(MAX_PLAN_BYTES+1))
    except InvalidPlan as error:
        sys.stderr.write("Invalid plan draft: "+error.code+"\n")
        return 2
    sys.stdout.write(json.dumps(preview,ensure_ascii=True,sort_keys=True)+"\n")
    return 0


if __name__=="__main__":
    sys.exit(main())
