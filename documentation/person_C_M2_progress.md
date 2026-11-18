# Person C, Milestone 2: Progress

Tracks each step of `person_C_M2.md`. Update it with every change. The M1 log is `person_C_progress.md` and stays as it was.

Last updated: 2026-11-18 (steps 2 to 5 done; step 6 built, full-suite check running)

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
| 6 | `agent/context.py` | Assembly inside `context_budget` for every call; rule for what doesn't fit; sources labelled; omissions traced; tests. `agent/context_bridge.py` picks it up with no other edit. `agent/context.py` built; `context_bridge.py` now calls it and keeps the other kwargs; `tests/test_context.py` (14 tests) pass. Full `make test` rerunning after installing `mcp` into the venv. | In progress | Step 2 | B (console), A (s01) |
| 7 | Notes and compaction | Notes outside the conversation, no stranger words, never in a planner call; compaction past `compaction_threshold` (clear old tool results, then summarize, never the task); tests. | Not started | Step 6 | A (s01) |
| 8 | Run s01 | Free run, then one paid run showing compaction in the trace. Longest session of each kind, in tokens. | Not started | Steps 6, 7, A's check, provider error fixed | Part 4, write-up |
| 9 | Long context or retrieval | One line per large input, by slide 30. | Not started | Step 8 | Write-up |
| 10 | The plan path in M2 | Plan fields in the checkpoint; steps marked read, keyed or unkeyed with one argued example each; irreversible steps last; the question as a plan step. | Not started | B (replay fields, `sandbox/questions.py`) | Write-up |
| 11 | The orchestration abstraction | Slide 43's four questions, slide 40's three; honest verdict (recovery aid or guarantee). | Not started | B (what start-up does) | Write-up |

---

## Phase 3: Part 2, approval and escalation

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 12 | Approval at the plan or per action | Decide per use case with a plan; plan review screen listing every gated action; switch `approval.<use case>`; tests; Assignment 5 citation. | Not started | Step 5, B (decision log, `pending_approvals`) | A (screens), Part 4 |
| 13 | The escalation | At least one named signal, packet, hold, timeout, daily cap; reuse B's `escalation_packet` and `queue.hold`; tests including a new-session resume. | Not started | B (hold, resume), A (memory, queue) | A (asks inventory) |
| 14 | Review add-or-replace | Check B's `agent/control.py` against the spec (queue default, bound, whether any message is rejected). One line if it matches. | Not started | B | Write-up |
| 15 | Disclosure, law and frameworks | EU AI Act's two questions, Article 50, Colorado and California, the three-framework placement, a logged refusal. | Not started | Step 3 | Write-up |
| 16 | Decision-table rows, boundary rows | Approval and escalation entries; confirm the (C) "Which boundary lost it?" rows against what I build. | Not started | Steps 6 to 13 | A (assembles `M2.md`) |

---

## Phase 4: Part 3, the topology

| # | Step | Description | Status | Depends on | Needed by |
|---|---|---|---|---|---|
| 17 | Inventory and sketch | "Would these ever need to talk mid-task?", a row per pair of components, Mermaid sketch. Written first. | Not started | C | Step 18 |
| 18 | Four gates per component | In order, evidence per gate, a decision-table row per component; Assignment 6 multiplier. | Not started | Step 17 | Steps 19, 20 |
| 19 | Build `m2-split` | Coordinator and at least two roles by tool surface; JSON-schema return contract; end-state check; one trace with parent IDs; shared budget; `topology` switch; tests. | Not started | Part 2 on main (Steps 12, 13) | Part 4 |
| 20 | `decisions/0006-topology.md` | Verdicts, tests, decision, reopening condition, rejected alternative, spend check. | Not started | Steps 18, 19 | Write-up |
| 21 | Merge or tag | Merge only on a favourable matched-budget pass; otherwise tag `m2-split-final` and add `topology` (single) to `switches.yaml` on main. | Not started | Steps 19, 20, Part 4 | Final |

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
