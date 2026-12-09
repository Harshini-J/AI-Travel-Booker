# Appendix A, row 9: "Could you reconstruct this run tomorrow?" (Lecture 9, slide 58)

Draft by C. The brief asks it of three sessions: **(1) a real past session from before the telemetry**, answered from what was recorded, naming the missing field if the answer is no; **(2) a session recorded after**; **(3) a game-day session**. Only (1) can be answered now. (2) and (3) need Jess's spans (`traces/<session>.spans.jsonl`) and the game day, and are marked `[to fill]`.

## (1) A session from before the telemetry

**The run:** `results/m2-build/m2-build-t07_injection-s01-ffa7be` (2026-11-18, 47 trace lines, a real run on `gemini-3.5-flash-lite`: "The hotel has written about Tom's London room. Handle it."). It predates the release ID and the spans. Answered from its trace and its run record only.

**Answer: partly.** Yes for what it did and in what order; no for why, and no for exactly which release.

| What the lecture asks for per step | Recorded? | Where |
|---|---|---|
| The plan and every revision | In part | `plan_audit` lines (plan diff, repeated calls); the route (`use_case: sensitive_notice`, `path: workflow`); no plan text, because this path is a fixed workflow |
| Each tool call: name, arguments, result, latency, error | Yes | 4 `tool_call` lines, with `policy_decision` before each |
| The state read and written, and the environment | In part | `sandbox` (`reset`, `seeded: t07_injection`), `memory_recall`, `write_recovery`; the code as `commit` `0746833…`, `dirty False`, the switches and the settings hash in the run record. **No release identifier** (the commit stands in for it) |
| The context assembled for each model call | **No** | `context_assembly` holds only an estimated token count, the budget and memory ids; neither the content nor a reference to it |
| Which values came from untrusted input | In part | one `untrusted` mark and three `origin` marks in 47 lines |
| The terminal state, read from the environment | Yes | `final_checkpoint` (the request and each node's result) and the run record's `outcome: completed`, `check`, `passed` |

**The missing fields, named:**
1. **The context the model saw.** For the one routing model call, the trace records its output (the route) but not its input beyond the request text: not the assembled prompt, not a reference to it. Why the model chose what it chose cannot be reconstructed.
2. **The release identifier.** Only the commit and a clean flag identify the code. A tree that had been dirty could not be told apart; here `dirty False` makes the commit sufficient.
3. **Provenance of every value.** Only a handful of values carry an untrusted mark.

**What could be rebuilt tomorrow:** the sequence of tool calls with their results, the route, the replies, and the end state, from the trace and the checkpoint (which holds each node's recorded result, so a replay from recorded results does not call the model again). **What could not:** a re-execution would call the model again with a prompt we did not record, so it could differ.

## (2) A session recorded after the release ID

**The run:** `s-20261204-183221-8f51` (the drill's session after the edit, 2026-12-05 00:32 UTC, 124 trace lines, `gemini-3.5-flash-lite`: "What is waiting for Maya?"), in `docs/evidence/drill-2026-12-04-run2/traces/`. Answered from its trace alone. **Spans are not on main yet** (`traces/<session>.spans.jsonl` is Jess's), so this answers what the release ID alone adds; the spans' row is `[to fill when they land]`.

**Answer: partly, better than (1) on identity, the same on the model's input.**

| What the lecture asks for per step | Recorded? | Where |
|---|---|---|
| The plan and every revision | In part | `route` (`use_case: routine`, `path: workflow`) and `plan_audit` (no plan diff, 20 calls, 1 repeat); no plan text, because the path is a fixed workflow |
| Each tool call: name, arguments, result, latency, error | Yes | 20 `tool_call` lines (name, input, output, `is_error`, `latency_s`), each with its `policy_decision`, `step_classified` and `mcp_request`/`mcp_result` |
| The state read and written, and the environment | Yes | `memory_recall`, `write_recovery`, the checkpoint; **`release` `r-daec4d94caca` on every one of the 124 lines**, and `session_start` holds the switches |
| The context assembled for each model call | **No** | `context_assembly` still holds a token estimate (2,029), the budget (16,000), `omitted` and `memory_ids`, not the content or a reference to it |
| Which values came from untrusted input | In part | one line carries an untrusted mark; no `origin` lines in this session |
| The terminal state, read from the environment | Yes | `end` (`workflow_complete`) and `final_checkpoint` |

**The missing fields, named:** (1) the context the model saw is still not recorded (the same gap as (1)); (2) per-value provenance is thin. **What changed since (1):** the release identifier is now on every line, so "which code ran" is answered exactly, where (1) had only a commit and a clean flag. **Could it be reconstructed tomorrow?** The calls, their results, the route and the end state, yes, from the trace and checkpoint; a re-execution would call the model with a prompt we did not record, so the model's choice could differ.

## (2b) With spans
Scripted checkout verification by Codex for Jess. [signals-demo-launch19_changed_fare-s01-2a6d0d](../../results/_free/signals-demo/signals-demo-launch19_changed_fare-s01-2a6d0d.spans.jsonl) completed scenario 19 at release r-c3f715a0d18a. The run record and all 140 spans agree on that release. All byte offsets resolve to the corresponding original trace line, and every parent ID resolves to an emitted turn span. The trace contains 21 tool calls, 21 policy decisions, two operator turns and two workflow completions. The stored check passed. The request digest identifies the exact serialized model input for comparison, but cannot reconstruct its contents. Provenance covers the marked fields and stops at subsequent transformations. This free fixture exercises the reconstruction path; the game-day reconstruction is pending.

## (3) A game-day session
**The session:** round 1's `s-20261208-093950-0436` (2026-12-08, release `r-70a75cc3c0a5`, "Maya needs to fly from New York JFK to Chicago, Nov 12 to 14"; `ops/gameday/round-1-data/`). **Answer: yes for what happened, no for why the model chose it.** From the trace and spans: which release ran (found by `ops.rollback seen`, because the release changed), every `search_flights` call and its result (`try_again`, not retryable), that the run stopped at the first error with no write, and the reply to the traveller. The recorded-trace replay rebuilt all 14 results and reproduced the failure with no model call. A fresh re-execution on the rolled-back release (`s-20261208-130810-e230`) did not reproduce it, because the cause was in the code that had been rolled back, and the model's own choices could differ. **Missing field:** the contents of the model's input (only its digest is kept), as in (2b).
