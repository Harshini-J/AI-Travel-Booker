# Person C, Milestone 2: Progress

Tracks each step of `person_C_M2.md`. Update it with every change. The M1 log is `person_C_progress.md` and stays as it was.

Last updated: 2026-11-18 (steps 2 to 21 done; split on m2-split tagged and pushed; Part 4 (the pass, the final steps) open)

**Status values:** Done, Partial, In progress, Not started, Blocked.
**Depends on:** who must deliver first. **Needed by:** who is waiting on this step.
"C" means nothing outside my own work. A is Harshini, B is Jess.

**Dates:** due Sun Nov 22, 11:59pm. Code freeze for main agreed as Wed Nov 18 night (chat, Nov 16). Harshini is away over the weekend, so my inputs for `M2.md` are due **Fri Nov 20 night**.

---

## Phase 0: Reply in the chat

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 1 | Answer Harshini's questions | Draft written; waiting for the user to post it. Budget 16,000 fine; wording done (Step 3); let her take the router pass; say whose file the Gemini 5xx retry is (take it if nobody claims it); failures 2 and 3 are Jess's; confirm (C) boundary rows; ask for the split branch to finish after the freeze. | Not started | C | A, B |

---

## Phase 1: Unblock the others (Wed Nov 18)

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 2 | Publish the `assemble_context` signature | New CONTRACTS 4.3. Confirms or changes 4.2.4's signature, the `purpose` values, what the planner never sees, omissions trace line. Written as CONTRACTS 4.3.1 to 4.3.5. B still to confirm that the bridge passes the real `purpose`. | Done | B (4.2.4 proposal) | B (service wiring), A (s01) |
| 3 | Agent line wording and the one disclosure function | Replace the placeholder in `sandbox/disclosure.py` (A's file). Check every send path calls `disclose()`; the preview shows the line; registry-direct test with the refusal logged. Closes OPEN item 2. Wording set (an automated AI agent, not a person, with the desk's address). Every send path already calls `disclose()`; B's hook refuses a send without it. Closes OPEN item 2 in 4.3.1; A's `test_checks` and `test_facts` pass. | Done | A (file), B (hook) | A (checks), B (hook) |
| 4 | Answer OPEN item 3 | `recall(for_planner=True)` is the only planner path; confirm against Step 2. Closed in 4.3.2: assembly drops unconfirmed and stranger memory again, whoever the caller is. | Done | Step 2 | A, B |
| 5 | Switches | `notes.<kind>` group replacing flat `notes`; `compaction_threshold`; `approval.<use case>`; `topology`. Long form with `added:`. `make check` passes. `notes.console` (one kind: a single run fits the budget, so it has no switch), `compaction_threshold` 12000, `approval.rebook` and `approval.exception` (per_action, not built yet), `topology` (single). `make check` passes. | Done | Step 2 | A, B |

---

## Phase 2: Part 1, context

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 6 | `agent/context.py` | `agent/context.py`; `context_bridge.py` calls it and keeps the other model-call arguments; every model call is labelled with its purpose (`Budget.as_purpose`, `with_purpose`: routing, planner, executor, critique, repair); `tests/test_context.py` (14) and `tests/test_context_wiring.py` (3: every call has one `context_assembly` line). Tested through whole runs, not only the function. | Done | Step 2 | B (console), A (s01) |
| 7 | Notes and compaction | `agent/session_record.py`: code-built notes (operator request in 60 chars, answered or waiting on a thread, record IDs; newest 20; no model, no stranger words) and the event-log search. New read tool `search_session` (tools.py, registry, result schema, `catalog.CORE`; always offered). The console loop's history is now every earlier turn word for word, so assembly and compaction have something to work on (it was the last 4 agent replies only). Prompt tells the agent to call `search_session` before answering from memory. `tests/test_session_record.py` (11): on the free model s01 compacts 3 times (13,334 to 8,303 tokens), every call within budget, notes arrive and `notes.console=off` removes them. | Done | Step 6 | A (s01) |
| 8 | Run s01 | Free run done. Paid dev runs (one sweep each, not pass arms): `c-live-dev-s01` 1 of 6, hit the 400,000-token ceiling at turn 14 (409,121 tokens) because chars/4 undercounted the digit tables up to 2x, `search_session` missed "approves"/"approved", and the router read each full paste; fixed (class-weighted estimator, stemming, routing reads the first 3,000 and last 1,000 characters, only the budget drops notes). `c-live-dev-s01-v2`: 5 of 6, 248,895 tokens (62% of the ceiling), $0.073, 56 calls, 38 compactions, every call within budget (largest real input 11,955 against 16,000; the estimate was never under the provider's count). The one wrong answer (invoices address) was a guess: the agent never searched for it. Longest session of each kind is in `M2.md` (single run 53,376 tokens in 11 calls; console day 248,895). Not part of this step, for Part 4: s01 measured in a committed three-sweep arm (these were one-sweep dev runs on an uncommitted tree). | Done | Steps 6, 7, A's check, provider error fixed | Part 4, write-up |
| 9 | Long context or retrieval | One row per large input (s01's pastes: retrieve; a long operator request: carry whole, shortened for routing; booking lists: filter in code; threads and policy: carry whole), argued by slide 30. Written in `docs/milestones/M2.md`, section "Context, notes and compaction", with the budget, the estimator, the rule, the longest session of each kind (single run: 53,376 tokens in 11 calls; console day: s01) and the Assignment 2 citation (Part G: 30 of 36 right without a progress file, 36 of 36 with it). | Done | Step 8 | Write-up |
| 10 | The plan path in M2 | Written in `docs/milestones/M2.md`, section "The plan path, and the abstraction": plan fields in the checkpoint (`plan`, `step_status`, `current_step`); each plan's steps marked (neither plan has an unkeyed write; the one in the system is `send`, not a plan step); one example of each kind; a plan's `draft_booking` needs no extra checkpoint while the same write on the loop does; irreversible steps last (no plan step is irreversible; the order the validators do enforce). Departure from the task text: the question to the stranger is NOT a plan step, because code decides it from the empty dates before any plan exists. Say so to the team; building it as a step would mean a new fixed-template tool, which is B's area. | Done | B (replay fields, `sandbox/questions.py`) | Write-up |
| 11 | The orchestration abstraction | Written in the same section: slide 43's four questions per part, slide 40's three. Verdict: a recovery aid, not a guarantee. Supervisor no (start-up only loads settings, `/resume` is typed by the operator), journal yes, key yes; the operator fills the gap by hand; B's one-unfinished-execution-per-session limit is a second gap. Checked in `app/main.py` and `agent/service.py`, not asked of Jess. | Done | B (what start-up does) | Write-up |

---

## Phase 3: Part 2, approval and escalation

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 12 | Approval at the plan or per action | `agent/plan_review.py` + `approvals.plan_item` + a check in `policy/hook.authorize` + `ask` in `planned.run`. A gated step whose arguments the plan fixes is listed; the operator approves once; it then runs unasked; other text, a `$fill` step, an unlisted action, or any revision asks again; a denial runs nothing. `tests/test_plan_review.py` (9, incl. an end-to-end t06 run). Written up in M2.md (one of each, Assignment 5 citation). Neither real plan has a gated step today. `approval.rebook` is now `plan` and `approval.exception` `per_action` in `switches.yaml`. | Done | Step 5, B (decision log, `pending_approvals`) | A (screens), Part 4 |
| 13 | The escalation | `agent/escalation.py`: one signal (`memory_contradiction`: a flight draft before the traveller's stored earliest departure), packet of three fields, hold on the queue, `/resume` answers it, cap 5 a day (`held_over_cap`, no packet), switches `escalation.*`. Wired in `registry._dispatch` and the service's pause handler. `tests/test_escalation.py` (6): fires with packet, checkpoint and no booking; silent stays held; new-session `/resume` books once; no fire when respected; off; cap 0. Written up in M2.md. | Done | B (hold, resume), A (memory, queue) | A (asks inventory) |
| 14 | Review add-or-replace | Reviewed `agent/control.py` against the spec by reading and by running it: add carries on, replace starts over and lists effects, default queue bounded at 20, overflow rejected at once, no model decides. Found two defects: a progress question starting "Actually," is classed replace (ends the run) and one starting "Also," is classed add. The classifier fix is coded: `control.kind_of`, used at all four sites, `tests/test_message_kinds.py` (4). | Done | B | Write-up |
| 15 | Disclosure, law and frameworks | In M2.md: the Act's two questions, Article 50 (sources read 2026-11-18), Colorado and California (judged not to reach it; flagged counsel's call and that the statutes were not re-read), the line, the logged refusal class, and the three frameworks with sources (Knight: approver; Interface cited, Ada Lovelace's own version not found; CSA v2.0 says levels not tiers, Level 2 controls matched). The course's slides were not available to me. | Done | Step 3 | Write-up |
| 16 | Decision-table rows, boundary rows | C's decision-table block added; the (C) rows of "Which boundary lost it?" confirmed and the s01 row rewritten (it described the old 4-reply history). | Done | Steps 6 to 13 | A (assembles `M2.md`) |

---

## Phase 4: Part 3, the topology

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 17 | Inventory and sketch | Written in M2.md Part 3 (inventory of seven pairs, Mermaid sketch). The critique pair is full (a round per draft): it stays with the executor. | Done | C | Step 18 |
| 18 | Four gates per component | Written in M2.md Part 3 and `decisions/0006-topology.md`: every component fails a gate (gate 3 for all but the critique, which fails gate 1). Assignment 6 cited (0.50x single, 0.30x batch; matched budget 12 of 18 against 12 of 18). Tool bill: reader 19 definitions 5,011 tokens, drafter 9 definitions 3,515, one agent's deferred ten 2,917 (class-weighted estimates). | Done | Step 17 | Steps 19, 20 |
| 19 | Build `m2-split` | Built on `m2-split` (from main at 5f448b7, commit 55ddb78): `agent/split.py`, `tests/fake_split.py`, `tests/test_split.py` (15 pass). Coordinator is code; reader read-only, drafter writes (never send); same registry, hook, keys and one shared budget; JSON-schema return contract; end-state check from the sandbox; one trace with parent IDs and tokens per agent. Every task file runs end to end under split on the free model. Limits: the roles skip strict argument generation for draft_booking; free scripted model only, no paid split run. | Done | Part 2 on main (Steps 12, 13) | Part 4 |
| 20 | `decisions/0006-topology.md` | `decisions/0006-topology.md` written and on main (gates, Assignment 6, tests, reopening condition, rejected alternative, losses, spend check): decision one agent. | Done | Steps 18, 19 | Write-up |
| 21 | Merge or tag | Not merged: `m2-split-final` tagged at 55ddb78 and pushed with the branch; `switches.yaml` on main has `topology: {setting: single, values: [single]}` with `about:` naming the tag. | Done | Steps 19, 20, Part 4 | Final |

---

## Phase 5: Part 4, the pass

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 22 | Read the build | `results/m2-build` (27 of 39) and `m2-build-2`; add my failures to the first-failures table with run IDs and trace lines. | Not started | A, B's fixes | Steps 23 to 26 |
| 23 | Propose one pass | From my own failures, to Harshini by Fri morning; the team picks the best. | Not started | Step 22 | A |
| 24 | Build the fix, push the prediction | Behind a switch with `added:`; commit all code; push the ledger prediction to main before any measured run; never amend. | Not started | Step 23 | A |
| 25 | Run both arms | New names, differing in that switch alone; scripted operator the same in both. Tell A my measures beforehand. Check the API quota. | Not started | Step 24, API budget | A |
| 26 | Ledger entry, table of passes, verdict | Every field, owner named, own arms only; set `switches.yaml` to the verdict and to the decision table for every other switch. | Not started | Step 25, A's script | Whole team |

---

## Phase 6: Write-up and final

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 27 | `M2.md` sections, `CHANGES.md`, AI line | Build-table and decision-table rows; Parts 1 to 3 pieces with my name under each heading; Assignment 2, 5, 6 citations; `CHANGES.md` entry; AI-assistance input to Harshini. **Due to Harshini Fri night.** | Not started | Steps 6 to 21 | A (assembles) |
| 28 | Tests for my pieces | Context, split contract, escalation, disclosure; remove `M2_TASKS` skips and baseline tests for tasks my features unblock. | Not started | Steps 3, 6, 13, 19 | Final |
| 29 | Final steps | `make test`, `make check` on main; fresh clone; `m2-split-final` pushed or merged; `git tag m2` and `git push origin m2`; URL in Canvas. | Not started | Everything | Whole team |

---

## Critical risks

| Risk | Steps | Status |
|---|---|---|
| Harshini can't proceed until my pieces land, and she is away over the weekend | 2 to 7 | Open |
| `agent/context.py` and compaction are unbuilt and worth 6 points together | 6 to 8 | Open |
| The split needs Part 2 on main first | 17 to 21 | Open |
| Overlap with Jess's control, approvals and hold code | 12 to 14 | Open: read her code and message her before building |
| Paid arms: quota, and predictions pushed before the first run | 24, 25 | Open |
| The 2,500-word limit | 27 | Open |

## Questions to settle in the chat

1. Whose file is the Gemini 5xx retry (Harshini's failure 1)? If nobody's, take it.
2. Does B's service restart anything on its own at start-up? (Decides the verdict in Step 11.)
3. Which plan steps are gated at all? (Decides Step 12: few plan steps are sends.)
4. Who takes pass numbers 4 and onward? (The ledger has Passes 1 to 3.)
5. Is the split branch allowed to finish after the Wednesday freeze?

## Log

- 2026-11-18 (work): Steps 2 to 5. `sandbox/disclosure.py` wording changed; CONTRACTS 4.3 written; switches added. Step 6: `agent/context.py` and `tests/test_context.py`. The first full `make test` showed 118 failures; they were a missing `mcp` package in my venv (Jess added it to `requirements.txt` after I set up), not these changes. After `pip install -r requirements.txt` the suite is rerunning. Found a latent bug in the old bridge: it returned only system, messages and tools and dropped any other model-call argument; the new path merges them back.
- 2026-11-18: Read the milestone page, the WhatsApp export (to 12:30pm), `CONTRACTS.md` Section 4 and `M2.md` as it stands, and surveyed the code on `main`. Written `person_C_M2.md` and this file. Found: `agent/context.py` does not exist (the bridge is a fallback); the flat `notes` switch is still in `switches.yaml`; no `approval.*`, `compaction_threshold` or `topology` switches; `sandbox/disclosure.py` still has the placeholder line; `decisions/` does not exist; B already has the add-or-replace classifier and an escalation pause with a hold. Nothing started.
- 2026-11-18 (work, later): merged main (conflicts in `router.py` and `switches.yaml` resolved by the user; I checked the router and switches diffs against origin/main: only my lines differ, Harshini's continuation and date-rule code intact; 54 router and context tests pass). Step 6 closed. Step 7: wrote `agent/session_record.py`, the `search_session` tool, the history, notes and prompt change in `agent/service.py`, and CONTRACTS 4.3.3. Design reason: the old history was the last 4 agent replies only, so nothing from earlier operator turns reached a call and s01 could not pass; a store would not help (the boundary is attention and compaction, Lecture 4 slides 33 and 34), so the record stays in the log and the agent queries it. Added a tool to Jess's surface (`agent/tools.py`, `registry.py`, `catalog.py`, `result_schemas.py`): tell her. Regression run on the history change started.
- 2026-11-18 (work, evening): step 8, two paid dev runs of s01 (see its row). Changes the first run forced: `agent/context.py` estimator weighs characters by class (letters 0.30, digits 1.3, other 0.8; fitted on three paste shapes, 0% to 11% over, never under); `agent/session_record.py` stems search terms; `agent/router.py` shortens a long request for the routing call only (`route_input_shortened` trace line, 12 in the rerun); the budget alone, not the threshold, drops notes and memory. Also made `tests/fake_travel.py:BadArguments` test two tools per call, because the tool list (24) now equals the loop's 24-call cap. Open: the invoices question was answered without a search, so n=1 is not a measure; a candidate for a Part 4 pass (prompt or notes that name the stated facts).
- 2026-11-18 (work, night): wrote my context section in `docs/milestones/M2.md` (step 9 Done, step 8's longest-session figures in it). Ran the broader related set after all the changes: 232 tests, 15 min 36 s, all pass (the two `test_m2_execution` mid-task failures that also fail on clean main are outside that set). Not yet run since the last changes: the full suite (about 38 min) and `make check`. Nothing is committed. Open: step 1 (the chat reply is drafted; I do not know whether it was posted), step 10 (plan path in M2), step 11 (abstraction verdict: needs Jess's answer on start-up), steps 12 and 13.
- 2026-11-18 (work, night): steps 10 and 11 written in `M2.md`. Facts checked in code: `WRITES` = create_trip, draft_booking, request_cancellation, draft_message, send; the rebook plan's surface has no request_cancellation or send; the exception plan runs only under `control.exception=agent` (the default is workflow since Pass 2); nothing resumes a run at start-up. Open with the team: the question is not a plan step (see step 10).
- 2026-11-18 (work, late): phase 3. Built `agent/escalation.py`, `agent/plan_review.py`, tests (6 + 9, all pass), wrote the Part 2 section and C's decision-table block in M2.md and my CHANGES.md entry. Found while checking my own claims: a draft holds no seat, so the escalation is justified as a contradiction with a stated fact, not as an irreversible write. Still to do: the classifier fix (step 14), `approval.rebook=plan` in switches.yaml, the regression run's result, and a note to Jess about the touched files.
- 2026-11-18 (work, night): phase 3 finished. Classifier fix coded (`control.kind_of`), `approval.rebook=plan` set, CONTRACTS 4.3.4 to 4.3.5 updated. Regression run, 23 test files, 371 tests, 23.6 minutes: all pass except the two `test_m2_execution` mid-task add and replace cases, which fail identically on clean main (`entered.wait(5)` at line 146, before any message is sent). Consequence to remember: the service-level mid-task add/replace path is not covered by a passing test in this environment; my classifier change is covered by `test_message_kinds` only. `make check` passes. Not committed. Open: the split (Part 3, steps 17 to 21), the pass (Part 4), and telling Jess which of her files I touched.
- 2026-11-18 (work, late night): Part 3. Built the split on `m2-split` (15 tests), wrote the inventory, gates and record, tagged `m2-split-final` and pushed (user). Main: spliced Part 3 and the C build table into M2.md, CONTRACTS 4.3.6, my team lines, CHANGES.md, and named the tag in `topology`'s about. Caught my own mistake: my first topology edit deleted the escalation switches (make check counted 28 not 30); restored before the commit. Finding for the record: each role's static tool surface costs more definitions than one agent's deferred surface. Open: Part 4 (a pass, the first-failures rows, the final steps), AI-assistance line (the user's), telling Jess.
