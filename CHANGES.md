# Changes

## Milestone 1 — Jess Xiong (Person B), 2026-10-27

Added 19 tool definitions, registry validation, error routing, fail-closed hook,
three-attempt transient retries and semantic keys for all four writes; routing,
fixed workflows, bounded loop and C integration; tests and free diagnostic traces;
contracts/context/report drafts and an actual-API definition-cost script.

Limited model reach to reads and pending records. No send/confirm/cancel/charge
or private-number tool. Capped search/list results at 10. Removed the unimplemented
service stub and flat control switch in favor of per-use-case switches.

Enabled plan.rebook and critique.draft_message to match C's decision table and
updated the stale default-switch test (test_attach.py). C's component code is
unchanged; planned.py adapts its interfaces and avoids duplicate tool-call logs.

Post-first-draft fixes: repair complete-schema validation; preserve original
arguments in traces; add explicit output contracts and one-way/nightly price
meaning; correct the scripted test's route classification, C's list-valued fact
contract, test assumptions about seeded charges, and per-turn audit scope.
These are build/debug changes, not the team's improvement pass. No paid baseline
or pass has been run. The first complete definitions remain in agent/reference/.

Reuse: A's sandbox APIs and C's plan/critique APIs; course starter ModelClient,
SessionTrace, runtime, channel and ScratchTest remain unmodified. Jess's Assignment
1 and 3 reports inform the rationale; no RepoMind domain, fixtures or tool code
was copied. Test-only synthetic travel model is new and marked free=True.

Validation: full suite and harness.check, detailed in docs/evidence/B-validation.md.
Live Gemini verification and definition-token results remain pending a local key.

## Live verification update — 2026-10-27

The locally saved key works and remains excluded from Git. Connection test: two
calls, 165 prompt tokens and 14 output tokens, approximately $0.0000845; Gemini
requested the echo tool. The tool-surface script made three calls:
first-draft overhead 2,229 input tokens, rewritten overhead 3,451 (difference
1,222). See docs/evidence/tool-surface.json. This measures cost, not quality.

One live development run initially failed: b-live-dev-omar_request-s01-7a62d9.
The extractor guessed ORD as both origin and destination. Ordinary development
fix: supply existing-trip route/date context and reject equal-airport trip routes.
One rerun passed: b-live-dev-context-omar_request-s01-c90272, 914 total tokens,
approximately $0.0005, 1.59 seconds. Both records/traces are retained in results/.
These are dirty-working-tree development runs, not baseline or pass evidence.
Seven targeted routing/integration tests pass after the fix; all four project
checks pass. The earlier full suite passed 321 tests; two router tests are new.

Still pending: broader live agent/planner/critique checks, strict-mode enforcement
verification, team review of economic assumptions, baseline and the improvement
pass. One passing development case is not a reliability estimate.

## Milestone 1 — Mulhim (Person C), 2026-10-29

Built the plan and the critique loop: plan schema, validator with a five-plan
re-plan bound, planner, checkpoint (passenger_count), reviser (versioned, two per
run), executor with a gate on every call, plan diff and repeat-call detector;
draft_check and attach for the critique on options and itinerary drafts. Added the
plan.rebook and critique.draft_message switches, CONTRACTS Section 3, M1 Part 2 and
experiments/analysis/plan_critique.py for the pass's measures.

Live fixes found by smoke runs on Gemini (2026-10-28): the executor swallowed a run
limit as step_error and now re-raises it; the router builds the flight ID from the
code the model gave and checks it exists; the planner shows the step's tool key as
function_name and maps it back (valid plans within five attempts: 0 of 8 before,
12 of 12 after); removed trip_ids from the planner's facts; the executor reads
"[0]", "[]", '' and "" on a list as the whole list. Added a duplicate-call guard
to the gate and an already_made hint to the fill.

Baseline fix (2026-10-29): in baseline t06 s02 the planner wrote the outcome kind
as the outcome field (status_equals) on steps 3 to 8, validate_plan accepted it,
and the run stopped after cancelling one booking with no replacement drafted.
validate_plan now rejects a field that is an outcome kind; two assertions added to
tests/test_plan_validator.py. This is a bug fix after the frozen baseline commit,
not the improvement pass.

Validation: 346 tests pass. The baseline's three t06 plans through the validator
(s02 rejected, s01 and s03 still valid); the s02 plan replayed through the retry
loop on live Gemini, 5 of 5 recovered (about $0.019); three live t06 sweeps in
results/fix-t06, 3 of 3 pass ($0.017). The bad field did not occur in those
sweeps, so the replay is the direct evidence. The c-live-dev-* runs in results/ are
development runs, not baseline.

Still pending: the improvement pass (problem chosen from the baseline, switch,
prediction, arms, ledger entry), the critique on a live message draft beyond t01
and t02, and a baseline re-run if the arms must share its code.
