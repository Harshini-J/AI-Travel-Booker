# Context card: C (plan, critique and the pass)

The published contract is `docs/CONTRACTS.md` Section 3; this card says where things stand.

**Where plan and critique apply:** plan on use case 6 (`t06_rebook_lh431`, agent path), switch `plan.rebook` (`off | on`); critique on `options` and `itinerary` drafts, switch `critique.draft_message`. Both are declared in `switches.yaml`.

## 1. What I built and where it lives

- `agent/plan_schema.json`: the plan step schema.
- `agent/critique.py`: the critique interface (`critique`, `Verdict`, `CritiqueResult`, `ROUND_BOUND`, `HELD_AT_BOUND`). The loop only; the concrete checks are not written yet.
- `agent/plan.py`: loads the schema, holds the shared constants, and has the validator and the re-plan bound. `agent/planner.py` has the planner. The reviser and executor are not written yet.

## 2. Functions or interfaces others may call

**Plan step schema** (`agent/plan_schema.json`; `agent.plan.load_schema()`, `FILL`, `OUTCOME_KINDS`, `STATUSES`).

A plan is `{"version": int, "steps": [...]}`. Each step has:

- `id`: integer, 1, 2, 3 in order.
- `action`, `expected_result`: words.
- `tool`: a tool name, looked up in the registry.
- `args_json`: the arguments as a JSON object written as text. A bare `"$fill"` value waits on an earlier step's result.
- `depends_on`: ids of earlier steps. A step with a `$fill` argument must list the step it fills from, because `depends_on` is the only record of what it reads.
- `outcome`: `{kind, field, value}` where `kind` is one of `count_at_least`, `field_present`, `status_equals`, `record_created`. The executor runs it on the step's result.
- `checkpoint`: the name of a code check that runs after the step, or null. A revision is allowed only when a checkpoint fails.
- `status`: `pending`, `done` or `failed`. The planner writes `pending` and the executor updates it.

One step per record: a bulk request over N records gets a plan with one step per record, so its step limit is set above the loop's.

**Critique interface** (`agent/critique.py`).

`critique(action, draft, context, check, revise, trace) -> CritiqueResult(passed, draft, rounds, reason)`.

- `check(draft, context) -> Verdict(passed, reason)` is code on an outside signal (policy, booking record). It never reads the task's check or expected answer.
- `revise(draft, reason) -> draft` writes the next draft from the failure reason.
- At most `ROUND_BOUND` (3) checks per draft. Each round writes one trace line `critique` with `action`, `round`, `verdict` (`pass`, `revise` or `hold`) and `reason`.
- B: call it inside each `draft_*` tool before the pending record is written. Write the record only if `result.passed`, once. If not, write nothing stamped with the run ID, tell the operator `result.reason`, and end the run with `trace.end(HELD_AT_BOUND)` (`draft_held_at_bound`).
- `action` is the switch's name, `draft_message`. The switch `critique.draft_message` is `off | external`, and applies to the `options` and `itinerary` kinds only. Not yet confirmed by B.

**Validator** (`agent/plan.py`).

- `validate_plan(plan, known_tools, limit, effect_tools=(), require_pending=True) -> list[str]`: the problems, `[]` if valid. `limit` is a `StepLimit(max_steps, reason)` per use case. `effect_tools` are the write tools whose result is the deliverable, so a step calling one is not an orphan.
- `obtain_plan(propose, validate, trace, bound=REPLAN_BOUND) -> PlanResult(ok, plan, attempts, problems)`: at most 3 plans. A valid plan is logged with `trace.plan`. If none is valid it calls `trace.end(PLAN_REJECTED)` (`plan_rejected`). B: if `not result.ok`, tell the operator `result.problems`, call no tool, write nothing stamped with the run ID.

**Planner** (`agent/planner.py`).

- `make_proposer(client, trace, request, tools, facts, limit)` returns the `propose` for `obtain_plan`. `tools` are dicts with `name` and `description`. `facts` are record IDs and counts only; `check_facts` raises on anything else, so stranger text cannot reach the planner.
- One model call per attempt, offered only `submit_plan` (the plan schema as its input), so it cannot call a real tool. Each call writes a `model_call` line with `purpose` "plan".
- If the model does not call `submit_plan`, the plan is `{}`, which the validator rejects.

## 3. What is stubbed or half done

Everything except the schema, the critique loop, the validator and the planner: reviser, checkpoints, executor, diff and repeat detectors, and the concrete critique checks.

## 4. What I need from the others

- B: tool names and result shapes, so I can fix the `outcome` field names. Confirm my switch names (`plan.rebook`, `critique.draft_message`) and end reasons (`plan_rejected`, `draft_held_at_bound`), and agree the revision-bound end reason and the record fields I write.
- A: the sandbox stubs for the policy and bookings.

## 5. Decisions I made and why

- Kept Assignment 2's field names and bare `"$fill"`, so the schema matches what I built before.
- Added `outcome` as a typed check because the executor has to test each step's result in code, and `expected_result` is only free text.
- Added `checkpoint` so a revision can happen only where a named check fails.
- Added `version` so each revision is logged as a new version.
