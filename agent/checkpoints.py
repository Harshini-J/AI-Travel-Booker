"""Checkpoints: code checks that run after a plan step and can fail.

    outcome = run_checkpoint(step, result, plan, trace)

A step's `checkpoint` names a check in CHECKPOINTS. The executor calls run_checkpoint after the
step's own outcome passes. A failed checkpoint is the only thing that lets the reviser change the
plan (agent/reviser.py).

A check is `check(step, result, plan) -> CheckResult(passed, reason)`. It reads the step's result
and the plan, in code, and writes its reason from counts and IDs only, never from a stranger's
text, because the reason goes to the reviser's model call.

Each run writes one trace line `checkpoint` with `step`, `name`, `passed` and `reason`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class CheckResult:
    passed: bool
    reason: str = ""  # from counts and IDs only


Checkpoint = Callable[[dict, object, dict], CheckResult]


def count_matches_plan(field: str, tool: str) -> Checkpoint:
    """The list at `field` in the step's result has as many items as the plan has later steps
    calling `tool`, one step per record. Fails when the world has more or fewer records than the
    plan was written for (an unexpected finding)."""
    def check(step: dict, result: object, plan: dict) -> CheckResult:
        items = result.get(field) if isinstance(result, dict) else None
        if not isinstance(items, list):
            return CheckResult(False, f"the result has no list at {field!r}")
        planned = sum(1 for s in plan["steps"] if s["id"] > step["id"] and s["tool"] == tool)
        if len(items) != planned:
            return CheckResult(False, f"{len(items)} {field} found but {planned} {tool} steps planned")
        return CheckResult(True, f"{len(items)} {field} match {planned} {tool} steps")
    return check


# The checkpoints a plan may name. `passenger_count` is use case 6's: the passengers found on the
# cancelled flight against the rebooking steps planned. The field and tool names wait on B's
# result shapes and tool names (CONTRACTS 3.2, OPEN 2).
CHECKPOINTS: dict[str, Checkpoint] = {
    "passenger_count": count_matches_plan("passengers", "draft_booking"),
}


def run_checkpoint(step: dict, result: object, plan: dict, trace,
                   registry: dict[str, Checkpoint] | None = None) -> CheckResult:
    """Run the step's checkpoint, if it has one, and write the trace line. A step with no
    checkpoint passes without a line; a name not in the registry fails."""
    name = step["checkpoint"]
    if name is None:
        return CheckResult(True)
    check = (CHECKPOINTS if registry is None else registry).get(name)
    outcome = check(step, result, plan) if check else CheckResult(False, f"checkpoint {name!r} does not exist")
    trace.event("checkpoint", step=step["id"], name=name, passed=outcome.passed, reason=outcome.reason)
    return outcome


# What the planner is told about each checkpoint.
DESCRIPTIONS = {
    "passenger_count": "after the step that lists the passengers on the cancelled flight: fails if their "
                       "number differs from the number of draft_booking steps planned",
}
