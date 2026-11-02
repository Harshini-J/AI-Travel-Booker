# Context card: B (agent core and tools)

Owner: Jess Xiong. Current status updated 2026-11-01; dated history below is retained.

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
  refuses to run without an API key. The saved three-call measurement is in docs/evidence/tool-surface.json.
- docs/milestones/M1.md: B's draft sections and evidence from Jess's assignments.

Historical verification on 2026-10-27: 321 tests passed; all four project checks passed;
make app starts and five main pages load with isolated data and a free model.
No live Gemini quality claim is implied. See docs/evidence/B-validation.md.

## 2. Functions or interfaces others may call

See CONTRACTS Section 2. dispatch returns ToolResult, so C integration unwraps
content and raises on is_error. Passenger results now include trip_id and
truncated; C's existing passenger_count field is supported.
All writes remain pending. No send, confirm, actual cancel, full-private read or
charge tool exists. Critique runs before draft_message writes.

## 3. What is stubbed or half done

The live development check, definition-token measurements, three baselines, Pass 1,
its rerun and Pass 2 are complete and retained. Pass 2 selected the exception workflow
after t02 passed 3/3 versus agent 1/3 at 97.8% lower mean cost. Its 42 clean runs and
the updated tool-surface measurement cost $0.2250911 at saved rates. Their limits are
in M1 Part 4. Native single-tool ANY generation now enforces final booking argument shape; the compatibility flag remains unclaimed. `strict.draft_booking` is on. `critique.thread_reply` checks the incoming correspondent before saving; rebooking excludes new-trip creation. Cancellation economic inputs remain
illustrative and not team-approved; t02's m=44.49 and f=0 are measured on one case.
The 2026-11-01 registry fixes validate results and
normalize enum inputs; free tests do not measure a change in Gemini reliability.
The wall limit checks between calls, not during an in-flight provider request.
Cross-session recovery, policy approvals and outside waits remain M2 work.

## 4. What I need from the others

- A/C/team: human review of the economic assumptions and the planning tradeoff,
  now showing both the original and rerun results without pooling commits.
- C: review the plan/registry findings in `docs/evidence/M1-final-review.md`,
  especially the newly implemented exception search checkpoints and revision rechecks.
- Team: final human review and submission commit/tag after the final branch is
  merged. No new experiment is required solely by an old pending note.

## 5. Decisions I made and why

- No model-written prose in write identity: a reworded note/body cannot duplicate an effect.
- Fixed order and result caps bound tool context. All arguments validate locally.
- Existing trip lookup precedes routine creation; wrong-thread cancellations remain agent work.
- Used A/C/course interfaces rather than copying RepoMind domain code.
- Tests are free fixtures, not evidence of live model success or pilot results.
- Final booking arguments use verified native ANY; schema compatibility alone is not enforcement.

## Final lecture-backed correction and measurement

Pass 3 at clean b184b67 passed all 21 environment checks in each arm. The sensitive
request workflow matches t07's 3/3 at 96.84% lower mean model cost (m=31.65, f=0);
it is now the default. General notices remain agent investigations. Both predictions
and all outcomes are preserved; no score is rewritten. Agent-arm t06 s01/s02 saved
correct bookings but refused their final readback because of unused null filters.
The final normalization removes only optional nullable null additions; non-null
off-plan changes are still refused. See the final review for focused live validation.

The lecture audit maps all 21 rubric criteria to evidence and exact supplied PDF
pages. It distinguishes lecture principles, assignment rules, provider contracts,
measured outcomes and economic assumptions. Final human review/merge/tag/access/
submission remain team actions. The historical strict-off notes below are superseded.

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

Historical pending list (superseded by sections 3–4 above): broader live checks,
strict enforcement, assumptions, baseline and pass. One passing development case is not a reliability estimate.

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
