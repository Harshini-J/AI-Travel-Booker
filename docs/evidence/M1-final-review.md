# M1 final review — 2026-11-01

**Current status:** the [lecture-audit completion](#lecture-audit-completion)
below supersedes historical strict-off and pending-measurement notes. All earlier
scores and reviews remain preserved as dated history.

Reviewer: Codex assisting Jess Xiong (Person B). This records code/evidence review,
not human teammate approval. Base: merged GitHub main `807582b` (Harshini Jegannath
merged PR #14). Assignment sources read: group-project-instructions.txt,
milestone-1-instructions-and-rubric.txt and milestone-1-work-split.txt supplied by
Jess. They remain external read-only references, not copied into this repository.

## B fixes and evidence

M1 Part 3 Task 2 requires input validation including case-insensitive enums, plus
result-shape validation. The base registry lacked the latter and rejected uppercase
enums. `agent/result_schemas.py` now declares local contracts for all 19 tools;
`registry.dispatch` checks successful outputs and returns a flagged invalid_result
when malformed. It never blindly retries a write on a bad result. Its error warns
that an effect may exist, and the trace records the key and violated paths/rules.

Enum normalization happens before validation, the hook and semantic key; original
arguments remain in the trace. Tests cover caps and types, nullable lookups,
contract coverage, case-normalized keyed replay, refusal of unknown enum values,
and a real write followed by a malformed response (one effect, no automatic retry).
Provider-facing definitions are unchanged, so the saved definition-cost evidence
is still the historical measurement of the same surface.

`make test`: 362 free tests pass after these runtime changes (43.219 s).
The original merged base passed 355. Test counts are code checks, not model trials.
All four `make check` checks pass after the documentation corrections.
No secrets were read or copied, and no paid calls or experiment sweeps were run.

## Strict mode decision

Configured endpoint: Gemini's OpenAI-compatible chat completions API. Google's
[compatibility documentation](https://ai.google.dev/gemini-api/docs/openai), read
2026-11-01, documents tool use but does not state enforcement of the tool-level
strict flag. Native API validation features are not proof of this endpoint's
behavior. Assignment 3's five-tool acceptance check is not an enforcement test.
Keep strict.draft_booking off. M1 Part 3 records both cases and the candidate's
schema counts against Assignment 3's accepted request. No provider maximum or
strict enforcement guarantee is claimed.

## B review of C's schema against the registry

- `planned.py` uses the current tool list, validates literal arguments and routes
  execution through the registry. Filled arguments are gated by the executor and
  then validated by the registry. Unknown tools and bad arguments cannot bypass it.
- Bare `$fill` placeholders remain deferred; original calls are logged once by
  the registry through ExecutorTrace. Rebooking passenger records include trip_id.
- Outcome fields are distinct from outcome kinds. The existing validator rejects
  status_equals used as a field, but does not comprehensively validate every field
  against each tool's result schema. A valid shape is not semantic task success.
- **C/B requirement implemented in a separate follow-up:** the reviewed base had
  checkpoints=False for exception planning. It now requires booking_options after
  each search, before writes, and rechecks completed search checkpoints after
  revision. Tests cover success, repair, invalid revisions, bypass attempts and
  empty results. Mulhim's review remains pending; saved experiments predate this
  code and are not rewritten. See tests/test_exception_checkpoint.py.
- Original/rerun failures are now reported separately; later workflow_complete
  follow-ups do not erase fill_failed or step_outcome_failed.

This review is available for the team's PR discussion. It is not a claim that Jess,
Harshini or Mulhim personally reviewed/approved code through this document.

## Shared final decisions

- Preserve plan.exception=on as requested by Jess after this review; document its
  observed resource saving and lower t02 success counts in both comparisons. This
  is not a new measured verdict or unanimous team approval.
- Updated final report: keep f=0.10 as an explicit scenario; replace the hypothetical $5 with $4.018 (ten assumed minutes at BLS $24.11/hour). Assignment 1
  measured f=0; Travel Booker has not measured an agent/workflow cancellation
  comparison. The team must own its economic argument before submission.
- Historical predictions, results, scoring and model settings are preserved.
  Ordinary compliance fixes do not retroactively improve recorded scores.
- Final human review, teammates' review comments, merge choice, collaborator/Canvas
  requirements and pushing the m1 submission tag remain human/team actions. No
  submission tag is created by this review.

## Exception checkpoint follow-up verification

On 2026-11-01, the follow-up passed 370 free tests (44.081 s) and all four
project structure checks. Eight new tests in test_exception_checkpoint.py cover
the exception path through the real service/registry/sandbox, including a passing
t02 environment check, revision, refusal and stop behavior. This is implementation
evidence only; no live-model experiment was run and prior measurements are intact.


## Rubric completion update — 2026-11-01

Jess authorized final cross-section fixes on behalf of the offline team. The final
report now has per-step trace-linked inventories, the merged action/tool table,
explicit four-gate workings, all14 failing runs of the seven reported arms and
ordered plan-failure diagnostics. Approximate prose length is about1,600 words
for Parts1–3 and team, excluding tables. No teammate review is invented.

Analysis retains literal final-run false finishes and adds original-task counts;
non-null plan audits now survive follow-ups. Revisions at their bound are counted.
Critique logs show which fields changed. The operator can close empty trips without
deleting history or exposing a new agent tool; trips with child records are refused.
Four synthetic strict-mode calls returned valid arguments under both flags, using
376 input/72 output tokens ($0.0002928). This neither proves enforcement nor warrants
a claim that the vendor has no native strict facility. The compatibility strict-mode
requirement remains a clearly disclosed limitation; existing switch stays off.

Validation: 375 free tests and all four structure checks passed during completion.
Saved experiments and predictions are unchanged. These tests do not establish new
Gemini reliability. The new PR is the concrete handoff for a final independent review;
merging, tagging m1 and external submission must still target the reviewed commit.

## Independent audit correction — 2026-11-01

The earlier notes above describe earlier commits. The subsequent independent audit
reproduced false passes in t07 and policy critique, revision/checkpoint bypasses,
the write-step orphan exemption, missing cancellation attribution, an incompatible
analysis f-string and unsupported report claims. These now have fixes and focused
regressions (`tests/test_audit_regressions.py` plus plan/critique tests).

Current validation: 394 free tests pass in 48.601s; all four structure checks pass;
99 Python files parse with Python 3.10 grammar. Main report prose is approximately
1,970 words for Parts 1–3 and team, excluding tables. Historical ledger text, results,
task files, model and price settings remain intact. The strengthened checks apply
to future runs, without rewriting historical scores.

The exception workflow passes free tests and is available for Pass 2. Its pending
prediction requires a clean pushed commit before both 21-run arms. The default
route stays agent pending measurement. No paid runs were authorized by this fix.
The changed tool surface also needs a new three-call definition-cost measurement.

The strict candidate now passes the course's numeric fallback limits in
`strict-schema-audit.json`; the registry retains validation keywords removed from
the provider schema. No official compatibility-endpoint enforcement guarantee was
established, so strict stays off. Full compliance on that point requires a supported
enforcement integration and verification, or explicit instructor acceptance of the
documented limitation. Valid arguments in a small probe do not settle it.

The gate arguments for ambiguous cancellation/rebooking remain domain judgments;
the economic f=0.10 remains an estimate, not a measured travel benefit. Final team
review, merges, m1 tagging, collaborator access, signup and Canvas remain external
steps. This document does not assert their completion.

### Fresh-checkout verification of the audit fixes

Code/prediction commit: `6d8237c37aa161ec6f3cd7a74e297f029b9e4804`.
GitHub PR #17's head was verified at that commit before 2026-11-01 23:35:41 UTC;
the new prediction is pushed and no Pass 2 measured runs exist.

A fresh local clone completed `make setup` on Python 3.14, passed all 394 free
tests (51.010s) and all four structure checks. `make app` with the free scripted
backend served `/`, `/trips/SYN-TRIP-0006`, `/pending`, `/travellers`, `/book`,
`/threads` and `/console` with HTTP 200; a console turn and history also worked.
The verification server was stopped afterward.

The seven task scenarios passed with their supported free models: TravelModel
for t01/t03–t07, ExceptionModel for planned t02. An initial attempt to use
TravelModel for planned t02 failed because that fixture does not implement exception
plans; its existing integration test explicitly disables plan.exception. The dedicated
ExceptionModel then passed through the current default planned path. ExtractionOnly
separately passed t02 with control.exception=workflow. Every saved smoke record is
free=true, dirty=false and names the code commit above. None is paid reliability
evidence. Python 3.10 was syntax-checked, not installed/runtime-tested here.

## Completed authorized measurements — 2026-11-01

This update supersedes the pending-run notes above. Jess authorized all 42 travel
runs, three definition calls and private credential loading. The credential was
not displayed, logged or copied into the repository. Both arms ran clean commit
6759093 after the prediction was on GitHub. Model/settings/prices/tasks/checks
match; only control.exception differs. See pass2-validation.json and the saved
42 records/traces. No extra runs were made to replace failures.

Agent/workflow: t02 passes 1/3 versus 3/3; mean cost $0.02021367 versus $0.00045433;
m=44.49, f=0; two versus one tool sequences. The workflow's mean cost is 97.75%
lower, with one extraction call/run. The selected default is now workflow, and
the 394 free tests pass after that change (50.724s). Alternative planned-agent
checkpoint tests remain explicit and passing.

Overall 17/21 versus 18/21 is a small difference within sweep variability. T07
still passes only 1/3 in each arm; the workflow arm's unchanged t06 route passes
2/3. M1 includes all seven failures and separates follow-up success from failed
original tasks. The new three-call tool-surface record reports 2,229 versus 3,532
definition tokens. Total approved measurement cost is $0.2250911 at saved rates.

Strict enforcement remains unresolved. These measurements do not imply teammate
approval, a merge, a submission tag, staff access, signup or Canvas completion.

## Lecture-audit completion

Jess authorized the remaining fixes, live checks and private credential loading.
The three supplied lecture PDFs were cross-checked against the assignment and
implementation, including diagram-only pages. `M1-lecture-audit.md` maps all 21
rubric criteria and gives exact PDF pages; economic f and wrong-case cost are
explicit assumptions, not invented measurements or lecture facts.

The supplier reply check verifies sender metadata, repairs recipient/body at most
twice and keys the corrected effect. Wrong-city hotel drafts are rejected. Rebooking
uses existing trip IDs/date and excludes new trip creation. Final booking arguments
now use documented native Gemini ANY on the selected tool alone, with closed schemas,
fixed plan values, usage metering and semantic identity checks. Two live probes
returned valid shapes, without executing tools; official API semantics plus the
request wiring support enforcement, rather than the old compatibility-flag probe.
The course's fallback schema limits pass. Ordinary requests keep the compatibility API.

First final verification at clean 4f591b5 passed 17/21, costing $0.078332. Three
fixed-note disagreements and one token-bound supplier stop remain in the report.
A development rebook check then passed ($0.006165); it is explicitly a dirty
development run. Neither result is erased or pooled into a controlled comparison.

Pass 3's prediction was pushed and remotely verified before both arms on clean
b184b67. Each arm passed 21/21 environment checks; target t07 was 3/3 in both.
The workflow's mean cost was 96.84% lower ($0.000380 versus $0.01202633), using
one extraction call. The selected default is now the narrow fixed supplier reply;
general notices retain the agent. Full comparison cost $0.145227. The two
agent-arm t06 readback stops are disclosed even though required pending effects
passed their checks. After the comparison, optional nullable null additions are
normalized; non-null changes still fail the gate. Tests reproduce both cases.

Validation after these corrections: 408 free tests pass (50.387s), all four
structure checks pass (288 paid run records, 17 switches), and whitespace checks
pass. The sensitive-notice switch's introduction date uses UTC to match the run
records; no old run settings were rewritten. The separately measured final tool
surface is 2,229 versus 3,522 definition tokens ($0.0017556); native verification
cost $0.000647. No token-count reduction is presented as a quality improvement.

Focused live readback validation and fresh-checkout app verification are recorded
in the following completion record. Remaining team actions are human review,
review/merge of the stacked PRs, m1 tag, course-staff access, signup and Canvas
submission. No instructor grade, teammate approval or external submission is claimed.

### Final verification record

Runtime commit `a725967402b7c222775b2931f60c088833af908d` passed a separate three-sweep
live t06 verification: 3/3 checks, 18/18 plan steps executed, zero refused calls,
zero skipped steps, zero rejected plans and zero halted turns. Every first turn
ends `plan_complete`; later status turns end `workflow_complete`. The three repeats
in the whole-run audit are preparation/status reads, not repeated plan effects.
All records are clean and priced; 36,157 tokens cost $0.017698. No replacements
were run. These are focused validation runs, not a new causal pass.

The isolated fresh checkout at that commit completed `make setup`, 408 tests
(53.994s), all four structure checks, seven HTTP-200 page checks and a successful
free scripted console turn/history. The server was stopped. All 102 tracked Python
files parse with Python 3.10 grammar; actual runtime verification used Python 3.14.
See `lecture-final-validation.json` for exact results and cost accounting. Final
evidence/documentation commits do not change this tested runtime. The final
structure check includes the three new records (291 total, 17 switches).

This round's complete additional measured work cost $0.2498246 at saved rates,
including the failed first verification, development run, Pass 3 pair, focused
readback validation, native probes and tool-definition measurement. The earlier
Pass 2 cost remains separately recorded. Credentials were loaded privately and
not displayed, logged or copied into the repository.
