"""Where my two switches are read, and the critique attachment for the draft tool.

    plan_enabled("rebook")                       # the router: does this use case plan?
    outcome = draft_with_critique(kind, to_email, body, trip_id, write=..., client=..., trace=...)

`write(kind, to_email, body, trip_id) -> record` is B's `draft_message` tool body, the call that
puts the pending record in the sandbox. It is called at most once. This wrapper is what B's tool
calls instead of calling `write` directly.

`critique.draft_message` is `off` or `external`. When it is `external`, an `options` or
`itinerary` draft goes through the critique loop (agent.critique) before anything is written.
`critique.thread_reply` separately verifies the incoming correspondent for question/reply
drafts attached to a thread. If the draft cannot pass within the round bound, nothing
is written, the run ends with `draft_held_at_bound`, and the caller tells the operator
`outcome.reason`.

`switch` is harness.runtime.switch unless a test gives another.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from agent.critique import HELD_AT_BOUND, critique
from agent.draft_check import KINDS, check_draft, check_thread_reply, make_revise
from harness import runtime

CRITIQUE_SWITCH = "critique.draft_message"


def plan_enabled(use_case: str, switch: Callable = runtime.switch) -> bool:
    """True if `plan.<use_case>` is on. An unknown use case is an error, like any missing switch."""
    return switch(f"plan.{use_case}") == "on"


def critique_enabled(kind: str, switch: Callable = runtime.switch) -> bool:
    return kind in KINDS and switch(CRITIQUE_SWITCH) == "external"


@dataclass(frozen=True)
class DraftOutcome:
    written: bool  # the pending record was written
    record: object  # what `write` returned; None when held
    reason: str  # why it was held, or what was checked; "" when the critique was off
    rounds: int  # critique checks run; 0 when the critique was off or the kind is not covered
    body: str  # the body that was written, or the last one tried


def draft_with_critique(kind: str, to_email: str, body: str, trip_id: str | None, *,
                        write: Callable[[str, str, str, str | None], object], client, trace,
                        switch: Callable = runtime.switch, thread_id=None) -> DraftOutcome:
    """Write a draft through the critique if the switch and the kind call for it, else straight."""
    thread_reply = kind in ("reply", "question") and thread_id and switch("critique.thread_reply") == "external"
    if not thread_reply and not critique_enabled(kind, switch):
        return DraftOutcome(True, write(kind, to_email, body, trip_id), "", 0, body)
    result = critique("draft_message", {"kind": kind, "to_email": to_email, "body": body},
                      {"trip_id": trip_id, "thread_id": thread_id},
                      check_thread_reply if thread_reply else check_draft, make_revise(client, trace), trace)
    if not result.passed:
        trace.end(HELD_AT_BOUND, detail=result.reason[:300])
        return DraftOutcome(False, None, result.reason, result.rounds, result.draft["body"])
    final = result.draft
    return DraftOutcome(True, write(kind, final["to_email"], final["body"], trip_id), result.reason,
                        result.rounds, final["body"])
