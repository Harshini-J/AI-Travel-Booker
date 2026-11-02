# Milestone 1 lecture-to-build audit

Owner: Jess Xiong, with Codex. Read 2026-11-01. Scope: the three supplied Week 1–3 PDFs, the complete milestone instructions and the proposed submission. Synced source files were read only. The PDFs contain activity/section pages; their physical page numbers differ from the assignment's slide references. Below, **PDF page** means the one-based page in that exact supplied file. Main-report slide references retain the assignment's numbering.

Sources: `Week01_Agentic_AI_Systems.pdf` (67 pages), `Week02_Reasoning_Planning_Task_Decomposition.pdf` (70 pages), `Week03_Tool_Use_Function_Calling.pdf` (69 pages), in the Agentic AI Engineering project's `sources/` folder. Text was extracted and the important diagram-only pages visually inspected. The assignment defines the required deliverables and grading; the lectures supply the design tests. API documentation establishes provider behavior, and recorded experiments establish project measurements. These are different sources of evidence.

## Lecture rules and concrete application

| Assignment reference | Supplied PDF page and heading | Rule and application | Evidence / practical limit |
|---|---|---|---|
| L1 slides 12,14–15 | W1 pp16,18–19, “Ask who decides”, “Who decides what happens next?”, “Find the diamond” | Label components by who chooses the next step and ends the run. | M1 build table; `service.py`, `router.py`, `workflows.py`; a model extraction call inside a fixed workflow does not make that workflow an agent. |
| L1 slides 19–20,22 | W1 pp23–24,28, workflows, loop and six patterns | Fixed routes belong in code; the model chooses successive actions on a loop. | Routine/empty/status/exception/private-identifier requests are workflows; cancellation and general notices use bounded tool loops; rebooking uses a model plan and checked executor. |
| L1 slides 29–30 | W1 pp35–36, “Three questions, in order”, “Building an agent where a router would do” | Do not retain an agent when a few fixed paths cover the work. | Passes 2–3 moved t02 and the narrow t07 request to fixed workflows, preserving every result. Target costs fell 97.75% and 96.84%; neither result establishes general agent advantage or universal reliability. |
| L1 slides 32–33 | W1 pp41–42, token multiplier and arithmetic | Estimate the additional cost and the fraction routed to an agent; do not transfer the lecture's illustrative multiplier to this project as a measurement. | M1 uses the member's A1 multiplier 6.68 and discloses f=0.10 as a scenario. The assignment explicitly requests estimated domain f and adds the break-even/per-extra-correct-case calculation. |
| L1 slide 34 | W1 p43, “Steps are sequential. Users experience the sum.” | Account for slow turns and show progress when work may exceed about ten seconds. | Per-turn median/slowest measures; progress events; external call/tool/token/time bounds. Wall-clock checks occur between calls, not during a blocked network request. |
| L1 slides 36–38 | W1 pp45–47, four gates and detectability/reversibility grid | All four gates must hold; human review may satisfy catch-in-time. Limited reach addresses damage, not unnecessary autonomy. | No agent send/confirm/charge/cancel tools; pending proposals; action grid and undo paths. Gate 1 remains falsifiable by a complete fixed resolver. |
| L1 slide 39 | W1 p48, “First question?” | Inventory what happens when wrong and how it can be undone. | One action/tool table, including manual actions and reads, in M1 Part 3. A trace proves occurrence, not correctness. |
| L1 slide 49 | W1 p60, lethal trifecta | Untrusted input, private data and a publication path remain a risk together. | The report acknowledges that a human-sent pending reply is still a way out; masking/review are controls, not proof the trifecta disappeared. |
| L2 slide 5 | W2 p8, “Does planning help?” | Planning pays only when something uses the artifact; it adds cost and can faithfully execute a wrong plan. | Validation/checkpoint/diff use the plan. A2's poor planned-task scores remain visible; no claim that planning always helps. |
| L2 slides 11–12 | W2 pp14–16, persisted plan and structured artifact | The application, not model reasoning, stores/checks status; structured steps expose tool, arguments, dependencies and outcomes. | `plan_schema.json`, planner, executor, trace and the per-step inventory. Restart recovery remains M2. |
| L2 slides 14–15 | W2 pp18–19, step size | Either outcome should inform the next action; dropping a step should impair the goal. | Passenger lookup, shared search, per-traveller drafts and batch readback are inventoried from an actual six-step trace. No unnecessary new trips during rebooking. |
| L2 slides 16–18 | W2 pp20–23, roles, checkpoints and pre-execution checks | Separate proposal from execution; permit revision only after a named failed check; validate before acting. | Validator, two revisions, unchanged completed steps, rechecked checkpoints, refused fixed-argument changes. Tests in plan/checkpoint/executor suites. |
| L2 slides 34–35,43 | W2 pp41–43,50, outside feedback, verification and three conditions | A critic needs a checkable error, outside evidence, a bound and a log. | Options use policy/bookings. Thread replies now use incoming sender metadata, two revisions and changed-field logs; a wrong recipient is repaired or held before saving. Arbitrary prose claims are not claimed verified. |
| L2 slide 46 | W2 p54, “Does it know what it already did?” | Diagnose missing status/readback before adding another prompt. | M1 planned and loop inventories name readable status and restart limits; final booking IDs are read back from sandbox records. |
| L2 slides 47–52 | W2 pp55–60, failure taxonomy and ordered questions | Check duplicates, orphan results, skipped steps, then task alignment; distinguish invalid, hallucinated, circular and premature plans. | First-failure tables and plan audits; every historical failure retained. Fail-closed termination is not reported as task success. |
| L2 slide 54 | W2 p62, “Four cases where you should not plan” | No plan for one-step, fully known, more-expensive-than-work, or unused artifacts. | Workflow and notice-investigation no cases; rebooking plans used by validator/coverage checkpoint. If rebooking becomes a fixed transform for every supported request, it should move to a workflow. |
| L3 slides 7–8,10 | W3 pp10–11,15, description interface, four misuse shapes, six rules | Diagnose tool selection/arguments/result/no-call failures, then improve the relevant interface. | M1 failure-shape table and rewrite table; the observed supplier issue was a valid-but-wrong recipient, so sender verification and a fixed narrow reply address it. Strict JSON alone cannot fix semantic identity. |
| L3 slides 11–17 | W3 pp16–22, six rules and response bounds | Consolidate useful work, distinguish names, describe behavior/emptiness, constrain arguments, use semantic IDs and cap outputs. | 19 travel tools, result schemas, capped lists/text and error tests. A single travel registry uses domain-specific names; multiple-server namespacing remains unnecessary in this M1 build. |
| L3 slide 18 | W3 p23, examples | Examples clarify typical and ambiguous use; they are not automatic improvements. | Flight/hotel and thread-only draft examples; plain single-ID tools are the no case. Definition cost is measured, quality is not inferred from token count. |
| L3 slides 20–22 | W3 pp25–27, strict mode, schema budget, content vs structure | Apply constrained generation selectively; closed/required-nullable schemas fit budgets; valid structure does not imply correct values. | Native Gemini ANY is isolated to final draft_booking arguments. Other calls remain ordinary. `strict-schema-final.json`, native verification and `test_remaining_fixes.py`; registry still checks semantic values. |
| L3 slides 23,28 | W3 pp30,35, definition bill and cheapest-first fixes | Definitions cost tokens on every call; keep tools ordered before considering more elaborate loading. | Sorted definitions, actual API token-difference script; no unsupported claim that a larger rewrite is cheaper. The extra strict loop call is metered. |
| L3 slides 33–36 | W3 pp42–45, failure classes and repair facts | Retry temporary failures in bounded code; send repairable meaning errors to the model; don't waste turns on unknown protocol names. | Registry retries, error facts and generic unknown-tool result; bad-argument tests cover every tool. |
| L3 slides 37–39,42–43 | W3 pp46–48,51–52, idempotency, record/hook and readback | Derive keys outside the model; record calls; fail closed; inspect whether the effect happened. | Semantic keys, cancellation event attribution, full traces and write/readback inventory. Corrected reply recipients define the final key, so a repaired reply replay is one effect. |

## Agent-boundary reasoning: what is established

The wrong-thread cancellation example follows the assignment's own wrong-order example: the thread association is evidence to check, not an instruction to cancel that record. The investigation resolves author, intended journey and booking from the results it finds. Mere variation in record IDs or passenger counts would not justify an agent. If those investigations can be fully expressed as a small fixed resolver, the report's stated reversal condition is to use it.

Bulk rebooking is an operator-requested batch, analogous to the assignment's batch-refund planning example. The plan is checked for coverage and readback before/after effects. This supports the usefulness of its plan artifact; it does not independently prove an agent beats a fixed workflow on every batch. The simple t06 case is a narrow regression case. The report retains the reversal condition for a fixed membership/search policy rather than claiming a demonstrated general agent advantage.

The f=0.10 economic input is explicitly an assumption for ambiguous cases, not a finding from A1 (where measured f=0). With c=$0.000317 and m=6.68, the incremental cost is $0.00180056; with a $4.018 wrong-case cost proxy, break-even f is about 0.000448. At f=0.10/0.01/0.001/0.0001, cost per extra correct case is approximately $0.0180/$0.1801/$1.8006/$18.0056. The last case fails Gate 4. Staff may disagree with the domain estimate; the lecture supports the calculation and conditional decision, not the numerical assumption.

## Rubric coverage and source boundaries

| Rubric criterion | Points | Repository evidence | Authority |
|---|---:|---|---|
| Clean checkout | 3 | final free suite, setup/app smoke and structure checks | Assignment; verification record |
| First version / required properties | 4 | sandbox, channel, console and product pages | Assignment; W1 reference architecture |
| Tasks and environment checks | 4 | seven unchanged tasks, planted-effect/false-success tests | Assignment; W2 external goal test |
| Routing, bounds, trace | 5 | service, routes, bounds and never-stopping tests | W1 pp23–24,43,45 |
| Plan implementation | 4 | validator/executor/checkpoint/revision/diff tests | W2 pp15,20–23,55–63 |
| Critique implementation | 4 | outside checks, bounded revisions, held writes | W2 pp41–43,50 |
| Registry | 5 | validation, retries, keys, ordering, fail-closed hook | W3 pp27,35,42–48,51 |
| Tool rewrite/errors live | 4 | definitions, result schemas, per-tool error traces | W3 pp15–23,43–45 |
| Baseline | 3 | preserved results and per-turn measures | Assignment; W1 p43 |
| Improvement pass | 11 | pushed predictions, equal-code arms, ledger/verdict | Assignment; W1 pp35–36 |
| Recomputable analysis | 3 | analysis scripts over committed records | Assignment |
| Real task / realistic checks | 5 | coordinator workflow, named use cases and task effects | Assignment |
| First failures | 6 | each failing run, decisive line, ordered plan diagnosis | W2 pp55–60; W3 p11 |
| Four-gate arguments | 9 | M1 gates, arithmetic, sensitivity and reversal conditions | W1 pp42–47; assignment's domain estimate |
| Component labels | 2 | opening build table | W1 pp16,18–19,28 |
| Action grid / approval / trifecta | 6 | action table, implemented undo paths, honest publication path | W1 pp46,48,60 |
| Plan/critique yes/no and A2 | 6 | decision table, step-size inventory, pinned A2 numbers | W2 pp8,18–21,41–43,50,62; A2 evidence |
| Status inventory | 3 | planned/loop steps, readback and restart limitations | W2 p54; assignment |
| Tool table | 5 | result caps, error classes, callers/scopes | W3 pp22,42; assignment |
| Examples/strict/costs/keys/readback | 5 | per-tool decisions, native strict, cost measurement, key formula | W3 pp23,25–27,30,47–48,52 |
| Ownership | 3 | named sections and ledger entries | Assignment; team must review final work |

The crosswalk establishes which rule supports each design. It is not an instructor's score or a substitute for live reliability evidence. Team approval, repository access, signup, a pushed m1 tag and Canvas submission are external completion requirements.
