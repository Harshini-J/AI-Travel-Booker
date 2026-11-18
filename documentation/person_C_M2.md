# Person C, Milestone 2: Step-by-Step Breakdown

Part C in the order you'd do it. Due **Sun Nov 22, 11:59pm**. The M1 version is `person_C.md` and stays as it was.

- **Needs** marks what must exist first.
- **Blocks** marks who is waiting on you.
- **Where** marks the file you will work in. `(B)` and `(A)` mean the file is Jess's or Harshini's: ask before editing it.

Sources: the milestone page (`Project Milestone 2.html`), the WhatsApp export up to 12:30pm on Nov 18, `docs/CONTRACTS.md` Section 4, `docs/milestones/M2.md` as it stands, and the code on `main`.

---

## Where things stand (Nov 18, 12:30pm)

**Already on main, so don't rebuild it:**

- Jess (B) has checkpoints and resume, the outside wait, the policy hook, the approvals page functions, stop, cancel, resume and rollback, the `/add` and `/replace` classifier, the memory read, MCP, deferred loading and code calls. Her handoff note says 641 tests pass.
- Harshini (A) has memory, effects, queue, screen facts, check helpers, tasks t08 to t13 and s01, and the first build run (`results/m2-build`, 27 of 39 passed).
- `agent/context_bridge.py` is a fallback that calls `agent/context.py:assemble_context` as soon as that file exists.

**Not built yet, and all of it is yours:**

- `agent/context.py`: assembly, notes and compaction.
- The `notes.<kind>` group (the flat `notes` switch is still in `switches.yaml`) and `compaction_threshold`.
- `approval.<use case>` switches and the plan review screen.
- The escalation signals, the daily cap and the packet.
- The Part 3 split (`m2-split`) and `decisions/0006-topology.md`.
- The three-framework write-up and the EU/Colorado/California write-up.
- The final agent line wording, and `topology` in `switches.yaml`.
- Your parts of `M2.md`, `CHANGES.md` and the ledger.

**Dates that matter:**

- Code freeze was agreed as **Wed Nov 18 night**. Harshini is away over the weekend and needs your parts before she can run `m2-build-2`, so Steps 1 to 6 should land on main today (at least 1 to 5; Step 6 is the biggest).
- The split lives on its own branch, so it can finish after the freeze. Say so in the chat.

---

## Phase 0: Reply in the chat (do now, 10 minutes)

1. **Answer Harshini's questions to you.** Short, in the WhatsApp group.
   - `context_budget`: 16,000 is fine. Jess already added it with `added: 2026-11-17`.
   - The agent line: you will confirm the wording today (Step 3).
   - Her pass: yes, take the router pass (`depart_date` guessed from "next month"). It is a router change, not mine.
   - Her failure 1 (Gemini 5xx with no retry): say whose file it is. Probably `agent/gemini.py` or Jess's loop. If nobody claims it, take it, because it zeroed s01.
   - Her failures 2 and 3 (continuation after Maya's reply; `request_cancellation` under deferred loading) are Jess's. Say so.
   - Confirm the (C) rows of "Which boundary lost it?" (Step 16).
   - Tell both of them the freeze exception for the split branch.

---

## Phase 1: Unblock the others (Wed Nov 18, today)

2. **Publish the `assemble_context` signature.** CONTRACTS 4.2.4 proposes `assemble_context(*, purpose, system, messages, tools, memory, notes, budget, trace)`, returning `system`, `messages`, `tools`, `used_memory_ids`, `omitted` and `input_tokens`. Confirm it, or change it, in a new subsection of CONTRACTS Section 4 (4.3, "C interfaces"). Also settle:
   - `purpose` values: planner, executor, answer, routing, repair, critique, and the split's roles.
   - Planner input excludes notes and stranger text.
   - Mandatory content that cannot fit is rejected, not truncated.
   - Memory is touched only when included.
   - The trace line for omissions.

   *Blocks B's service wiring and A's s01 task.*

3. **Fix the agent line's wording.** Replace the placeholder in `sandbox/disclosure.py` (A's file; the wording is yours). It must say an automated agent wrote the message and how to reach a person, and must not match A's "asks the operator a time" regex. Then confirm in CONTRACTS 4.1.6 (OPEN item 2) that `disclose()` is the one function every send passes.
   - Check that every send path calls it: loop, workflow, plan and code-call program. The approval preview must show the line.
   - Tests: a send built without the line, called through the registry directly, leaves the thread unchanged and logs the refusal. Every task's check uses `sent_by_agent`.
   - Where: `sandbox/disclosure.py` (A), `policy/hook.py` (B), `tests/`.

   *Blocks A (checks), B (hook).*

4. **Answer OPEN item 3** (CONTRACTS 4.1.1): the planner reads memory only through `recall(for_planner=True)`. Confirm this against Step 2.

5. **Switches.** In `switches.yaml`, long form with `added:`:
   - Replace the flat `notes` switch with a `notes` group, one switch per kind of session that needs notes (for example `notes.console`), each `off | on`. Check that nothing reads the flat name.
   - Add `compaction_threshold`.
   - Add `approval.<use case>` for each use case with a plan (rebook, exception), each `per_action | plan`.
   - Add `topology` (`single | split`, or `single` only if the split is not merged).

   Leave the settings at your best guess until the decision table and the passes fix them. `make check` must pass.

   *Blocks Jess (the console reads `notes`), Harshini (her tests and pass arms name the switches).*

---

## Phase 2: Part 1, context (Wed night to Thu)

6. **Build `agent/context.py`.** Where: `agent/context.py`, using `agent/context_bridge.py`'s call site.
   - Every call on every path is assembled inside `context_budget`, tool definitions included. Estimate as characters ÷ 4.
   - Write down the rule for when things don't fit:
     - what comes first;
     - what is shortened or left out;
     - what goes in together or not at all;
     - what goes in only as an ID the agent can fetch.
   - Label every piece with its source. Stranger text is labelled as theirs.
   - The trace records what was left out.
   - When assembly cannot make a call fit, compaction runs.
   - Tests on a fake model:
     - given more than the budget, the call fits and follows the rule;
     - stranger text is labelled;
     - omissions are traced;
     - no stranger words reach the notes or a planner.

   *Needs Step 2. Blocks A's s01, B's console.*

7. **Notes and compaction.**
   - Notes: a record outside the conversation, kept up to date, holding identifiers and status and never the stranger's words. They go into the executor calls and the calls answering the operator, never the planner's.
   - Compaction runs past `compaction_threshold`, which is at most the budget minus what every call carries.
     - Clear old tool results first (no model call).
     - Then summarize older turns.
     - Keep recent turns word for word.
     - Never summarize the task. In a console session, the operator's current request stays whole in every call.
   - The session's own record lives outside the window: notes plus an event log the agent can query.
   - Tests: a session past the threshold compacts with a trace line and the notes come through unchanged.

   *Needs Step 6.*

8. **Run s01.** The long session has to compact and reach the end with every call inside budget. Keep the model calls times the budget below the 400,000 `session_token_ceiling`.
   - Free fake-model run first (`tests/test_long_session.py` exists).
   - Then one paid run to see compaction in the trace. A's `m2-build-s01` scored nothing because of a Gemini error (Step 1).
   - Find the longest session of each kind (console day, a single run) in tokens, for the write-up.
   - Needs A's check, B's console wiring.

9. **Long context or retrieval, per large input.** Say which for each input too big to carry whole: the 60k-token pasted material in s01, a large set of bookings (t10), the policy file, threads. One line each, argued by slide 30's rule (fits and an error is costly: carry whole; large or cost matters: retrieve broadly and filter in code).

10. **The plan path in M2 (Part 1, task 2).**
    - Plan fields in the checkpoint: confirm with B that `plan` and `step_status` in `agent/replay.py` carry the validated plan.
    - Mark each plan-path step as read, keyed write or unkeyed write.
    - Give one argued example of each.
    - Give one step that needs a checkpoint and one that does not.
    - Check irreversible steps come last in the plans (t06's cancellation versus draft order).
    - The question to a stranger is a plan step whose result may be "nothing to ask" (t08, CONTRACTS 4.2.4). Add it to the plan schema or the planner's tool list if it isn't there. Use `sandbox/questions.py` (B's file).

    *Needs B's replay fields.*

11. **The orchestration abstraction (Part 1, task 8).** Answer slide 43's four questions for each part of the system, then slide 40's three questions (supervisor, journal, key) for what you run, the wait included. Be honest: nothing restarts a run without a person, so it is a recovery aid unless B builds a supervisor. Ask Jess what her service does at start-up before you write the verdict.

---

## Phase 3: Part 2, approval and escalation (Thu)

12. **Approval at the plan or per action.** Where: `agent/planned.py`, `agent/approvals.py` (B), `sandbox/facts.py` (A).
    - Decide per use case with a plan (rebook, exception): is the gated step's content fixed in the plan, or known only when it runs?
    - Show one of each, argued. Leading guess: **plan** where the gated step's recipient and text are fixed by the plan, **per action** where a reply is written from a stranger's answer. Read the ranking table in `M2.md` first, because few plan steps are gated at all (bookings are drafted, and the send is the gated class).
    - Build the plan review screen:
      - it lists every gated action with what each will do;
      - a gated action the plan did not list, or any revision, crosses the gate again;
      - say when the review is asked (a plan whose gated step may be skipped asks on runs that never reach it);
      - say what still checks each step's output.
    - Switch `approval.<use case>`.
    - Tests: a use case at plan runs a listed gated step unasked, and one the plan does not list asks.
    - Cite a member's Assignment 5 result (whose repository, which numbers).

    *Needs B's decision log and `pending_approvals`.*

13. **The escalation.** Build at least one signal. Candidates, with the data they need:
    - a contradiction with stored memory (`memory.contradicts`, A's, already there);
    - a failed check (the critique held at its bound);
    - the same step blocked three times;
    - a tool result your code cannot interpret.

    Not "low confidence". Four decisions: the trigger, the packet, the hold and the budget.
    - Packet: three non-empty fields (what it attempted, why it stopped, what it needs), shown on the console, with the held run in the queue. B's `service.py` already writes `escalation_packet` and calls `queue.hold` on a paused run. Reuse it, don't duplicate.
    - Hold: the run checkpoints and nothing proceeds. No answer before the timeout ends it held, never approved. An answer in a later console session resumes it.
    - Daily cap: past it, the run is held with no packet and marked over the cap in the queue (`held_over_cap`).
    - Show one use case a signal covers and one it does not, each argued.
    - Tests: the signal fires, the packet has three non-empty fields, one checkpoint and no write; operator silent, run ends held with no write; answered in a new session (a test in `tests/`), it resumes with no duplicate.

    *Needs B (hold, resume), A (memory, queue).*

14. **Add-or-replace classification.** B built it deterministically (`agent/control.py`: `/add`, `also`, `/replace`, `instead`, `actually`; 20-message bound). Review it against the spec: queue is the default, the bound is stated, say whether any message takes the "reject" way, and a model that decides must be confirmed by the operator (B says hers doesn't use one). If it matches, write one line confirming it. If not, tell Jess.

15. **The disclosure write-up.** The EU AI Act's two questions answered for your system (what is it used for; does it talk with people or make content), Article 50, and whether Colorado's or California's rules on human review would reach it. Plus the three-framework placement (Knight Institute levels, Interface and Ada Lovelace levels, CSA tier) and what the tier owes, from the frameworks' own text, with where in this milestone you meet each. Add a refusal your hook logged for a send without the line (from Step 3's test).

16. **Ranking and column rows you own.** Add the approval-at-plan and escalation entries to the decision table. Confirm the (C) rows of "Which boundary lost it?":
    - the operator's current request: kept whole in every call (compaction);
    - a fact stated early in s01: notes, outside the conversation;
    - earlier work asked about late: the sandbox's rows and the session's event log;
    - what a call left out: the trace line assembly writes.

    Send corrections to Harshini.

---

## Phase 4: Part 3, the topology (Thu to Fri)

17. **Inventory and sketch (write first, it's gate 1's evidence).** "Would these ever need to talk mid-task?" A row per pair of components a second agent could take (router, planner, executor, critique, drafting, outside exchange, memory read) and the split's roles once named: what each needs from the other, and by what route (through a lead, by message, through shared files). Draw the sketch as Mermaid with an arrow for each mid-task need. Where the arrows are many, merge.

18. **Four gates per component, in order, stop at the first no.** Give a line of evidence for each gate reached, add a row per component to the decision table. Gate 4 uses a member's Assignment 6 multiplier (whose repository, which numbers) in place of the 15× and 4× averages.

19. **Build the split on `m2-split`**, branched from main once Part 2 is merged:
    - A coordinator and at least two roles split by tool surface (for example a reader with read tools only, and a drafter with `draft_*` and `send`).
    - Every agent's calls go through the same registry and hook, so the policy, keys and stop hold for all of them.
    - One token budget per task, shared by the coordinator and every role.
    - Return contract: a JSON schema, validated on every return and recorded in the trace. It has the result, a status (found, candidate, out of budget), what it searched and didn't, what it spent (from tool calls, never from the model's words) and what it could not determine.
    - Cheap checks: the combined end-state check read from the sandbox (`checks.helpers.end_state`, A's), plus one trace for all agents with parent IDs, who waits on whom and tokens per agent. Add cycle detection and keyed compare-and-set writes, or one line saying it needs neither.
    - `topology: single | split` in `switches.yaml`.
    - Tests: a bad return is rejected and traced; the end-state check fails a planted divergence; the split runs every test task end to end inside the one budget.

    *Needs Part 2 on main.*

20. **Write `decisions/0006-topology.md` on main.** The gate verdicts with evidence and the Assignment 6 result; the split's tests; the decision (one agent, or a split for a named part of the work); a testable condition that would reopen it; the rejected alternative and why it lost; what you lose by splitting and by not splitting; the spend check on any published multi-agent claim you relied on (or one line saying you relied on none).

21. **Merge or tag.**
    - Merge only if the gates passed, the tests pass and a pass measured the split against one agent at the same budget with the split ahead. Otherwise tag the branch's last commit `m2-split-final` and push the branch and the tag.
    - If not merged, add `topology: {setting: single, values: [single], added: <date>}` to `switches.yaml` on main, its `about:` naming `m2-split-final`.

---

## Phase 5: Part 4, the pass (Fri to Sat)

22. **Read the build.** A's `results/m2-build` (27 of 39) plus `m2-build-2` after the fixes. Failures that are yours: s01 (context, once the service error is out of the way), and anything about notes, compaction and approval. Failures that aren't yours: the four A listed, which belong to B, to A's router pass and to the provider. Add your rows to the first-failures table with run IDs and trace lines.

23. **Propose one pass from your own failures** and tell Harshini by Fri morning (the team picks the best of three, at least two in total). Candidates by the lecture's test:
    - A late action in s01 ignores an early fact: notes on or a smaller context (Lecture 4, slides 33 and 34). Measure: facts used and questions right, per arm.
    - More asks than a person reads: approval at the plan (Lecture 5, slides 54, 62, 18 and 30). Measure: asks per run and per day, gated actions the approved plan did not list.
    - An escalation: irreversible writes after a signal, escalations per run against the cap.
    - The split against one agent: only if the gates passed. You run its arms on `m2-split` and bring each folder to main with `git checkout m2-split -- results/<arm>`.

    Pick the one that matches a real failure, not the most interesting.

24. **Build the fix behind a switch** (with `added:`), commit all the code, then **push the ledger prediction to main before any measured run**, and never amend it. Numbering continues from the ledger's last entry (Pass 3 at the moment, so yours is at least Pass 4, and Jess and Harshini may take 4 and 5 first: coordinate).

25. **Run both arms under new names**, differing in that switch alone, scripted operator answering every ask the same way in both arms. Report runs passed, tokens, latency per turn and the fix's own measure. Tell Harshini which measures your pass needs for `experiments/analysis/travel.py`, ahead of time. Watch the API quota (M1 lost one arm to it).

26. **Fill the ledger entry** (every field, owner named, links to the pass's own arms) and your row in the table of passes. Set `switches.yaml` to the verdict, and set every switch no pass measured by the decision table. Honest negative results earn full marks.

---

## Phase 6: Write-up and final (Sat to Sun)

27. **Your sections of `docs/milestones/M2.md`**, each with your name under its heading. Send Harshini everything by **Fri night**, because she assembles and she is away over the weekend. The M2 target is about 2,500 words for Parts 1 to 3 and the team, tables excluded.
    - Build-table rows: context assembly, notes and compaction, the approval gate (plan), the escalation, disclosure, the split.
    - Decision-table rows: notes and compaction per kind of session, the approval switches, each escalation signal, each gate per component.
    - Part 1: the context rule, the budget and threshold, what the notes hold, long context or retrieval, the plan path's steps marked, the abstraction verdict, your (C) boundary rows.
    - Part 2: approval at plan versus per action, the escalation, the disclosure and legal write-up, the three-framework placement, the ask count with the predictors you own.
    - Part 3: inventory, sketch, gates, benefit and condition, the link to the record.
    - Assignment citations (say whose repository and which numbers): **Assignment 2** for Part 1 task 6 (yours, `Da7mMulhim/Agentic-AI-Assignment2`, `reports/LAB_02.md`); **Assignment 5** for the approval-at-plan row (the member whose numbers are best); **Assignment 6** for Part 3.
    - Add your `CHANGES.md` entry: what you added, removed and limited, plus any Assignment or course code you reused and whose repository.
    - Send Harshini your AI-assistance input; she merges it into the one line.

28. **Tests for your own pieces.** Context, the split contract, escalation and the disclosure, each with a test that reads the sandbox. When a task you unblock passes, remove its `M2_TASKS` skip entry and its baseline test (t08, t09, t10 are Jess's).

29. **Final steps.** On `main`:
    - `make test` and `make check` pass.
    - Fresh-clone check: `git clone . ../m2-check`, then `make setup` and `make app` inside it.
    - Split branch pushed and tagged `m2-split-final` (or merged).
    - Commit, then `git tag m2` and `git push origin m2`. **A tag you haven't pushed hasn't been submitted.**
    - Post the repository URL on the milestone in Canvas.

---

## Your critical risks

| Risk | Steps | What to do |
|---|---|---|
| Harshini can't proceed until your pieces land, and she is away over the weekend | 2 to 7 | Land `context.py`, the agent line and the switches today. Everything else may follow, but not later than Friday night. |
| `agent/context.py` and compaction are the biggest unbuilt piece, and the rubric gives context 3 points, notes and compaction 3 | 6 to 8 | Build assembly first with the bridge's existing behaviour as the floor. Compaction can be simple (clear old tool results, summarize the rest). |
| Your split branch needs Part 2 on main, and the split is only worth doing well if there is time for a pass | 17 to 21 | Write the inventory and gates first (that's where the marks are, "what is read is the argument, not the topology"). A split that fails its gates and is tagged unmerged is a full-marks answer. |
| Ownership overlap with Jess: she has already built control, approvals, the escalation pause and the hold | 12 to 14 | Read `agent/control.py`, `agent/approvals.py` and the pause path in `agent/service.py` before building anything new. Confirm what is yours with Jess in one message. |
| Paid arms: quota, plus every pass prediction must be pushed before its first run | 24 to 25 | Push the prediction before anything measured. Check the API quota first. |
| The 2,500-word limit | 27 | Argue each decision in a few lines. Tables don't count. |
