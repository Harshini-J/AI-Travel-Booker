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

import copy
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
- Each step has a "function_name" field: the exact name of the one tool from the list that it calls.
- Give every step an outcome that a program can test on the step's result.
- A value that comes from an earlier step's result is the string "$fill" in args_json, and the step
  lists that earlier step in depends_on. Steps that read nothing earlier have depends_on [].
- depends_on lists an earlier step only if this step has a "$fill" argument that reads that step's
  result. A step with no "$fill" has depends_on [].
- Every step except the last must have its result read by a later step through "$fill", including
  writes. For a batch of booking drafts, finish with list_bookings whose booking_ids come from all
  draft results and whose count_at_least outcome checks the expected batch size. Do not invent
  dependencies: the later call must actually use the earlier result.
- outcome.kind is exactly one of count_at_least, field_present, status_equals, record_created.
- outcome.field is a key of the result. A tool whose result is a list, not an object (the searches),
  has outcome.field "." (a single dot) for the whole list.
- A lookup that gives the same answer for every record, such as one flight search all of them can use,
  is done once: later steps list it in depends_on and read it with "$fill". Do not repeat it per record.
- A replacement or alternative the plan must choose, such as another flight, comes from a search step:
  the draft reads its ID through "$fill". Never write an ID you were not given, and never use the ID of
  the cancelled or unavailable item as its replacement.
- Do not look up what the records already give you: the flight, its route and the passenger count.
- Order steps so each depends only on earlier ones.
- Name a checkpoint only from the list you are given, spelled exactly, on the step whose result it
  checks. If none is listed, use null. A step with no checkpoint has checkpoint null.
- Number the steps 1, 2, 3 in order: the first step is id 1, never 0.
- Every step's status is "pending" and the plan's version is 1.
- Use no more steps than the limit."""

_PURPOSE = "plan"

# The model is shown the step's `tool` as `function_name`. Live, with the real tool list in the
# prompt, Gemini left out a field named `tool` or `tool_name` in 21 of 25 plans (it reads them as the
# prompt's "Tools"), and never left out `function_name`. Everything outside the model call says `tool`.
MODEL_TOOL_KEY = "function_name"


def _rename_key(plan, old: str, new: str):
    steps = plan.get("steps") if isinstance(plan, dict) else None
    if not isinstance(steps, list):
        return plan
    return {**plan, "steps": [{(new if k == old else k): v for k, v in step.items()}
                              if isinstance(step, dict) and old in step and new not in step else step
                              for step in steps]}


def to_model(plan):
    """The plan as the model is shown it: each step's `tool` named `function_name`."""
    return _rename_key(plan, "tool", MODEL_TOOL_KEY)


def from_model(plan):
    """The model's plan with each step's `function_name` back to `tool`; a step that says `tool` is untouched."""
    return _rename_key(plan, MODEL_TOOL_KEY, "tool")


def submit_plan_tool() -> dict:
    schema = copy.deepcopy(load_schema())
    items = schema["properties"]["steps"]["items"]
    items["properties"][MODEL_TOOL_KEY] = items["properties"].pop("tool")
    items["required"] = [MODEL_TOOL_KEY if key == "tool" else key for key in items["required"]]
    return {"name": SUBMIT_PLAN,
            "description": "Submit the finished plan. Call it once; it ends your turn.",
            "input_schema": schema}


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
            checkpoints: list[dict] | None = None, guidance: str = "") -> str:
    listing = "\n".join(f"- {t['name']}: {t.get('description', '')}" for t in tools)
    marks = "\n".join(f"- {c['name']}: {c.get('description', '')}" for c in checkpoints or []) or "none"
    text = (f"Operator's request:\n{request}\n\nTools:\n{listing}\n\nCheckpoints:\n{marks}\n\n"
            f"Records (IDs and counts):\n{json.dumps(facts, sort_keys=True)}\n\n"
            f"Step limit: {limit.max_steps} ({limit.reason}).")
    if guidance:
        text += f"\n\n{guidance}"
    if problems:
        text += ("\n\nYour last plan was rejected for these reasons. Write a corrected plan:\n"
                 + "\n".join(f"- {p}" for p in problems))
    return text


_NO_CHECKPOINT = {"", "null", "none"}  # some models write the word where the schema says null


def _repair_args(step):
    """A step whose args_json has a stray trailing comma after the object ('{...},'), which some models
    write, with the comma taken off. Only done if the rest parses as a JSON object; nothing else changes."""
    text = step.get("args_json") if isinstance(step, dict) else None
    if not isinstance(text, str):
        return step
    try:
        json.loads(text)
        return step
    except ValueError:
        pass
    trimmed = text.strip().rstrip(",").strip()
    try:
        ok = isinstance(json.loads(trimmed), dict)
    except ValueError:
        ok = False
    return {**step, "args_json": trimmed} if ok else step


def clean_plan(plan: dict) -> dict:
    """The plan with the model's `function_name` put back to `tool`, a checkpoint written as the word
    "null" or "none" (or left out) turned into a real null, and a stray comma after args_json taken
    off. Nothing else is changed; every other mistake is for the validator to report."""
    plan = from_model(plan)
    steps = plan.get("steps") if isinstance(plan, dict) else None
    if not isinstance(steps, list):
        return plan
    fixed = []
    for step in steps:
        step = _repair_args(step)
        if isinstance(step, dict) and ("checkpoint" not in step or (isinstance(step["checkpoint"], str)
                                       and step["checkpoint"].strip().lower() in _NO_CHECKPOINT)):
            step = {**step, "checkpoint": None}
        fixed.append(step)
    return {**plan, "steps": fixed}


def make_proposer(client, trace, request: str, tools: list[dict], facts: dict,
                  limit: StepLimit, checkpoints: list[dict] | None = None,
                  guidance: str = "") -> Callable[[list[str]], dict]:
    """The `propose` that obtain_plan calls. `request` is the operator's own words; `tools` are
    dicts with a name and description; `checkpoints` the same, for the code checks the plan may name
    (agent.checkpoints.DESCRIPTIONS). Returns {} if the model does not call submit_plan, which
    the validator rejects like any other bad plan."""
    facts = check_facts(facts)
    from agent.context import with_purpose
    client = with_purpose(client, "planner")
    attempt = 0

    def propose(problems: list[str]) -> dict:
        nonlocal attempt
        attempt += 1
        response = client.create(system=SYSTEM, tools=[submit_plan_tool()],
                                 messages=[{"role": "user", "content": _prompt(request, tools, facts, limit,
                                                                               problems, checkpoints, guidance)}])
        trace.model_call(attempt, response, purpose=_PURPOSE)
        for call in response.tool_calls:
            if call.name == SUBMIT_PLAN:
                return clean_plan(call.input)
        return {}

    return propose
