# Person C: Progress

Tracks each step of `person_C.md`. Update it with every change.

Last updated: 2026-10-30 (pass 1 run and written up: keep `plan.exception=on`)

**Current review (2026-11-01):** this is a chronological work log. The initial
stubs, guessed field names, integration and baseline prerequisites below are
superseded: tools, planner, executor and critique are integrated; Part 4 includes
both measured pairs. `docs/context/C.md` is the current handoff. The final review
identified exception planning's missing checkpoint; Jess implemented the
booking_options follow-up for Mulhim's review. Human review of the resource/
reliability tradeoff remains. No new model measurement is claimed; the follow-up changes checkpoints.py and
executor.py as documented in CHANGES.md.

**Status values:** Done, Partial, In progress, Not started, Blocked.
**Depends on:** who must deliver first. **Needed by:** who is waiting on this step.
"C" means nothing outside my own work.

---

## Phase 1: Contracts and design (Oct 23)

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 1 | Read contracts, pick use cases | Plan: use case 6 (`t06_rebook_lh431`). Critique: `options` and `itinerary` drafts. Picked; B to confirm. | Done | A, B (day-1 drafts) | B, A |
| 2 | Plan step schema | `agent/plan_schema.json`; published in CONTRACTS 3.2. | Done | C | B (registry validation), C (executor) |
| 3 | Critique interface | `agent/critique.py`; published in CONTRACTS 3.4. | Done | C | B (`draft_*` attachment) |
| 4 | Agree names with B | Switches (`plan.rebook`, `critique.draft_message`) are in `switches.yaml`, and B kept both. B's code checked 2026-10-27: it uses my halt names, calls `audit` at turn end, and writes `plan_complete`, `workflow_complete` and `model_done` as finish reasons; `DONE_REASONS` now has them. Outcome field names follow B's result shapes. | Done | B | A (analysis script) |
| 5 | `docs/context/C.md` | Five headings written; switch names updated. Update again once B replies. | Done | B (names) | A, B |

CONTRACTS Section 3 is also written (status: draft, for review).

---

## Phase 2: Logic before B is ready (Oct 24 to 26)

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 6 | Validator | `validate_plan`, `obtain_plan`, re-plan bound, `plan_rejected` end reason. 19 tests. | Done | C (schema), B (tool list) | B, C (executor) |
| 7 | Planner | `agent/planner.py`: sees only request, tools and IDs; stops after the plan; logged before the first call. Effort is `null` with its reason in `settings.yaml` (Gemini has no effort control). Tried on `gemini-3.5-flash-lite` (see log): 5 of 6 runs gave a valid plan within the 5-attempt bound (3 of 6 at 3 attempts). | Done | C | C (executor) |
| 8 | Checkpoints and reviser | `agent/checkpoints.py` (`passenger_count`, validator can require one per plan) and `agent/reviser.py` (status, counts and IDs only; done steps kept; validated, versioned, max 2 per run). Field and tool names in `passenger_count` are guesses until B replies. | Done | C (validator, planner), B (result shapes, to fix names) | C (executor) |
| 9 | Critique check | `agent/draft_check.py`: `policy.issues`, trip bookings, traveller's email, no full passport or card number; plus `make_revise`. Reads no task check. | Done | A (policy, bookings stubs) | B (attachment), C |
| 10 | Fake-model tests | Done: planner that always writes an invalid plan; revision that fails validation (`tests/test_reviser.py`, 18 tests with checkpoints). Critique loop (`tests/test_draft_check.py`, 16 tests): draft that fails then passes, draft still failing at the bound. Left: the pending record written once, which needs B's tool (step 14). | Done | Steps 8, 9 | C |

---

## Phase 3: Integration (Oct 27)

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 11 | Executor | `agent/executor.py`: runs steps, tests outcome then checkpoint, calls the reviser, retries a retryable error once, halts with a named reason, refuses and traces any off-plan call (`gate`). Built on injected tools, filler and reviser; tested on fakes (`tests/test_executor.py`, 19 tests). Wired by B in `agent/planned.py` (registry `dispatch` as `call_tool`, a model `fill`, `gate` checked on every fill; one log line per call). Checked 2026-10-27: a run limit (`BoundReached`) used to be caught as `step_error`; the executor now re-raises `agent_bound` errors (2 tests, 22 in all). The real Gemini run of use case 6 is tracked under step 14. | Done | B (registry, loop), step 8 | C |
| 12 | Diff and repeat-call detector | `agent/plan_diff.py`: pure functions over the trace (`tool_call` and `plan` lines); `audit(trace)` writes one `plan_audit` line. 15 tests. Left: B's loop calls `audit` before the run ends. | Done | B (loop calls `audit`) | A (analysis) |
| 13 | Wire switches and critique | `agent/attach.py`: `plan_enabled(use_case)` for the router and `draft_with_critique(...)` for the `draft_message` tool; tested against the real sandbox's `draft_message` (`tests/test_attach.py`, 9 tests). Wired by B 2026-10-27: `service.py` reads `plan.rebook` itself (same test as `plan_enabled`, so the helper is unused in production) and `registry.py`'s `draft_message` calls `draft_with_critique` before writing. Checked end to end through the registry with the real critique and sandbox (`tests/test_critique_wiring.py`, 4 tests): pass writes once, fail then pass writes only the revision, still failing at the bound writes nothing and ends `draft_held_at_bound`, switch off skips the critique. | Done | B (router, `draft_*` tools), step 9 | C |
| 14 | Remaining tests | Done through whole service runs on a scripted model (`tests/test_plan_runs.py`, 5 tests, real registry, executor, sandbox and trace): a valid plan runs in order (4 executed, 0 repeats), a fourth passenger on LH431 fails `passenger_count` and the plan is revised to version 2 with four drafts, an off-plan fill is refused and traced and no draft is made (`fill_failed`), the diff labels the three unreached steps skipped, a passing draft is checked once and written once (t02). Task 6 with a fourth passenger is built inline from A's seed records (`trip` and `booking`), so A had nothing to add. Not run on live Gemini: that spends tokens, and the plan is given the passenger count as a fact, so a live planner would plan four drafts and the checkpoint would not fail. | Done | A (seed records), steps 11 to 13 | C |

---

## Phase 4: Write-up inputs (Oct 27 to 29)

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 15 | `M1.md` Part 2 | Drafted in `docs/milestones/M1.md` (plan yes/no, critique yes/no, the build, checkpoint, bounds, tests). Assignment 2 citations added (Mulhim's `LAB_02.md`, Part F). Checked 2026-10-29: no placeholders are left in Part 2. | Done | Team (Assignment 2 citation), B (path) | Whoever integrates `M1.md` |
| 16 | Step-size lines | Written in `M1.md` for a real Gemini plan (5 steps). Two failures found and fixed in the planner: repeated lookups (prompt rule; 6 of 8 plans before, 0 of 8 after) and wrong search direction (route airport IDs added to the facts; 6 of 6 correct). Re-check once B's real tool names and descriptions land. Open: `passengers_on` does not return `trip_id`, which `draft_booking` needs. | Done | Real-model runs, B (tools) | C |
| 17 | "Does it know what it did?" inventory | Planned use case 6 rows written in `M1.md`. The loop use case row (4) is now filled in. | Done | B (trace, record details) | C |
| 18 | Rows elsewhere | Plan and critique entries for the decision table are drafted at the end of Part 2 in `M1.md`. The decision table and build table do not exist in `M1.md` yet, so the rows and the build-table rows wait for whoever integrates (both tables exist now, with plan and critique rows). `CHANGES.md` entry for C written 2026-10-29. Rows tightened 2026-10-29 (see log). | Done | Whoever integrates `M1.md` | C |

---

## Phase 5: The pass (Oct 29 to 31)

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 19 | Read the baseline | First-failures table with run IDs and `file:line`. Baseline is in (`results/baseline/`, Jess's three sweeps on commit 79750e4, 19 of 21 pass). My failure: `baseline-t06_rebook_lh431-s02-8e52e8`, trace line 25 (`step_result` step 3 failed: `'status_equals' is None, needed 'cancel_requested'`), line 26 `end` `step_outcome_failed`; the plan that allowed it is line 15 (`plan_check` valid: the planner wrote `field: "status_equals"` on steps 3 to 8). The other failure, t07 s1 (token limit, generic summary), is B's code; the `wrong_trip_changes` flags on t07 are A's question. First-failures table written in `M1.md` Part 4 (2026-10-30): all 8 failing runs across `baseline`, `baseline-merged`, `baseline-fixed` and `t02-plan-off`/`t02-plan-on`, each with run ID, trace line, the lecture's name (slide 8's shapes, slide 52's questions) and status. | Done | A (analysis script) | C |
| 20 | Choose the fix | By the lecture's test; write "Why this fix". The t06 validator bug below is fixed as an ordinary bug, outside the pass (no switch, no arms). Chosen 2026-10-29: t02 (use case 2) repeats the same reads in every sweep (audit: 3 repeats in turn 1 and 3 in the follow-up turn, in all 9 baseline runs); fix is the plan switched on for t02 (Lecture 2, slides 5 and 54; slide 46 first). Why this fix is written in the ledger (Pass 1). | Done | Step 19 | C |
| 21 | Build the fix behind a switch | Commit all code before running either arm. Built 2026-10-29: switch `plan.exception` (off while the arms ran, `added: 2026-10-30`); `planned.run(..., use_case="exception")` with its own step limit (12), no checkpoint and planner guidance; `service.py` plans a trip request that preflight sends to `exception` when the switch is on, and writes the reply in code. Rebook is unchanged. `tests/test_plan_exception.py` (4 tests); 350 tests pass. Committed in ba7fea9 and 6ae04fe (the `added` date); after the verdict `plan.exception` is `on` (17f5043). | Done | Step 20 | A |
| 22 | Push the ledger prediction | Before any measured run; never amend. Pushed in a7f9f02 (the older prediction, made before the dev runs), before both arms started; the arms ran from 7775a50, a documentation-only commit after it. | Done | Step 21 | A |
| 23 | Run both pass arms | Under new names, differing in that switch alone. `t02-plan-off` and `t02-plan-on`, 21 runs each, commit 7775a50, none dirty. A first `t02-plan-on` lost 6 runs to the provider's daily quota and was discarded whole (`results/discarded/t02-plan-on-20261029-213817/`), then run again on a new key. | Done | A (runner), API budget | C |
| 24 | Fill the ledger entry | Every field, owner, links to the pass's arms; table of passes. Results, Difference and Verdict written in `experiments/LEDGER.md` (Pass 1). Table of passes written in `M1.md` Part 4; `plan_critique.py` and `travel.py` run on the two arms (18 of 21 and 20 of 21, cost per pass $0.0057 and $0.0051, planned runs 3 and 6, slowest turn 18.0 s and 14.1 s). | Done | A (analysis script) | Whole team |
| 25 | Finish Part 4 tables | Set `switches.yaml` to the verdict. `plan.exception` set to `on` (keep); decision table and Part 2 plan table updated for use case 2. Part 4 now has the first-failures table and the table of passes; the baseline's numbers table is written in `M1.md` (filled by C from `results/baseline` on 2026-10-30; A to check it against her analysis script). | Done | Step 24 | Whole team |

---

## Phase 6: Final (Nov 1)

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 26 | Fresh-clone check | `make test` and `make check` pass; ownership named under my headings; line added to the AI assistance disclosure. | Not started | Everything | Whole team |

---

## Critical risks

| Risk | Steps | Status |
|---|---|---|
| Waiting on B's registry and loop | 11 to 13 | Closed: B's code is in and wired (2026-10-27) |
| Waiting on the baseline | 19 to 24 | Closed: three baseline arms exist (`baseline` on the frozen commit 79750e4, `baseline-merged`, `baseline-fixed`). The pass ran its own before arm, as the assignment requires |
| A's `wrong_trip_changes` decision | 23, 24 | Open on A's side: it changes how t04 and t07 are scored, not their pass counts (t07's check never fails on it). The pass arms were scored under the current check, so a later change to the check does not touch them |
| Model provider's daily quota | 23 | Hit once: a first `t02-plan-on` lost 6 of 21 runs to `DailyQuotaReached`. Discarded whole and re-run on a new key; keep an eye on quota before any further arm |
| Part 4 tables and the numbers from the analysis scripts | 24, 25 | Open: the table of passes, and `plan_critique.py` and `travel.py` on `t02-plan-off` and `t02-plan-on` |

## Log

- 2026-10-25: Wrote CONTRACTS Section 3; split `plan` and `critique` in `switches.yaml` into `plan.rebook` and `critique.draft_message`; updated `C.md`. Steps 1 to 5 done except the open items with B. Message sent to B (not yet answered).
- 2026-10-25: Team agreed on `gemini-3.5-flash-lite` (OpenAI-compatible); `settings.yaml` set. `make ping` shows tool calling works and the price line matches; `make test` (204) and `make check` pass. Effort left `null`, with the reason in `settings.yaml`; step 7 Done. Code freeze date still not agreed.
- 2026-10-25: Built checkpoints and the reviser (`agent/checkpoints.py`, `agent/reviser.py`), `checkpoints=` and `require_checkpoint=` on `validate_plan`, `tests/test_reviser.py`. `make test` (222) and `make check` pass. Added end reason `revision_bound_reached` to CONTRACTS 3.5 (proposed to B). Step 8 Done; step 10 half done.
- 2026-10-25: Built the critique check (`agent/draft_check.py`, `tests/test_draft_check.py`); `make test` (238) and `make check` pass. Steps 9 Done and 10 Done except the write-once test, which needs B's tool.
- 2026-10-25: Tried the planner on `gemini-3.5-flash-lite` with a t06-shaped request and guessed tool names (about $0.02 per 3 runs). First prompt: 0 of 9 attempts valid. After telling it the checkpoint names and the `depends_on`, orphan and outcome rules, and reading the words "null"/"none" or a missing checkpoint as null (`clean_plan`): 3 of 6 runs valid within 3 attempts. Remaining failures: steps no one reads (a policy lookup, a search per passenger), omitted required keys, and occasional corrupted tool names. Valid plans can still be wrong (invented flight ID, search in the wrong direction), which the validator cannot see. Open: raise `REPLAN_BOUND`, simplify the schema, or accept the rate for the baseline.
- 2026-10-25: Raised `REPLAN_BOUND` from 3 to 5. Same Gemini test, 6 runs: 5 valid (was 3 of 6), valid ones took 1, 3, 3, 3 and 5 attempts, cost about $0.045 for the 6 runs. The reason for the bound: a cheap retry that turns a 50% rejection rate into about 83%. Still to tell A (budget) and agree whether the bound belongs in `settings.yaml`.
- 2026-10-25: Built the executor (`agent/executor.py`, `tests/test_executor.py`). `RevisionResult` now carries `ended`. Added end reasons `step_outcome_failed`, `step_error`, `fill_failed`, `off_plan_call`, `checkpoint_failed` to CONTRACTS 3.5 (proposed to B). Step 11 Partial: waits on B's registry and loop, and on a model-based `fill`.
- 2026-10-25: Built the plan diff and repeat-call check (`agent/plan_diff.py`, `tests/test_plan_diff.py`). They read the trace, so no format from B was needed. `make test` (276) and `make check` pass. Record fields settled in CONTRACTS 3.5: a `plan_audit` trace line, plus the existing `revision`, `critique`, `off_plan`, `checkpoint` lines. Step 4 only waits on B's reply now. Renamed the executor's `_matches` to `matches_plan`.
- 2026-10-25: Built `agent/attach.py` and `tests/test_attach.py`: the router's `plan_enabled` and the critique wrapper for `draft_message`. Step 13 Partial (needs B to call them); step 14's fake-model tests are all in place. `make test` and `make check` pass.
- 2026-10-25: Drafted `M1.md` Part 2 (steps 15 and 18 Partial), then cut it to the deliverables only (decision-table rows with the why inside, the checkpoint, the critique check and bound, the inventory). Executor now writes a `fill` trace line recording what each `$fill` was filled with, as the spec asks (test added). Open before step 15 can finish: which member's Assignment 2 to cite for plan and for critique; the path that drafts options and itinerary messages (B); the step limit for use case 6 once B's tools exist. Steps 16 and 17 wait on a plan and a trace made with B's real tools. Noticed: `M1.md` has a `Task 6 [C]` placeholder (runner, one command, README, model price line) that is not in `person_C.md`.
- 2026-10-25: Added the Assignment 2 citations for plan and critique to `M1.md` Part 2, from `Da7mMulhim/Agentic-AI-Assignment2` `reports/LAB_02.md`. Still open in Part 2: step-size lines, the path that drafts messages (B), the loop row of the inventory (B).
- 2026-10-25: Steps 16 and 17. Real Gemini plans for use case 6 (cost about $0.15 in all): added a planner rule against repeating a lookup that is the same for every record, and gave the planner the route's airport IDs as facts. Wrote the step-size table in `M1.md`. Finding for A or B: `passengers_on` returns no `trip_id`, so a draft's `trip_id` has no source in the plan. Step 17: use case 6 rows done, loop row waits on B.
- 2026-10-25: Prepared Phase 5 early: `experiments/analysis/plan_critique.py` (with `tests/test_plan_critique.py`, 9 tests) computes my Part 4 measures from the records and traces: repeats, false finishes, rejections, runs at the re-plan bound, revisions, halts, refused calls, steps per plan, orphan flags, the diff labels, critique rounds, held drafts and misses. A can print it from `travel.py` (`analyse`, `report`). It treats `plan_done` and `done` as the end reasons that mean finished; B's real name must be added to `DONE_REASONS`. Steps 19 to 25 stay blocked on the baseline, the freeze and B's agent; step 26 needs everyone's code.
- 2026-10-27: Step 4 closed after B's push. B's end reasons and `plan_audit` call match my names; set `DONE_REASONS` to B's three finish reasons and updated the test and CONTRACTS 3.5.
- 2026-10-28: Step 11. Read B's `planned.py` against the executor. Found that a budget limit raised inside a planned call was swallowed as `step_error`; fixed in `executor.py` with two tests. Not run on live Gemini yet.
- 2026-10-28: Step 13. Both switches are wired by B; added `tests/test_critique_wiring.py` to prove the critique runs before the pending record is written, through the real registry.
- 2026-10-28: Step 14. Added `tests/test_plan_runs.py`. First run of the revision test ended in `service_error` and the off-plan test showed no `off_plan` line; both were my fakes returning `ModelResponse` objects where the scripted model returns tuples, not product bugs.
- 2026-10-28: Live smoke run of use case 6 on Gemini (`results/c-live-dev-t06*`, dev runs, not baseline). Four fixes were needed before it passed; it now passes 2 of 2 (`c-live-dev-t06-v5`, 5 steps, no repeats, `plan_complete`, about $0.007 a run).
  1. Router (B's file, `router.py`): the model gave the flight as `LH431`, so `get_flight` failed. Code now builds `SYN-FL-<code>-<date>` and checks it exists.
  2. Planner: Gemini left out a step's `tool` key in 21 of 25 plans once B's 19 tools were in the prompt (a tiny schema and prompt never dropped it). Shown to the model as `function_name` and mapped back in `clean_plan`, which the reviser now uses too. Valid within 5 attempts: 0 of 8 before, 12 of 12 after (most in 1 to 2).
  3. Facts (B's file, `service.py`): removed `trip_ids`. With it the model wrote literal trip IDs, left step 1 unused and still declared the dependency. Rules added for replacements (from a search, never an invented or the cancelled ID), ids from 1, and result lists (`outcome.field` is `"."`).
  4. Executor: reads `"[0]"`, `"[]"`, `''` and `""` on a list as the whole list.
  Not exercised live: the critique (the plan path drafts bookings, not messages), a revision, an off-plan call. Weak spot seen: a step-1 outcome on `"."` counts the result's keys, so it passes trivially; the `passenger_count` checkpoint is the real test there.
- 2026-10-28: Duplicate-call guard. `Executor.gate` now also refuses a call with the same tool and arguments as an earlier step's (`off_plan`, then `off_plan_call`), and `made_args(tool)` lists them; B's `fill` in `planned.py` passes them to the model as `already_made` (one small edit in B's file). Without it, two drafts for the same trip would pass: B's write key returns the first record, so the run looks fine and one traveller gets no draft. Tests: a repeat is refused and not made, two different records are both made (26 in `test_executor.py`); one old fixture filled two steps identically and was fixed. Live, `c-live-dev-t06-guard`: 2 of 3 pass. The failure is model quality, not the guard: plan v1 had one step (`passengers_on`), the `passenger_count` checkpoint caught it (3 passengers, 0 drafts planned), the plan was revised, the revision wrote arguments that are not `draft_booking`'s, the fill model wrote the right ones and the gate refused the change (`fill_failed`). First live sight of a checkpoint, a revision and an off-plan refusal. A one-step plan that does not do the job passes the validator; candidate for the pass (Part 4).
- 2026-10-28: All-tasks live smoke run, one sweep on Gemini (`results/c-live-dev-all`, a development run, not the baseline): 7 of 7 pass, 154k tokens, $0.04. First live critique: `draft_message` checked once and passed on t01 and t02. t06 ran the plan (`plan_complete`, 2 plan attempts, 3 fills, 0 repeats). Seen, not fixed: the unplanned agent loop repeats reads (t02: `read_thread`, `search_flights`, `policy_issues` twice each, 3 repeats; t07: 2), the planned run had 0, which is evidence for the plan's yes case and for the baseline; B's follow-up summary reads the same trip 4 times (t01, t02); one Gemini call took 89 s (t04), a provider spike; t07 used 73k of the 80k token bound.
- 2026-10-29: Read Jess's baseline (3 sweeps, 19 of 21). My failure was t06 s02: the planner copied the outcome kind into `outcome.field` (`status_equals`) on steps 3 to 8, `validate_plan` accepted it (it only checked that `field` was non-empty), the executor read a missing key, and the run stopped after `request_cancellation` on Priya's booking with no replacement drafted. Fix in `agent/plan.py`: a `field` that is an outcome kind is rejected, with a message naming the real field; two assertions in `tests/test_plan_validator.py` (commit e372054). Merged B's branch; 346 tests pass. Checked three ways: the baseline's three t06 plans through the validator (s02 rejected on steps 3 to 8, s01 and s03 still valid); the s02 plan replayed through the real retry loop on live Gemini, 5 of 5 recovered (2, 2, 4, 3, 2 attempts, bound 5, about $0.019); three live t06 sweeps, `results/fix-t06` (3 of 3 pass, $0.017, 0 rejections for this field). The bad field did not occur in those sweeps, so the replay is the direct evidence. Not in this fix, left for the pass: the tool-aware field check and the planner prompt line. Seen: a planner that cancels before it drafts can leave a cancellation request pending with no replacement (s02, and `cancel_requests: 3` in `fix-t06` s01).
- 2026-10-29: Marked steps 15 and 17 Done (no Part 2 placeholders left; the loop row of the inventory is filled). Wrote C's entry in `CHANGES.md`, in B's format. Step 18 stays Partial: the decision-table Examples and Strict columns are B's.
- 2026-10-29: Step 18 done. Build table: plan row now names the diff and repeat-call detector and cites the plan test files; critique row cites `test_critique_wiring.py`. Decision table: plan column entries carry a reason (t02, t04, t06, t07); added a `request_cancellation` row (critique: no), which Part 2 covered but the table did not. Workflow rows keep the plan cell blank on purpose (a plan applies only to agent-path use cases). Examples and Strict columns are B's.
- 2026-10-29: Built the t02 plan behind `plan.exception`. Live dev runs (`results/c-live-dev-t02-v1` to `v4`, dirty tree, not arms): v1 0 of 1 (the critique held the message: the planner wrote the body as fixed text with no IDs); v2 0 of 3 (same); v3 1 of 3 (the planner wrote `$fill` inside a sentence, which the gate refuses; one run lost to the router reading the destination as `CHI`, before any plan); v4 5 of 5 after the guidance said to_email and body are each exactly `$fill`. v4 compared with the baselines on the same measures: audit repeats per run [0, 3] against [3, 3] (the follow-up turn's `get_trip` repeats are B's summary, outside the plan); tokens about 13k against about 29k to 78k; cost $0.007 against $0.008 to $0.019; tool calls 20 against 24. Tokens went down, not up, so the prediction in the ledger must say what the dev runs show.
- 2026-10-30: Pass 1 verdict: keep `plan.exception=on`. t02, `off` against `on`: tokens 36,582 to 13,254 (-64%), cost $0.0101 to $0.0077, repeats per run 6.0 to 2.3 (first turn 3 to 0), passes 3 of 3 to 2 of 3 (not settled at this size); all tasks 18 of 21 to 20 of 21, the gain on t06 and t07, which the switch does not touch. Two prediction misses (repeats not near 0 overall; tokens down, not up). The two scripted-model tests that run t02 now set `plan.exception=off`, as the rebook ones set `plan.rebook=off`; 350 tests pass.
- 2026-10-30: Wrote `M1.md` Part 4 (before The team): first-failures table (8 failing runs, trace lines, lecture names) and the table of passes (Pass 1). Corrected the ledger's baseline repeat counts: 7 of the 9 baseline t02 runs show [3, 3] repeats per turn, one shows [4, 3] and the failed one [3, 0] (the entry said 8 of 9 had 3 and 3); the prediction itself is unchanged. Steps 19 and 24 Done; step 25 waits on A's baseline numbers table.
