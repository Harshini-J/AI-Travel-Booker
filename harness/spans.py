"""Local JSONL span export. Each span references its original trace line by byte offset."""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import time
import uuid

_parent = ContextVar("travel_turn_span", default=None)


@contextmanager
def turn():
    token = _parent.set((uuid.uuid4().hex[:16], time.time_ns()))
    try:
        yield
    finally:
        _parent.reset(token)


def export(path, event, offset):
    kind = event["type"]
    end = time.time_ns()
    parent = _parent.get()
    root = parent and kind in {"reply", "error"}
    start = parent[1] if root else end - int((event.get("latency_s") or 0) * 1e9)
    if parent:
        start = max(parent[1], start)
    attrs = {k: event[k] for k in ("tool", "model", "purpose", "step", "cost_usd", "column",
             "terminal_reason", "action_class", "context_sha256", "input_estimated_tokens", "input_tokens", "budget") if k in event}
    if kind == "tool_call":
        attrs["tool"] = event.get("name")
    if kind == "model_call":
        attrs.update({f"usage.{k}": v for k, v in event.get("usage", {}).items()})
    attrs["trace_file"] = path.name
    attrs["trace_offset"] = offset
    if kind == "outside":
        attrs["untrusted_fields"] = ["text", "sender"]
    elif kind == "model_call":
        attrs["untrusted_fields"] = ["text", "tool_calls"]
    elif kind == "tool_call" and event.get("name") in {"read_thread", "list_threads"}:
        attrs["untrusted_fields"] = ["output"]
    span = dict(name=event.get("function", kind) if root else kind,
                traceId=hashlib.sha256(event["session_id"].encode()).hexdigest()[:32],
                spanId=parent[0] if root else uuid.uuid4().hex[:16],
                release=event.get("release"), session_id=event["session_id"],
                startTimeUnixNano=start, endTimeUnixNano=end, attributes=attrs,
                status={"code": 2 if kind == "error" or event.get("is_error") else 1})
    if parent and not root:
        span["parentSpanId"] = parent[0]
    target = path.with_name(path.name.removesuffix(".jsonl").removesuffix(".trace") + ".spans.jsonl")
    with target.open("a") as writer:
        writer.write(json.dumps(span) + "\n")
