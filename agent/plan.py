"""The plan: its step schema and the constants others import.

The schema is agent/plan_schema.json. It is also the input_schema of the planner's
submit_plan tool. The validator is here; the planner, reviser and executor are added here.

A plan is {"version": int, "steps": [step, ...]}. A step is
{id, action, tool, args_json, depends_on, expected_result, outcome, checkpoint, status}.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

SCHEMA_PATH = Path(__file__).with_name("plan_schema.json")

FILL = "$fill"  # an args_json value that waits on an earlier step's result
OUTCOME_KINDS = ("count_at_least", "field_present", "status_equals", "record_created")
STATUSES = ("pending", "done", "failed")


def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text())


PLAN_REJECTED = "plan_rejected"  # end reason when no valid plan comes within the re-plan bound
REPLAN_BOUND = 5  # plans the planner may write per run: the first and at most four rewrites after a rejection

_STEP_KEYS = {"id", "action", "tool", "args_json", "depends_on", "expected_result", "outcome", "checkpoint",
              "status"}
_OUTCOME_KEYS = {"kind", "field", "value"}


@dataclass(frozen=True)
class StepLimit:
    """The most steps a plan for one use case may have, and why that many."""
    max_steps: int
    reason: str

    def __post_init__(self):
        if self.max_steps < 1:
            raise ValueError(f"max_steps must be at least 1, not {self.max_steps}")
        if not self.reason.strip():
            raise ValueError("a step limit needs a written reason")


def _fills(value) -> bool:
    """True if `value`, or anything nested in it, is the bare "$fill"."""
    if isinstance(value, str):
        return value == FILL
    if isinstance(value, dict):
        return any(_fills(v) for v in value.values())
    if isinstance(value, list):
        return any(_fills(v) for v in value)
    return False


def validate_plan(plan, known_tools: Iterable[str], limit: StepLimit,
                  effect_tools: Iterable[str] = (), require_pending: bool = True,
                  checkpoints: Iterable[str] | None = None, require_checkpoint: bool = False) -> list[str]:
    """Check a plan before any step runs. Returns the problems, one sentence each; [] means valid.

    Rules: the shape the schema gives; every tool exists in `known_tools`; every dependency is an
    earlier step; each step has an outcome the executor can test; the step count is within `limit`;
    and no orphans: a step with a "$fill" argument lists what it fills from, a listed dependency is
    used by a "$fill", and a step before the last whose result no later step reads is an effect
    (its tool is in `effect_tools`, a write whose result is the deliverable).

    `require_pending` is True for a plan the planner just wrote; the reviser passes False, since
    the steps it keeps are done. If `checkpoints` is given, a step may name only one of them.
    `require_checkpoint` is True for a use case that must have at least one checkpoint in its plan.
    """
    known, effects = set(known_tools), set(effect_tools)
    named = None if checkpoints is None else set(checkpoints)
    if not isinstance(plan, dict) or set(plan) != {"version", "steps"}:
        return ["the plan must be an object with exactly 'version' and 'steps'"]
    problems: list[str] = []
    version, steps = plan["version"], plan["steps"]
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        problems.append(f"version must be an integer from 1, not {version!r}")
    if not isinstance(steps, list) or not steps:
        return problems + ["steps must be a non-empty list"]
    if len(steps) > limit.max_steps:
        problems.append(f"{len(steps)} steps is over the limit of {limit.max_steps} ({limit.reason})")

    used: set[int] = set()  # ids some later step lists in depends_on
    for index, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            problems.append(f"step {index} must be an object")
            continue
        if set(step) != _STEP_KEYS:
            missing, extra = sorted(_STEP_KEYS - set(step)), sorted(set(step) - _STEP_KEYS)
            problems.append(f"step {index}: " + "; ".join(
                part for part in (f"missing {', '.join(missing)}" if missing else "",
                                  f"unexpected {', '.join(extra)}" if extra else "") if part))
            continue
        where = f"step {index}"
        if step["id"] != index or isinstance(step["id"], bool):
            problems.append(f"{where}: id must be {index} (ids run 1, 2, 3 in order), not {step['id']!r}")
        if step["tool"] not in known:
            problems.append(f"{where}: tool {step['tool']!r} does not exist")
        for name in ("action", "expected_result"):
            if not isinstance(step[name], str) or not step[name].strip():
                problems.append(f"{where}: {name} must be words")
        if require_pending and step["status"] != "pending":
            problems.append(f"{where}: status must be pending in a new plan, not {step['status']!r}")
        elif step["status"] not in STATUSES:
            problems.append(f"{where}: status must be one of {', '.join(STATUSES)}")
        if step["checkpoint"] is not None and (not isinstance(step["checkpoint"], str)
                                               or not step["checkpoint"].strip()):
            problems.append(f"{where}: checkpoint must be a name or null")
        elif named is not None and step["checkpoint"] is not None and step["checkpoint"] not in named:
            problems.append(f"{where}: checkpoint {step['checkpoint']!r} does not exist")

        outcome = step["outcome"]
        if not isinstance(outcome, dict) or set(outcome) != _OUTCOME_KEYS:
            problems.append(f"{where}: outcome must have exactly kind, field and value")
        else:
            if outcome["kind"] not in OUTCOME_KINDS:
                problems.append(f"{where}: outcome kind must be one of {', '.join(OUTCOME_KINDS)}")
            if not isinstance(outcome["field"], str) or not outcome["field"].strip():
                problems.append(f"{where}: outcome needs the result field it reads")
            elif outcome["field"].strip("'\" ") in OUTCOME_KINDS:
                problems.append(f"{where}: outcome field {outcome['field']!r} is an outcome kind; "
                                f"name the result field it reads, such as 'status'")
            if not isinstance(outcome["value"], str):
                problems.append(f"{where}: outcome value must be text")
            elif outcome["kind"] in ("count_at_least", "status_equals") and not outcome["value"].strip():
                problems.append(f"{where}: outcome {outcome['kind']} needs a value")
            elif outcome["kind"] == "count_at_least" and not outcome["value"].strip().isdigit():
                problems.append(f"{where}: count_at_least needs a whole number, not {outcome['value']!r}")

        filled = False
        try:
            args = json.loads(step["args_json"]) if isinstance(step["args_json"], str) else None
        except json.JSONDecodeError:
            args = None
        if not isinstance(args, dict):
            problems.append(f"{where}: args_json must be a JSON object written as text")
        else:
            filled = _fills(args)

        deps = step["depends_on"]
        if not isinstance(deps, list) or not all(isinstance(d, int) and not isinstance(d, bool) for d in deps):
            problems.append(f"{where}: depends_on must be a list of step ids")
            continue
        for dep in deps:
            if dep >= index:
                problems.append(f"{where}: depends on step {dep}, which is not earlier (no forward dependencies)")
            elif dep < 1:
                problems.append(f"{where}: depends on step {dep}, which does not exist")
        if len(set(deps)) != len(deps):
            problems.append(f"{where}: depends_on lists a step twice")
        used.update(d for d in deps if 1 <= d < index)
        if filled and not deps:
            problems.append(f"{where}: has a \"$fill\" argument but depends_on is empty; list the step it fills from")
        if deps and not filled:
            problems.append(f"{where}: depends on {deps} but no argument is \"$fill\"; the dependency reads nothing")

    if require_checkpoint and not any(isinstance(s, dict) and s.get("checkpoint") for s in steps):
        problems.append("the plan has no checkpoint; name one on a step whose result a code check can test")

    for index, step in enumerate(steps[:-1], start=1):
        if (isinstance(step, dict) and index not in used and step.get("tool") not in effects
                and step.get("tool") in known):
            problems.append(f"step {index}: orphan; no later step uses its result and {step['tool']} is not an effect")
    return problems


@dataclass(frozen=True)
class PlanResult:
    ok: bool
    plan: dict | None  # the valid plan, or None when rejected
    attempts: int  # plans the planner wrote
    problems: list[str]  # the last attempt's problems; [] when ok


def obtain_plan(propose: Callable[[list[str]], dict], validate: Callable[[dict], list[str]], trace,
                bound: int = REPLAN_BOUND) -> PlanResult:
    """Ask `propose(problems)` for a plan until `validate(plan)` finds none, at most `bound` plans.

    `propose` gets the last attempt's problems ([] the first time) and returns a plan. Each attempt
    writes one trace line `plan_check` with `attempt`, `valid` and `problems`; a valid plan is also
    logged with trace.plan, before the first call. If every plan is invalid the run ends with
    trace.end(PLAN_REJECTED) and this returns ok=False: the caller tells the operator `problems`,
    runs no tool, and writes nothing stamped with the run's ID.
    """
    if bound < 1:
        raise ValueError(f"bound must be at least 1, not {bound}")
    problems: list[str] = []
    for attempt in range(1, bound + 1):
        plan = propose(problems)
        problems = validate(plan)
        trace.event("plan_check", attempt=attempt, valid=not problems, problems=problems)
        if not problems:
            trace.plan(plan["version"], plan)
            return PlanResult(True, plan, attempt, [])
    trace.end(PLAN_REJECTED, detail="; ".join(problems))
    return PlanResult(False, None, bound, problems)
