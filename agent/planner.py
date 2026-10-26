"""The planner: one model call that writes a plan, and nothing else.

    propose = make_proposer(client, trace, request, tools, facts, limit)
    result = obtain_plan(propose, validate, trace)        # agent/plan.py

The planner sees only what the operator wrote, the tool list (names and descriptions) and
`facts`: record IDs and counts. Never a stranger's text: `facts` takes only counts and ID-shaped
strings, so an email body cannot reach it, even by mistake. It is offered one tool, submit_plan,
so it cannot call any real tool; it stops after writing the plan. The executor runs the plan.

Each call writes a model_call trace line with purpose "plan". obtain_plan logs the valid plan
(trace.plan) before the first step runs.
"""

from __future__ import annotations

import json
import re
from typing import Callable

from agent.plan import StepLimit, load_schema

SUBMIT_PLAN = "submit_plan"
_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,40}$")  # a record ID, not a sentence
MAX_IDS = 50

SYSTEM = """You write a plan for a travel-booking assistant. You do not carry it out.

You are given the operator's request, the tools that exist, and the IDs and counts of the records
involved. Write the plan by calling submit_plan once, then stop. Rules:
- Each step calls one tool from the list, by exact name.
- Give every step an outcome that a program can test on the step's result.
- A value that comes from an earlier step's result is the string "$fill" in args_json, and the step
  lists that earlier step in depends_on. Steps that read nothing earlier have depends_on [].
- depends_on lists an earlier step only if this step has a "$fill" argument that reads that step's
  result. A step with no "$fill" has depends_on [].
- Every step except the last must be used: either a later step reads its result through "$fill", or it
  is a tool that writes a record (its result is the deliverable). Leave out any step that is neither.
- outcome.kind is exactly one of count_at_least, field_present, status_equals, record_created.
- A lookup that gives the same answer for every record, such as one flight search all of them can use,
  is done once: later steps list it in depends_on and read it with "$fill". Do not repeat it per record.
- Order steps so each depends only on earlier ones.
- Name a checkpoint only from the list you are given, spelled exactly, on the step whose result it
  checks. If none is listed, use null. A step with no checkpoint has checkpoint null.
- Every step's status is "pending" and the plan's version is 1.
- Use no more steps than the limit."""

_PURPOSE = "plan"


def submit_plan_tool() -> dict:
    return {"name": SUBMIT_PLAN,
            "description": "Submit the finished plan. Call it once; it ends your turn.",
            "input_schema": load_schema()}


def check_facts(facts: dict) -> dict:
    """Facts are record IDs and counts: {name: int} or {name: [id, ...]}. Anything else is refused."""
    clean = {}
    for name, value in facts.items():
        if not isinstance(name, str) or not _ID.match(name):
            raise ValueError(f"fact name {name!r} is not a plain name")
        if isinstance(value, bool) or not isinstance(value, (int, list)):
            raise ValueError(f"fact {name!r} must be a count or a list of IDs, not {type(value).__name__}")
        if isinstance(value, list):
            if len(value) > MAX_IDS:
                raise ValueError(f"fact {name!r} lists {len(value)} IDs; give the count instead")
            if not all(isinstance(v, str) and _ID.match(v) for v in value):
                raise ValueError(f"fact {name!r} must hold ID-shaped strings only")
        clean[name] = value
    return clean


def _prompt(request: str, tools: list[dict], facts: dict, limit: StepLimit, problems: list[str],
            checkpoints: list[dict] | None = None) -> str:
    listing = "\n".join(f"- {t['name']}: {t.get('description', '')}" for t in tools)
    marks = "\n".join(f"- {c['name']}: {c.get('description', '')}" for c in checkpoints or []) or "none"
    text = (f"Operator's request:\n{request}\n\nTools:\n{listing}\n\nCheckpoints:\n{marks}\n\n"
            f"Records (IDs and counts):\n{json.dumps(facts, sort_keys=True)}\n\n"
            f"Step limit: {limit.max_steps} ({limit.reason}).")
    if problems:
        text += ("\n\nYour last plan was rejected for these reasons. Write a corrected plan:\n"
                 + "\n".join(f"- {p}" for p in problems))
    return text


_NO_CHECKPOINT = {"", "null", "none"}  # some models write the word where the schema says null


def clean_plan(plan: dict) -> dict:
    """The plan with a checkpoint written as the word "null" or "none", or left out, turned into a
    real null. Nothing else is changed; every other mistake is for the validator to report."""
    steps = plan.get("steps") if isinstance(plan, dict) else None
    if not isinstance(steps, list):
        return plan
    fixed = []
    for step in steps:
        if isinstance(step, dict) and ("checkpoint" not in step or (isinstance(step["checkpoint"], str)
                                       and step["checkpoint"].strip().lower() in _NO_CHECKPOINT)):
            step = {**step, "checkpoint": None}
        fixed.append(step)
    return {**plan, "steps": fixed}


def make_proposer(client, trace, request: str, tools: list[dict], facts: dict,
                  limit: StepLimit, checkpoints: list[dict] | None = None) -> Callable[[list[str]], dict]:
    """The `propose` that obtain_plan calls. `request` is the operator's own words; `tools` are
    dicts with a name and description; `checkpoints` the same, for the code checks the plan may name
    (agent.checkpoints.DESCRIPTIONS). Returns {} if the model does not call submit_plan, which
    the validator rejects like any other bad plan."""
    facts = check_facts(facts)
    attempt = 0

    def propose(problems: list[str]) -> dict:
        nonlocal attempt
        attempt += 1
        response = client.create(system=SYSTEM, tools=[submit_plan_tool()],
                                 messages=[{"role": "user", "content": _prompt(request, tools, facts, limit,
                                                                               problems, checkpoints)}])
        trace.model_call(attempt, response, purpose=_PURPOSE)
        for call in response.tool_calls:
            if call.name == SUBMIT_PLAN:
                return clean_plan(call.input)
        return {}

    return propose
