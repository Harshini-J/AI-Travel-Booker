# Milestone 1 Team Plan

**Course:** MPCS 57220 · Agentic AI Engineering (Autumn 2026)
**Project:** Travel booker
**Due:** Sun Nov 1, 2026, 11:59 pm

A three-way split where each person owns a slice they can finish alone, and each publishes a short "context card" so the other two (and their AIs) know what exists. Rubric points are approximate, taken from the Milestone 1 table.

---

## Roles at a glance

| Person | Focus | Approx. points |
|---|---|---|
| **A** | World and measurement | ~31 |
| **B** | Agent core and tools | ~35 |
| **C** | Plan, critique and the pass | ~34 |

---

## Person A: World and measurement (~31 points)

**Owns:** `sandbox/`, `app/` product pages, `tasks/`, `checks/`, `README.md`, `experiments/analysis/`

### Builds

- **Mock travel API and data:** traveller profiles (fake passports and company card, marked `SYN-`), travel policy, flights, hotels, a fixed "now", pending bookings, and run-ID stamping.
- **`seed(task)` and `seed(None)`**, including strangers' emails (traveller requests, airline changes) arriving on the channel.
- **Product pages:** trips, one trip with its bookings and thread, traveller profiles, a pending-bookings list, and a manual search/book.
- **Test tasks:** at least 5, plus 1 in `tasks/dev/`, each with a check that reads the sandbox, and a `run_check` test per check.
- **The analysis script**, and running the baseline sweeps.

### Writes in `M1.md`

- Part 1 tasks 1 to 3
- The action table and approval line (drafted with B and C)
- The trifecta
- The team section

### Publishes first (day 1)

Sandbox function stubs returning fixed fake data, so B and C are never blocked.

---

## Person B: Agent core and tools (~35 points)

**Owns:** `agent/service.py`, router, agent loop and its bound, registry, tool definitions, `switches.yaml` control, strict and examples groups

### Builds

- **`operator_turn`** and the routing of each case to the agent path or a workflow.
- **The agent loop** with a step limit, token budget and wall clock, plus named end reasons through `trace.end`.
- **The registry:** boundary validation, call record, fail-closed hook, retries, fixed tool order, and keys on every write.
- **Tool definitions** (first draft, then the rewrite), the cost-of-definitions script, and the live bad-argument runs.
- **The pending-booking tools**, such as `draft_booking`. No tool does anything below the approval line.

### Writes in `M1.md`

- Part 1 task 5 (the four gates)
- The build table's control-flow labels
- All of Part 3
- The tool table

### Publishes first

`docs/CONTRACTS.md` with tool names, arguments, result shapes, switch names, end-reason names and the key formula, so C can write against them.

---

## Person C: Plan, critique and the pass (~34 points)

**Owns:** `agent/plan.py`, `agent/critique.py`, `experiments/LEDGER.md`, the plan and critique switch groups

### Builds

- **Plan machinery:**
  - plan schema
  - validator (tool exists, no forward dependencies, observable outcomes, step limit, orphan check)
  - re-plan bound
  - checkpoints
  - reviser
  - executor held to the plan
  - the diff and repeat-call detectors
- **The critique loop** on an outside signal, for example checking an itinerary draft against the policy and the booking record, with a round bound and a log.
- **The pass:**
  - read the baseline's runs
  - choose the pass
  - write the prediction (pushed before the first measured run)
  - build the fix
  - write the ledger entry

### Writes in `M1.md`

- Part 2 (both cases for plan and critique, step-size lines, the "does it know what it did" inventory)
- Part 4's tables
- The table of passes

### Publishes first

The plan step schema and the critique interface, so B can call them.

---

## Shared context mechanism

Each person keeps one file, `docs/context/A.md`, `B.md` or `C.md`, with the same headings:

1. What I built and where it lives
2. Functions or interfaces others may call
3. What is stubbed or half done
4. What I need from the others
5. Decisions I made and why

Each AI reads all three cards at the start of a session. The cards also feed `M1.md` and the decision table.

---

## Overlap that keeps everyone informed

- **Day 1, asynchronously:** all three read and comment on `docs/CONTRACTS.md` and the action table.
- **Cross-review** (each review is one pull request comment):
  - A reviews B's tool definitions against the sandbox.
  - B reviews C's plan schema against the registry.
  - C reviews A's checks against what a plan should produce.
- **Baseline traces:** everyone reads them together, since each person's part shows up in the failures.

---

## Rough timeline

| Dates | Milestone |
|---|---|
| Oct 22 to 23 | Repo, sign-up, contracts, stubs, action table |
| Oct 24 to 26 | Each person builds their slice |
| Oct 27 | Merge and one crude end-to-end run |
| Oct 28 to 29 | Fixes, code freeze, baseline |
| Oct 30 to 31 | Pass and write-up |
| Nov 1 | Fresh-clone check and tag |

A is lighter after the first few days and C depends on B's registry, so A also supports the baseline reading and B can pair with C if the plan work slips.

**Open decision:** the approval line for bookings and itineraries (what the system does alone, and what a person approves first).

---

## Milestone 1 criteria with owners

Where a criterion needs input from more than one person, the primary owner is listed first, with supporting people in brackets.

### The build and the loop's record

| Criterion | Where in this milestone | Pts | Owner |
|---|---|---|---|
| Runs from a clean checkout: `make app` serves the app, the runner takes every test task end to end, `make check` passes | Part 1, task 6 | 3 | **A** (all: `make check`) |
| The first version: three properties, strangers' input on the outside channel, the console through the one entry point, a product page through `sandbox/` | Part 1, task 2 | 4 | **A** (B: console entry point) |
| Test tasks and checks: five or more, both paths covered, two on the agent path, each check reading the sandbox for every effect, tested | Part 1, task 3 | 4 | **A** (B and C: path coverage, plan and critique tasks) |
| The routing, the agent path and the workflows: tools traced in full, end reasons recorded, the agent path's bound tested | Part 1, tasks 4 and 5 | 5 | **B** |
| The plan, built and tested where the decision table says yes: validated first, re-plan bound, revision only at a named checkpoint, executor held to it, detectors and diff | Part 2, task 1 | 4 | **C** (B: executor hooks) |
| The critique loop, built and tested where the decision table says yes: outside signal, rounds bounded and logged, a held draft never sent | Part 2, task 2 | 4 | **C** (B: `draft_*` attachment) |
| The registry: every call validated, retried in code where a retry can work, keyed and recorded, tools in a fixed order, a hook that fails closed, tested | Part 3, tasks 2, 4 and 5 | 5 | **B** (A: sandbox-side keys) |
| The rewritten tools, and errors a model can repair from, live | Part 3, tasks 3 and 4 | 4 | **B** |
| The baseline measured from `results/`, each switch set by the decision table, latency per turn included | Part 4, task 1 | 3 | **A** |
| The pass, from a problem seen, with the table of passes | Part 4, tasks 3, 4 and 6 | 11 | **C** (A: runs the arms) |
| The analysis script: every number from your runs recomputes from `results/` | Part 4, task 5 | 3 | **A** (B and C: record fields) |

### The write-up

| Criterion | Where in this milestone | Pts | Owner |
|---|---|---|---|
| The task is real, its use cases named, its test tasks a working day's, and the check reads the environment | Part 1, tasks 1 and 3 | 5 | **A** |
| The baseline's runs read: the first thing that went wrong, with its run ID and trace line | Part 4, task 2 | 6 | **C** (A: runs the baseline) |
| The agent's boundary: four gates argued for the two example use cases, every use case's path in the decision table, any design changed to pass a gate | Part 1, task 5 | 9 | **B** (A: domain evidence) |
| Components in the build table labelled by where control lives, with pattern and place on the spectrum | Submitting, the build table | 2 | **B** (C: labels for planner-executor and critique) |
| Every action on the grid with what happens if it is wrong and its undo path, a defensible approval line, the trifecta stated honestly | Part 1, task 7 | 6 | **A** (B and C: draft with A) |
| The plan and the critique: where each helps and where it does not, argued by the lecture's test, Assignment 2 result cited, steps sized, every use case and outgoing action in the decision table | Part 2 | 6 | **C** |
| "Does it know what it did?": a row per step of one planned use case and one on the loop | Part 2, task 3 | 3 | **C** |
| The tool table, grown from the action table: result bound, error contract, who may call it with the narrowest credential | Part 3, task 1 | 5 | **B** |
| Examples and strict mode, each where it helps and where it does not; failures by shape; rewrite table; definition cost; key formula; "Did the effect happen?" for every write | Part 3, tasks 3 and 5 | 5 | **B** |
| Ownership by role and name, each part's owner named under its heading and on the ledger entry | Submitting, the team | 3 | **A** (each person names their own parts) |
| **Total** | | **100** | |

### Points per person

| Person | Points |
|---|---|
| A | 31 |
| B | 35 |
| C | 34 |

### Items with no owner in the plan yet

These feed several rows above but are not assigned, so someone should take them (suggested: A):

- The decision table (shared across all five columns)
- `CHANGES.md`
- The AI assistance line that ends `M1.md`