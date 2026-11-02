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

import json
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


def booking_options(step: dict, result: object, plan: dict) -> CheckResult:
    """Check only IDs/counts from a search against its still-planned booking."""
    kind = {"search_flights": "flight", "search_hotels": "hotel"}.get(step["tool"])
    if kind is None or not isinstance(result, list):
        return CheckResult(False, "booking_options requires a search result list")
    ids = {r.get("id") for r in result if isinstance(r, dict) and isinstance(r.get("id"), str)}
    drafts = [s for s in plan["steps"] if s["tool"] == "draft_booking"
              and step["id"] in s["depends_on"] and s["id"] > step["id"]]
    if not ids:
        return CheckResult(False, f"search step {step['id']} returned 0 options; no booking can use it")
    if len(drafts) != 1:
        return CheckResult(False, f"search step {step['id']} has {len(ids)} options but {len(drafts)} booking steps; expected 1")
    args = json.loads(drafts[0]["args_json"])
    if (args.get("kind") != kind or not isinstance(args.get("item_id"), str)
            or args["item_id"] not in ids | {"$fill"}):
        return CheckResult(False, f"search step {step['id']} has {len(ids)} options; booking step {drafts[0]['id']} must use its kind and an item from this search")
    return CheckResult(True, f"search step {step['id']} has {len(ids)} options for 1 booking step")


def filled_booking_problem(step: dict, args: dict, plan: dict, results: dict) -> str | None:
    """Bind a filled booking to the exact search that its checkpoint approved."""
    if step["tool"] != "draft_booking":
        return None
    for dependency in plan["steps"]:
        if dependency["id"] not in step["depends_on"] or dependency["checkpoint"] != "booking_options":
            continue
        result = results.get(dependency["id"])
        kind = {"search_flights": "flight", "search_hotels": "hotel"}.get(dependency["tool"])
        ids = {r.get("id") for r in result if isinstance(r, dict)} if isinstance(result, list) else set()
        if args.get("kind") != kind or args.get("item_id") not in ids:
            return f"booking step {step['id']} must use the kind and an item returned by search step {dependency['id']}"
    return None

# The checkpoints a plan may name. `passenger_count` is use case 6's: the passengers found on the
# cancelled flight against the rebooking steps planned; booking_options checks each exception search.
CHECKPOINTS: dict[str, Checkpoint] = {
    "booking_options": booking_options,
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
    "booking_options": "after each flight/hotel search, before all writes: verifies available options "
                       "support exactly one dependent booking of the correct kind and item; empty results fail",
    "passenger_count": "after the step that lists the passengers on the cancelled flight: fails if their "
                       "number differs from the number of draft_booking steps planned",
}
