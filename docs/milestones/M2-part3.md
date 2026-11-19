## The topology (Part 3, tasks 1 to 4)

Owner: Mulhim (C). Code on the branch `m2-split`, tagged `m2-split-final` (unmerged): `agent/split.py`, `tests/fake_split.py`,
`tests/test_split.py` (14 tests). The record is `decisions/0006-topology.md`. Figures are estimates from
`agent/context.py` (class-weighted, 2026-11-18) and the `m2-build` traces unless a run is named.

**"Would these ever need to talk mid-task?"** (Lecture 6, slide 51; gate 1's evidence, written first). A row per two
components a second agent could take, and the split's roles once named. An empty row is evidence for a split.

| Pair | What each needs from the other while the task runs | The way it would get it | Verdict |
|---|---|---|---|
| Router and executor | the route (thread, flight, dates) at the start; nothing after | a brief at dispatch | empty: splits |
| Planner and executor | the plan first; a revised plan when a checkpoint fails | through a lead between rounds | rare: a few rounds a run at most |
| Executor and critique | the draft before every write, a verdict back, up to three rounds | messages as they work | full: every draft |
| Executor and the outside exchange | the missing field at the start; the stranger's reply hours later, as a new run | a brief and a resume | empty: splits |
| Executor and the memory read | the records before the first call | a brief at dispatch | empty |
| Reader and drafter (the split built) | the reader's IDs and facts at the start; maybe one more search if an option is gone | through the coordinator between rounds | nearly empty; the one need is a second search |
| Coordinator and each role | the brief; the return | brief at dispatch, return at the end | no mid-task chat |

```mermaid
flowchart LR
  Router --> Executor
  Planner -- plan, revision --> Executor
  Executor <-- every draft, up to 3 rounds --> Critique
  Executor -- missing field --> Outside[Outside exchange]
  Memory --> Executor
  subgraph Split on m2-split
    Coord[Coordinator, code] -- brief --> Reader
    Reader -- return contract --> Coord
    Coord -- brief + what the reader found --> Drafter
    Drafter -- return contract --> Coord
  end
```

Where the arrows are many, the parts belong in one agent: the executor and its critique (an arrow per draft) stay together.

**The four gates, per component** (slide 46; stop at the first that fails).

| Component | Gate 1: little talking | Gate 2: result checked alone | Gate 3: buys what one agent cannot get cheaper | Verdict |
|---|---|---|---|---|
| Router | yes (a brief) | yes: its route is validated against the sandbox | **no**: one model call, no loop; nothing to isolate | one agent |
| Planner and executor | yes, rarely a revision | yes: the validator checks the plan, checkpoints check each step | **no**: a plan has at most 16 steps (rebook) or 12 (exception) and runs in order; parallel drafts would save seconds on three keyed writes | one agent |
| Critique | **no**: a round per draft | not reached | not reached | one agent |
| Outside exchange | yes | yes: the thread and the sandbox | **no**: it waits, it does not compute | one agent |
| Reader and drafter | yes (nearly empty row) | yes: IDs the reader returns are checked in the sandbox, the drafts by the end-state check | **no**: see below | one agent; built anyway because it came closest |

*Gate 3 for the reader and drafter.* The three benefits, in order. **Room**: the longest of 39 `m2-build` runs used 53,376
tokens in 11 calls and no single input passed 7,993 tokens, half the 16,000 budget; compaction, notes and `search_session`
already give one agent room (s01, 3.9 times the budget, 5 of 6 on a dev run). **Speed**: the roles run in turn, the reader
before the drafter, so there is nothing to parallelise. **Different tools**: real, and measured, but not cheaper: the reader's
19 definitions are 5,011 tokens and the drafter's 9 are 3,515, against 2,917 for the ten tools the single agent is offered
under deferred loading, so each role's calls carry more definitions, not fewer.

*Gate 4 is not reached* for any component. Where it would apply, my Assignment 6 replaces the 15x and 4x averages:
the split spent 0.50x the single agent's tokens on single tasks and 0.30x on batches (see the record).

**The split built, and what it would buy** (slide 9). A coordinator written as code, and two roles divided by tool surface,
the one strong way to split (slide 11): the reader has no write tool, the drafter has no search and no `send`. Benefit:
**context isolation**, the benefit most likely to hold, and the one a single agent can also get more cheaply (slide 12). It
needs little communication, which the inventory shows; it pays only when the reader's results are large and the drafter
needs only the IDs, which the m2-build tasks do not meet.

**The return contract** (slide 13), a JSON schema every return is validated against and recorded under
(`RETURN_SCHEMA`). The model supplies the status (`found`, `candidate`, `out_of_budget`), the result, what it did not
search and what it could not determine. Code supplies the role, what it searched and what it wrote (from its tool calls),
and what it spent (from the meter): never from what the model says. A role that never returns is recorded `out_of_budget`
by the coordinator, never `found`. What each return cannot say, which is lost for good: the reader's raw search results
(the drafter sees IDs and facts, not the list it was chosen from), and the drafter's reasons for a note on a draft.

**The cheap checks.** The combined end state is read from the sandbox, not from the roles' accounts
(`combined_end_state`, with A's `checks.helpers.end_state` for a task's `expect:`); a planted divergent state fails it
(`tests/test_split.py`). One trace for every agent: `agent_span` lines with `agent`, `parent` and `waits_on`, and an
`agent_return` per role with its model calls, tool calls and tokens. Cycles and writes to shared state: the coordinator
is the only caller of a role, so nobody waits on anybody else and no cycle is possible; only the drafter writes, and
every write is keyed by the registry, so compare-and-set adds nothing.

**One budget.** The coordinator and both roles use the turn's one `Budget` (24 model calls, 80,000 tokens), and every
tool call goes through the same registry and hook; a role's surface is also its registry hook, so a write by the reader is
refused and traced (`denied`), and a code-call program inside a role takes the same limit.

*Tests* (`tests/test_split.py`, all free): a return that breaks the contract is rejected and traced and nothing is
written after it; a role that never returns is `out_of_budget`; a reader's write is refused; every test task runs end to
end, the agent paths (rebook, exception, notice, wrong trip, many results) through the roles, each check read from the
sandbox, inside the budget; the end-state check fails a planted divergence.
