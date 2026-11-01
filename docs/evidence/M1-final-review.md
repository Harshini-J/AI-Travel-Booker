# M1 final review — 2026-11-01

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
- Keep f=0.10 and $5/wrong-case as explicit unapproved illustrations. Assignment 1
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
