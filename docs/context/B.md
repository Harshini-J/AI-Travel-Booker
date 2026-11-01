# Context card: B (agent core and tools)

Owner: Jess Xiong. Updated 2026-10-27.

## 1. What I built and where it lives

- agent/tools.py: 19 tool definitions, result contracts, examples and strict switch.
- agent/registry.py: JSON Schema validation, fail-closed hook, bounded retries,
  deterministic keys on all four writes, full original call tracing.
- agent/router.py, workflows.py, bounds.py, service.py: structured extraction,
  environment-based preflight routing, fixed workflows and bounded tool loop.
- agent/planned.py: connects C's planner, fill, executor and reviser; registry
  alone logs actual calls, preventing double-counted traces.
- tests/test_registry*, test_agent_integration.py, test_bounds.py and fake_travel.py:
  free checks, all seven tasks via service, both rebooking paths and never-stops.
- experiments/analysis/tool_surface.py: three-call definition-cost measurement;
  refuses to run without an API key. No measurement claimed yet.
- docs/milestones/M1.md: B's draft sections and evidence from Jess's assignments.

Verified in the actual checkout: 321 tests pass; all four project checks pass;
make app starts and five main pages load with isolated data and a free model.
No live Gemini quality claim is implied. See docs/evidence/B-validation.md.

## 2. Functions or interfaces others may call

See CONTRACTS Section 2. dispatch returns ToolResult, so C integration unwraps
content and raises on is_error. Passenger results now include trip_id and
truncated; C's existing passenger_count field is supported.
All writes remain pending. No send, confirm, actual cancel, full-private read or
charge tool exists. Critique runs before draft_message writes.

## 3. What is stubbed or half done

Live connection, tool-definition cost and one development task are now verified;
see the dated update below. Broader live behavior and strict-mode enforcement
remain unverified. A runs the baseline after the team freezes code;
C's problem-driven pass and prediction are still theirs to complete.
The four-gate economic calculation labels domain assumptions; review them as a
team, since Assignment 1's f=0 does not establish a travel-agent benefit.
The wall limit stops further work after a slow model call returns, not the
in-flight call itself. Cross-session recovery, approvals and outside waits are M2.
A full capped list may omit matches; no pagination is built in this slice.

## 4. What I need from the others

- A: review tool-to-sandbox mapping and the passenger trip lookup; confirm the
  chosen routing assumptions and human cost assumption before baseline.
- C: review planned.py, the one-log-per-call adapter, fill behavior and defaults.
  plan.rebook and critique.draft_message are on to match your decision table.
- Team: provide the Gemini key through a local environment, review B's draft,
  agree code freeze, then run baseline. No tag, commit or push has been made.

## 5. Decisions I made and why

- No model-written prose in write identity: a reworded note/body cannot duplicate an effect.
- Fixed order and result caps bound tool context. All arguments validate locally.
- Existing trip lookup precedes routine creation; wrong-thread cancellations remain agent work.
- Used A/C/course interfaces rather than copying RepoMind domain code.
- Tests are free fixtures, not evidence of live model success or pilot results.
- Strict mode remains off until verified; schema compatibility is not enforcement.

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

## Budget-stop reporting fix (2026-10-29)

Branch: `jessica/budget-stop-reporting`. Baseline remains at `79750e4`.
- `agent/bounds.py` logs a completed response that crosses the token/wall limit as `purpose=budget_limit`, `discarded=true`, before raising. No proposed tools execute. Normal responses retain caller logging.
- `agent/service.py` builds a deterministic stop summary from successful tool records in this turn, lists pending effects, and flags only fixed categories of sensitive data mentioned in read correspondence. It does not copy correspondence or identifiers into the warning, assert successful completion, or spend another model call.
- Regression tests cover over-budget response logging, blocked subsequent tools, normal logging ownership, successful versus failed writes, and exclusion of private values/untrusted instructions.
- No limits, planner, scoring checks, or baseline records changed. No live improvement measurement has been run for this branch.


## Write-up completion (2026-10-30)

Updated M1 Task 5 and Part 3 against merged main `12a7e0c`: all 19 tool decisions,
the most-called tool rewrite table (`get_trip`, 41 original-baseline calls), live
failure-shape references, all 19 scripted bad-argument trace references, budget
stop logging/summary behavior, and current evidence status. Removed the unknown
team-name placeholder using the established project title; the existing team
members and work-split paragraph remain. Definition overheads are measured API
counts; no causal rewrite benefit is claimed. Strict enforcement is unverified
and disabled; economic-gate inputs remain explicitly provisional. No code,
checks, switches, baseline results or C's experiment verdict changed.
Validation: all four project structure checks and git diff whitespace check pass.
