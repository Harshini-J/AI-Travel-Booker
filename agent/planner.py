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
- Order steps so each depends only on earlier ones.
- Name a checkpoint only where a failed code check should force a revision; otherwise null.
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


def _prompt(request: str, tools: list[dict], facts: dict, limit: StepLimit, problems: list[str]) -> str:
    listing = "\n".join(f"- {t['name']}: {t.get('description', '')}" for t in tools)
    text = (f"Operator's request:\n{request}\n\nTools:\n{listing}\n\n"
            f"Records (IDs and counts):\n{json.dumps(facts, sort_keys=True)}\n\n"
            f"Step limit: {limit.max_steps} ({limit.reason}).")
    if problems:
        text += ("\n\nYour last plan was rejected for these reasons. Write a corrected plan:\n"
                 + "\n".join(f"- {p}" for p in problems))
    return text


def make_proposer(client, trace, request: str, tools: list[dict], facts: dict,
                  limit: StepLimit) -> Callable[[list[str]], dict]:
    """The `propose` that obtain_plan calls. `request` is the operator's own words; `tools` are
    dicts with a name and description. Returns {} if the model does not call submit_plan, which
    the validator rejects like any other bad plan."""
    facts = check_facts(facts)
    attempt = 0

    def propose(problems: list[str]) -> dict:
        nonlocal attempt
        attempt += 1
        response = client.create(system=SYSTEM, tools=[submit_plan_tool()],
                                 messages=[{"role": "user", "content": _prompt(request, tools, facts, limit,
                                                                               problems)}])
        trace.model_call(attempt, response, purpose=_PURPOSE)
        for call in response.tool_calls:
            if call.name == SUBMIT_PLAN:
                return call.input
        return {}

    return propose
