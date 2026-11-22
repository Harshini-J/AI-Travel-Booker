# 0006. One agent, or a coordinator with two roles

Date: 2026-11-18. Owner: Mulhim (C). Status: decided, **one agent**. The split is built on `m2-split` (tag `m2-split-final`)
and stays unmerged.

## The decision

Run the agent path as one agent. `topology: single` in `switches.yaml`; the branch's switch takes `single | split`.

## The gates, per component (Lecture 6, slide 46)

| Component | Result | Evidence |
|---|---|---|
| Router | fails gate 3 | one model call, no loop: nothing to isolate or parallelise |
| Planner and executor | fails gate 3 | at most 16 (rebook) or 12 (exception) steps, in order; three keyed drafts in parallel save seconds, not tokens |
| Critique | fails gate 1 | a round per draft, up to three: it talks every time (M2.md, inventory) |
| Outside exchange | fails gate 3 | it waits for a person; it does not compute |
| Reader and drafter | fails gate 3 | below |

Gate 3 for the reader and drafter, the split that came closest (gates 1 and 2 pass). Room: the longest of 39 `m2-build`
runs used 53,376 tokens in 11 calls and no input passed 7,993 tokens, half the 16,000 budget; compaction, notes and
`search_session` give one agent room (s01, 3.9 times the budget: 5 of 6 on a one-sweep dev run, 248,895 tokens). Speed:
the roles run in turn. Tools: the reader's 19 definitions are 5,011 tokens and the drafter's 9 are 3,515, against 2,917
for the ten tools one agent is offered under deferred loading (class-weighted estimates, 2026-11-18), so each role's calls
carry more. Gate 4 is not reached.

## Assignment 6 (Mulhim, `Da7mMulhim/Agentic-AI-Assignment6`, `reports/LAB_06.md`, commit ef2580e)

Its multiplier, the split's mean tokens over the single agent's: **0.50x on single tasks and 0.30x on batches**, against
the lecture's 15x (Anthropic's figure for typical use, measured against a chat). At a matched budget (one agent given the
split's spend): on single tasks the split passed 12 of 18 and the matched single agent 12 of 18 (an unmatched single
agent 11 of 18, at 48,979 tokens against 24,693); on batches the split passed 0 of 6, the matched agent 1 of 6, the
unmatched one 3 of 6. In 11 of the split's 12 failed runs the first thing that went wrong was one investigator's loop ending on its
wall-clock limit (once its step limit) before it returned. It is a different system (issue triage), so it predicts the cost of the seams and not this system's score.

## The split's tests (`tests/test_split.py`, 15, free)

A return that breaks the contract is rejected, traced, and nothing is written after it; a role that never returns is
`out_of_budget`; a reader's write is refused by the hook; every test task runs end to end with its check read from the
sandbox, the agent paths through the roles, inside the one budget; the end-state check fails a planted divergence (mine and
A's `end_state`); one trace carries every agent with its parent and tokens. No pass has measured one agent against two on
this system, so there is no matched-budget result to link.

## What would reopen it (testable by someone else)

A trip request needing at least three searches that each return the full ten results, plus a policy read (about 12,000
tokens of results), so that one agent's calls pass `compaction_threshold` while it drafts. Run that task three sweeps with
`topology=single` and three with `split`, the split given the single arm's mean tokens as its budget, holding Lecture 6
slide 59's five constants (model, tools, budget, evaluator, test tasks). Reopen if the split passes more of the six runs
and spends no more tokens, and no split run ends on a role that never returned.

## The rejected alternative

Parallel drafters, one per affected passenger, for a rebook. It fails gate 3: three keyed writes, each one tool call,
saves seconds and costs three windows of definitions; and it loses the shared view of the passenger list that the
`passenger_count` checkpoint reads. A separate reviewer agent for the critique was rejected at gate 1.

## What splitting would lose, and what not splitting loses

Splitting loses: tokens (each role carries more definitions than one agent's deferred surface); what a return leaves out (the
drafter sees IDs and facts, not the list the reader chose from); and a failure mode Assignment 6 met, a role that ends
without returning. Not splitting loses: a smaller window per call, if a task's results ever grow past what compaction can
carry, and a reviewer of a different model family, which would be the stronger specialisation than a tool surface alone.

## The spend check on the claim relied on

The claim: a multi-agent system uses about 15x a chat's tokens and one agent about 4x (Lecture 6, slide 15, Anthropic's
report). (1) Did the new system spend more? In Assignment 6, no: 0.50x. (2) Does spending more raise the score? No: the matched
single agent at 26,427 tokens passed 12 of 18, the unmatched one at 48,979 passed 11. (3) Given the same budget, did one agent do as well? Yes: 12 of 18 and 12 of 18.
Two noes credit the design on cost, not on accuracy, and the third yes means the design and the spend cannot be told apart
on accuracy. For this system there is no measured arm, so the third question has no answer here: the split cannot be credited.

## Post-audit evidence note (Jess, 2026-11-22)

The figures above describe the original build and decision. Later t10 runs did
exceed the context limit; bounded code calls now keep intermediate pages outside
the model context. This does not measure a split against one agent. Current tool
bills and clean-commit validation are in M2.md Part 4. The original split tag
predates the semantic end-state and approval corrections proposed in PR #48;
review that branch and deliberately update the submission reference before release.
