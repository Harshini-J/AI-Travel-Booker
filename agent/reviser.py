"""The reviser: rewrite the rest of a plan after a checkpoint fails.

    result = obtain_revision(plan, failure, propose, validate, trace, revisions_used)

The reviser works from the plan (its steps and their status), the failed checkpoint's name and
reason, and `facts` (record IDs and counts). It never sees a step's result or a stranger's text.
It may rewrite only the steps that are not done: the steps already done stay as they are, first
and unchanged. Every revision is validated like a new plan, gets the next version number, and is
logged with trace.plan. A run gets at most REVISION_BOUND revisions.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Callable

from agent.plan import PLAN_REJECTED, REPLAN_BOUND
from agent.planner import SUBMIT_PLAN, check_facts, clean_plan, submit_plan_tool, to_model

REVISION_BOUND = 2  # revisions per run
REVISION_BOUND_REACHED = "revision_bound_reached"  # end reason when a third revision would be needed
_PURPOSE = "revision"

SYSTEM = """You revise a plan for a travel-booking assistant. You do not carry it out.

A code check failed after one step. You are given the plan with each step's status, the check that
failed and why, and the IDs and counts of the records involved. Write the corrected plan by calling
submit_plan once, then stop. Rules:
- Copy every step whose status is "done" exactly as it is, first and in order.
- Rewrite only the steps that are not done, with status "pending".
- The same rules as a new plan hold: tools by exact name, an outcome a program can test, "$fill" with
  depends_on, each step depending only on earlier ones, no more steps than the limit.
- Keep a checkpoint where the plan needs one."""


@dataclass(frozen=True)
class Failure:
    step: int  # id of the step whose checkpoint failed
    checkpoint: str
    reason: str  # written by the checkpoint, from counts and IDs only


@dataclass(frozen=True)
class RevisionResult:
    ok: bool
    plan: dict | None  # the valid revised plan, or None
    attempts: int  # revised plans the reviser wrote
    problems: list[str]  # the last attempt's problems; [] when ok
    revisions_used: int  # revisions this run has used, counting this one if ok
    ended: str | None = None  # the end reason written when not ok


def kept_steps_problems(old: dict, new: dict) -> list[str]:
    """The steps done in `old` must lead `new` unchanged, and nothing after them may be done."""
    done = [s for s in old["steps"] if s["status"] == "done"]
    steps = new.get("steps") if isinstance(new, dict) else None
    if not isinstance(steps, list):
        return []  # the validator reports a malformed plan
    problems = []
    for i, step in enumerate(done):
        if i >= len(steps) or steps[i] != step:
            problems.append(f"step {step['id']} is done and must stay exactly as it was, in the same place")
    for step in steps[len(done):]:
        if isinstance(step, dict) and step.get("status") == "done":
            problems.append(f"step {step.get('id')} is marked done but has not run")
    return problems


def _prompt(plan: dict, failure: Failure, facts: dict, max_steps: int, problems: list[str]) -> str:
    text = (f"Plan (version {plan['version']}):\n{json.dumps(to_model(plan), sort_keys=True)}\n\n"
            f"The checkpoint {failure.checkpoint!r} failed after step {failure.step}: {failure.reason}.\n\n"
            f"Records (IDs and counts):\n{json.dumps(facts, sort_keys=True)}\n\nStep limit: {max_steps}.")
    if problems:
        text += ("\n\nYour last revision was rejected for these reasons. Write a corrected one:\n"
                 + "\n".join(f"- {p}" for p in problems))
    return text


def make_reviser(client, trace, facts: dict, max_steps: int) -> Callable[[dict, Failure, list[str]], dict]:
    """The `propose` that obtain_revision calls: one model call, offered only submit_plan, writing a
    model_call line with purpose "revision". Returns {} if the model does not call submit_plan,
    which the validator rejects."""
    facts = check_facts(facts)
    from agent.context import with_purpose
    client = with_purpose(client, "planner")
    attempt = 0

    def propose(plan: dict, failure: Failure, problems: list[str]) -> dict:
        nonlocal attempt
        attempt += 1
        response = client.create(system=SYSTEM, tools=[submit_plan_tool()],
                                 messages=[{"role": "user", "content": _prompt(plan, failure, facts, max_steps,
                                                                               problems)}])
        trace.model_call(attempt, response, purpose=_PURPOSE)
        for call in response.tool_calls:
            if call.name == SUBMIT_PLAN:
                return clean_plan(call.input)
        return {}

    return propose


def obtain_revision(plan: dict, failure: Failure, propose: Callable[[dict, Failure, list[str]], dict],
                    validate: Callable[[dict], list[str]], trace, revisions_used: int = 0,
                    bound: int = REVISION_BOUND, attempts: int = REPLAN_BOUND) -> RevisionResult:
    """Ask `propose(plan, failure, problems)` for a revised plan until it is valid, at most
    `attempts` times. `validate` should be agent.plan.validate_plan with require_pending=False; the
    kept-steps rule is checked here as well. The revised plan's version is set to the old one plus 1.

    If the run has already used `bound` revisions, no model is called and the run ends with
    trace.end(REVISION_BOUND_REACHED). If no revision is valid, it ends with PLAN_REJECTED. Either
    way the caller tells the operator and writes nothing more stamped with the run's ID.
    A valid revision is logged with a `revision` line and trace.plan.
    """
    if revisions_used >= bound:
        trace.end(REVISION_BOUND_REACHED, detail=f"{failure.checkpoint} failed after step {failure.step}")
        return RevisionResult(False, None, 0, [f"already revised {revisions_used} times"], revisions_used,
                              REVISION_BOUND_REACHED)
    problems: list[str] = []
    for attempt in range(1, attempts + 1):
        revised = copy.deepcopy(propose(plan, failure, problems))
        if isinstance(revised, dict) and "version" in revised:
            revised["version"] = plan["version"] + 1
        problems = kept_steps_problems(plan, revised) + validate(revised)
        trace.event("revision_check", attempt=attempt, valid=not problems, problems=problems)
        if not problems:
            trace.event("revision", from_version=plan["version"], to_version=revised["version"],
                        step=failure.step, checkpoint=failure.checkpoint, reason=failure.reason)
            trace.plan(revised["version"], revised)
            return RevisionResult(True, revised, attempt, [], revisions_used + 1)
    trace.end(PLAN_REJECTED, detail="revision: " + "; ".join(problems))
    return RevisionResult(False, None, attempts, problems, revisions_used, PLAN_REJECTED)
