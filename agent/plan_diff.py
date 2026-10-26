"""What the run did against what it planned, and which calls it repeated.

    report = analyze(trace.lines())      # from a trace, or read_trace(path) for a saved one
    audit(trace)                         # writes the report as one `plan_audit` line

Both checks read the calls the run made (the trace's `tool_call` lines) and the last plan logged
(its `plan` lines). A call the executor refused was never made and is not in either check.

The diff labels each step of the last plan:
  executed      a call matching the step's tool and arguments was made, in plan order
  out_of_order  it was made, but before a call for an earlier step of the plan
  skipped       no call matches it
and each call that matches no step is `extra`. A call matches a step if it has the step's tool and
arguments, with "$fill" matching any value; each call is used for at most one step, the first one
that fits. A run with no plan (the loop path) has no diff.

The repeat check hashes every call, planned or not: its tool and its arguments in a fixed order.
A call whose hash was seen before is a repeat.

Both are pure functions of the trace, so the analysis script can use them on saved traces.
"""

from __future__ import annotations

import hashlib
import json

from agent.executor import matches_plan


def calls_from(lines: list[dict]) -> list[dict]:
    """The tool calls the run made, in order: {name, input, plan_step}."""
    return [{"name": l["name"], "input": l.get("input") or {}, "plan_step": l.get("plan_step")}
            for l in lines if l.get("type") == "tool_call"]


def last_plan(lines: list[dict]) -> dict | None:
    """The plan most recently logged, or None if the run wrote none."""
    plans = [l["plan"] for l in lines if l.get("type") == "plan" and isinstance(l.get("plan"), dict)]
    return plans[-1] if plans else None


def plan_diff(plan: dict, calls: list[dict]) -> dict:
    """{"steps": {step id: label}, "extra": [call index, ...], "counts": {label: n}}."""
    steps = plan["steps"]
    used: dict[int, int] = {}  # call index -> step id
    matched: dict[int, int] = {}  # step id -> call index
    for index, call in enumerate(calls):
        for step in steps:
            if step["id"] in matched or step["tool"] != call["name"]:
                continue
            try:
                planned = json.loads(step["args_json"])
            except json.JSONDecodeError:
                continue
            if matches_plan(planned, call["input"]):
                matched[step["id"]] = index
                used[index] = step["id"]
                break
    labels = {}
    for step in steps:
        sid = step["id"]
        if sid not in matched:
            labels[sid] = "skipped"
        elif any(earlier in matched and matched[earlier] > matched[sid] for earlier in range(1, sid)):
            labels[sid] = "out_of_order"
        else:
            labels[sid] = "executed"
    extra = [i for i in range(len(calls)) if i not in used]
    counts = {label: sum(1 for v in labels.values() if v == label)
              for label in ("executed", "out_of_order", "skipped")}
    counts["extra"] = len(extra)
    return {"steps": labels, "extra": extra, "counts": counts}


def call_hash(name: str, args: dict) -> str:
    """A short, stable hash of one call: the tool and its arguments in a fixed order."""
    text = json.dumps([name, args], sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def repeat_calls(calls: list[dict]) -> dict:
    """{"total": n, "repeats": n, "repeated": [{"hash", "name", "calls": [index, ...]}]}.
    `repeats` counts the calls after the first of each hash."""
    seen: dict[str, list[int]] = {}
    for index, call in enumerate(calls):
        seen.setdefault(call_hash(call["name"], call["input"]), []).append(index)
    repeated = [{"hash": h, "name": calls[ix[0]]["name"], "calls": ix} for h, ix in seen.items() if len(ix) > 1]
    return {"total": len(calls), "repeats": sum(len(r["calls"]) - 1 for r in repeated), "repeated": repeated}


def analyze(lines: list[dict]) -> dict:
    """{"plan_diff": ... or None when the run had no plan, "repeat_calls": ...}."""
    calls, plan = calls_from(lines), last_plan(lines)
    return {"plan_diff": plan_diff(plan, calls) if plan else None, "repeat_calls": repeat_calls(calls)}


def audit(trace) -> dict:
    """Write the report as one `plan_audit` line, and return it. Call it once, just before the run
    ends. The trace must be a SessionTrace (it reads its own lines back)."""
    report = analyze(trace.lines())
    trace.event("plan_audit", **report)
    return report
