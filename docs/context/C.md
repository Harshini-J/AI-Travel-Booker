# Context card: C (plan, critique and the pass)

## 1. What I built and where it lives

- `agent/plan_schema.json`: the plan step schema.
- `agent/plan.py`: loads the schema and holds the shared constants. The validator, planner, reviser and executor are not written yet.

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

Critique interface: not published yet.

## 3. What is stubbed or half done

Everything except the schema: validator, planner, reviser, checkpoints, executor, diff and repeat detectors, critique loop.

## 4. What I need from the others

- B: tool names and result shapes, so I can fix the `outcome` field names. Switch names and end-reason names, so I can agree mine (`plan.<usecase>`, `critique.<action>`, re-plan bound, draft held at bound).
- A: the sandbox stubs for the policy and bookings.

## 5. Decisions I made and why

- Kept Assignment 2's field names and bare `"$fill"`, so the schema matches what I built before.
- Added `outcome` as a typed check because the executor has to test each step's result in code, and `expected_result` is only free text.
- Added `checkpoint` so a revision can happen only where a named check fails.
- Added `version` so each revision is logged as a new version.
