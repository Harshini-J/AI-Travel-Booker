# Context card: C (plan, critique and the pass)

Current status reviewed 2026-11-01. The published contract is `docs/CONTRACTS.md` Section 3; this card says where things stand.

**Where plan and critique apply:** plan on use case 6 (`t06_rebook_lh431`, agent path), switch `plan.rebook` (`off | on`); critique on `options` and `itinerary` drafts, switch `critique.draft_message`. Both are declared in `switches.yaml`; `plan.exception` also plans use case 2 after Pass 1. Both measured pairs are now reported separately in M1 Part 4.

## 1. What I built and where it lives

- `agent/plan_schema.json`: the plan step schema.
- `agent/critique.py`: the critique interface (`critique`, `Verdict`, `CritiqueResult`, `ROUND_BOUND`, `HELD_AT_BOUND`). The concrete external checks are in draft_check.py.
- `agent/checkpoints.py` and `agent/reviser.py`: checkpoints and the reviser.
- `agent/attach.py`: reads `plan.<use case>` and wraps a draft write in the critique.
- `agent/plan_diff.py`: the plan diff and the repeat-call check.
- `agent/executor.py`: runs a plan step by step and gates off-plan calls.
- `agent/draft_check.py`: the critique check for options and itinerary drafts, and its reviser.
- `agent/plan.py`: loads the schema, holds the shared constants, and has the validator and the re-plan bound. `agent/planner.py` has the planner. The reviser and executor are built and wired through B's planned.py.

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
- `action` is the switch's name, `draft_message`. The switch `critique.draft_message` is `off | external`, and applies to the `options` and `itinerary` kinds only. Integrated through registry.py and tested in test_critique_wiring.py.

**Validator** (`agent/plan.py`).

- `validate_plan(plan, known_tools, limit, effect_tools=(), require_pending=True) -> list[str]`: the problems, `[]` if valid. `limit` is a `StepLimit(max_steps, reason)` per use case. `effect_tools` are the write tools whose result is the deliverable, so a step calling one is not an orphan.
- `obtain_plan(propose, validate, trace, bound=REPLAN_BOUND) -> PlanResult(ok, plan, attempts, problems)`: at most 5 plans (`REPLAN_BOUND`: 5 gave 5 valid plans in 6 Gemini runs, 3 gave 3 in 6; about 2.5 calls per valid plan). A valid plan is logged with `trace.plan`. If none is valid it calls `trace.end(PLAN_REJECTED)` (`plan_rejected`). B: if `not result.ok`, tell the operator `result.problems`, call no tool, write nothing stamped with the run ID.

**Checkpoints** (`agent/checkpoints.py`). `run_checkpoint(step, result, plan, trace)` runs the check a step names, from `CHECKPOINTS`, and writes a `checkpoint` line. B or the executor: call it after a step's outcome passes. A failure is the only reason to revise. The reason is counts and IDs only.

**Reviser** (`agent/reviser.py`). `obtain_revision(plan, failure, propose, validate, trace, revisions_used)`. The reviser sees plan status, the failed checkpoint and IDs and counts, never results or stranger text. Done steps stay first and unchanged; the version goes up by 1; each revision is validated and logged. At most 2 revisions per run: a third ends the run with `revision_bound_reached`. If none validates, `plan_rejected`. `make_reviser(client, trace, facts, max_steps)` builds the `propose`.

**Executor** (`agent/executor.py`). `Executor(plan, call_tool, trace, fill=, revise=, retryable=)`, then `.run()`. B: pass your registry's dispatch as `call_tool`, and call `executor.gate(tool, args)` for every call the model proposes in the loop; a refusal returns `Gate(False, reason)` and writes an `off_plan` line. It halts with `step_outcome_failed`, `step_error`, `fill_failed`, `off_plan_call` or `checkpoint_failed`; a finished plan is not ended by it, you end the run with your reason. Rules in CONTRACTS 3.3b.

**Plan diff and repeat check** (`agent/plan_diff.py`). `analyze(lines)` on a trace gives `plan_diff` (each step of the last plan `executed`, `out_of_order` or `skipped`, plus `extra` calls) and `repeat_calls` (calls with the same tool and arguments as an earlier one, planned or not). `audit(trace)` writes both as one `plan_audit` line: B, call it once before the run ends. A: use `analyze` in the analysis script.

**Switches and the critique attachment** (`agent/attach.py`). B: in `draft_message`, call `draft_with_critique(kind, to_email, body, trip_id, write=<your sandbox call>, client=client, trace=trace)` instead of writing; it returns `DraftOutcome(written, record, reason, rounds, body)`. If `written` is false, nothing was written, the run is already ended with `draft_held_at_bound`, and you tell the operator `reason`. In the router, `plan_enabled("rebook")` says whether use case 6 plans.

**Critique check** (`agent/draft_check.py`). `check_draft(draft, context)` is the `check` for `critique(...)` on `options` and `itinerary` drafts, and `make_revise(client, trace)` the `revise`. `draft` is `{kind, to_email, body}`, `context` is `{trip_id}`. B: call `critique("draft_message", draft, {"trip_id": ...}, check_draft, make_revise(client, trace), trace)` and write the record only if it passed. It reads the policy (`policy.issues`), the trip's bookings and the traveller's email, and finds the named items by ID in the body. Rules are in CONTRACTS 3.4.

**Planner** (`agent/planner.py`).

- `make_proposer(client, trace, request, tools, facts, limit)` returns the `propose` for `obtain_plan`. `tools` are dicts with `name` and `description`. `facts` are record IDs and counts only; `check_facts` raises on anything else, so stranger text cannot reach the planner.
- `make_proposer` also takes `checkpoints` (name and description, `agent.checkpoints.DESCRIPTIONS`) so the model is told which it may name. `clean_plan` reads a checkpoint written as "null" or "none", or left out, as null (Gemini does this).
- One model call per attempt, offered only `submit_plan` (the plan schema as its input), so it cannot call a real tool. Each call writes a `model_call` line with `purpose` "plan".
- If the model does not call `submit_plan`, the plan is `{}`, which the validator rejects.

## 3. What is stubbed or half done

The fill adapter, executor, registry, checkpoint and critique are integrated and
tested; the old "waiting for B" notes are obsolete. Pass 1 and Harshini's rerun
are saved. The current setting remains plan.exception=on, with lower token use
but lower t02 pass counts in both pairs; no reliability gain is claimed.

The exception planned use case now requires booking_options after its three
searches, before writes. Completed search checks run again after revision; a failed
check cannot be bypassed by an unchanged suffix. The existing revision bounds and
completed-step protection remain in force. Jess implemented this follow-up for
Mulhim's review; it has scripted tests, not a new measured comparison.
See `docs/evidence/M1-final-review.md` for the exact scope and remaining decisions.

## 4. What I need from the others

- C: review the exception-checkpoint implementation and regression tests.
  Historical experiments remain unchanged and predate this compliance fix.
- Team: review the current planning tradeoff and final submission; initial tools,
  sandbox stubs and wiring are no longer blockers.

## 5. Decisions I made and why

- Kept Assignment 2's field names and bare `"$fill"`, so the schema matches what I built before.
- Added `outcome` as a typed check because the executor has to test each step's result in code, and `expected_result` is only free text.
- Added `checkpoint` so a revision can happen only where a named check fails.
- Added `version` so each revision is logged as a new version.
