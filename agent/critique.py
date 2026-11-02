"""The critique interface: check a draft against an outside signal, revise, check again.

    result = critique(action, draft, context, check, revise, trace)

`check(draft, context) -> Verdict` is code that reads the outside signal (the policy,
the booking record). It never reads the test task's check or expected answer.
`revise(draft, reason) -> draft` writes the next draft from the failure reason.
`draft` and `context` are dicts; their shape is the caller's, per action.

The loop runs at most `bound` checks and writes one trace line per round:
    {"type": "critique", "action", "round", "verdict": "pass" | "revise" | "hold", "reason", "change_basis", "changed_fields"}
Changes compare the checked draft to the preceding checked draft; the first is initial.
The caller writes the pending record only if `result.passed`, once. If not, the draft is
held: the caller writes nothing stamped with the run ID, tells the operator `result.reason`,
and ends the run with trace.end(HELD_AT_BOUND).
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Callable

ROUND_BOUND = 3  # checks per draft, so at most two revisions
HELD_AT_BOUND = "draft_held_at_bound"  # end reason when the last round still fails


@dataclass(frozen=True)
class Verdict:
    passed: bool
    reason: str = ""  # why it failed; for a pass, what was checked


@dataclass(frozen=True)
class CritiqueResult:
    passed: bool
    draft: dict  # the last draft: the one that passed, or the one held
    rounds: int  # checks run
    reason: str  # the last verdict's reason


Check = Callable[[dict, dict], Verdict]
Revise = Callable[[dict, str], dict]


def critique(action: str, draft: dict, context: dict, check: Check, revise: Revise, trace,
             bound: int = ROUND_BOUND) -> CritiqueResult:
    """Run the critique loop on one draft for one outgoing action, e.g. "draft_itinerary"."""
    if bound < 1:
        raise ValueError(f"bound must be at least 1, not {bound}")
    previous = None
    for round_ in range(1, bound + 1):
        verdict = check(draft, context)
        last = round_ == bound
        kind = "pass" if verdict.passed else ("hold" if last else "revise")
        # Describe the fields changed since the preceding check without copying
        # potentially sensitive draft values into another diagnostic event.
        changed = [] if previous is None else sorted(
            key for key in previous.keys() | draft.keys()
            if (key in previous) != (key in draft) or previous.get(key) != draft.get(key))
        trace.event("critique", action=action, round=round_, verdict=kind, reason=verdict.reason,
                    change_basis="initial" if previous is None else "previous_round",
                    changed_fields=changed)
        if verdict.passed:
            return CritiqueResult(True, draft, round_, verdict.reason)
        if last:
            return CritiqueResult(False, draft, round_, verdict.reason)
        previous = deepcopy(draft)
        draft = revise(draft, verdict.reason)
    raise AssertionError("unreachable")
