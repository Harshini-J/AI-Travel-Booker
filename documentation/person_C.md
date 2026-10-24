# Person C: Step-by-Step Breakdown

Part C in the order you'd do it.

- **Needs** marks what must exist first.
- **Blocks** marks who is waiting on you.

---

## Phase 1: Contracts and design (Oct 23)

1. **Read `CONTRACTS.md`, the action table and the use-case list.** Confirm which agent-path use case gets a plan (probably the operator's bulk request) and which outgoing action gets a critique (probably the itinerary or options email).
   *Needs A and B's day-1 drafts.*

2. **Publish the plan step schema.** Each step has a tool, arguments, `depends_on`, an observable outcome, and `"$fill"` for run-time arguments.
   *Blocks B (registry validation) and the executor work.*

3. **Publish the critique interface.** It takes a draft plus context and returns pass or fail with a reason, with a round bound and a log event per round.
   *Blocks B (where it attaches to `draft_*`).*

4. **Agree on names with B.** Settle your end reasons (re-plan bound, draft held at bound), your switch names (`plan.<usecase>`, `critique.<action>` with `off | external`) and the record fields you write (diff labels, repeat flags, revisions, rounds).
   *Blocks A's analysis script.*

5. **Create `docs/context/C.md`.** Use the five headings.

---

## Phase 2: Logic you can build before B is ready (Oct 24 to 26)

6. **Validator.** Rules:
   - tool exists
   - no forward dependency
   - observable outcome
   - step count within the use case's limit (with a written reason)
   - the orphan check

   Add the re-plan bound, ending the run with a named reason, telling the operator, and writing nothing stamped with the run ID.
   *Needs your schema and the tool list from `CONTRACTS`.*

7. **Planner.** It sees only the operator's request, the tool list, and record IDs and counts, never stranger text, and it stops after writing the plan. The plan is logged before the first call. Set the reasoning effort with a one-line reason.

8. **Checkpoints and reviser.** Add at least one checkpoint per planned use case, with a code check that can fail. The reviser works from status, counts and IDs only, never changes completed steps, validates each revision, logs a new version, and is bounded per run.

9. **Critique check.** An outside-signal verifier that returns pass or fail with a reason, for example the itinerary against the policy and booking record. It must not read the test task's check or expected answer.
   *Needs A's sandbox stubs (policy, bookings).*

10. **Fake-model tests for the above.**
    - A fake planner that always writes an invalid plan
    - A revision that fails validation
    - A draft that fails then passes
    - A draft still failing at the bound

---

## Phase 3: Integration (Oct 27)

11. **Executor.** It runs, retries or halts steps, and refuses and traces any off-plan call.
    *Needs B's registry and loop.*

12. **Diff and repeat-call detector.** The diff labels steps executed, skipped, out of order or extra. The repeat check hashes every agent-path call, planned or not.
    *Needs B's call record and loop hook.*

13. **Wire switches and the critique attachment.** The router reads your switches, and the critique runs before the pending record is written.
    *Needs B's router and `draft_*` tools.*

14. **Remaining tests.**
    - An off-plan call is refused
    - A valid plan runs in order
    - A failed checkpoint gives a revised plan
    - The diff labels a skipped step
    - A passing draft is written once

    *Needs A's tasks with the right use cases. Ask A for a plan-yes task, a critique-yes task and a seed that plants the unexpected finding.*

---

## Phase 4: Write-up inputs (Oct 27 to 29)

15. **Draft `M1.md` Part 2.** Cover the yes and no case for each of plan and critique, each argued by the lecture's test. Cite a member's Assignment 2 result (whose repo, which numbers). Give each checkpoint's check in a sentence, each critique's check and round bound, and the path that drafts the action.

16. **Step-size lines.** For one real plan, give each step a line on both tests and say what you changed if one fails.
    *Needs real-model runs.*

17. **"Does it know what it did?" inventory.** A row per step of one planned use case and one loop use case.
    *Needs B's trace and record details.*

18. **Your rows elsewhere.** Add the plan and critique columns to the decision table and build-table rows with control-flow, pattern and spectrum labels for the planner-executor and critique loop. Add your `CHANGES.md` entries.
    *Needs whoever integrates `M1.md`.*

---

## Phase 5: The pass (Oct 29 to 31)

19. **Read the baseline.** Use every record and trace, and for planned runs ask slide 52's four questions in order. Write the first-failures table with run IDs and `file:line`.
    *Needs A's three baseline sweeps (blocked until about Oct 29) and A's analysis script.*

20. **Choose the fix** by the lecture's test and write the ledger's "Why this fix."

21. **Build the fix behind a switch** (with `added:` if new). Commit all code before running either arm.

22. **Push the ledger prediction before any measured run.** Don't amend it afterwards.

23. **Run both pass arms under new names,** differing in that switch alone.
    *Needs A to run them, or you with A's runner, and API budget.*

24. **Fill the ledger entry** (every field, owner named, links to the pass's own arms only) and the table of passes, with your measures from the analysis script.
    *Needs A's script to compute your measures.*

25. **Finish the Part 4 tables** and set `switches.yaml` to the verdict.

---

## Phase 6: Final (Nov 1)

26. **Fresh-clone check.** Confirm your pieces pass `make test` and `make check`, name your ownership under your headings, and add your line to the AI assistance disclosure.

---

## Your two critical risks

| Risk | Steps | What to do |
|---|---|---|
| Waiting on B's registry and loop | 11 to 13 | Ask B for a minimal working version by Oct 26. |
| Waiting on the baseline | 19 to 24 | The baseline can't start until everyone's code is frozen, so Oct 30 to 31 is tight. Having the pass candidates and metrics ready in advance saves you time. |