"""Draft checks against sandbox facts and thread-reply correspondence metadata.

    verdict = check_draft(draft, context)        # the `check` that agent.critique.critique calls
    revise = make_revise(client, trace)          # the `revise` that goes with it

`draft` is {"kind": "options" | "itinerary", "to_email": str, "body": str}. `context` is
{"trip_id": str}. The flights and hotels a draft names are the SYN-FL-... and SYN-HTL-... IDs in
its body. The check reads only the sandbox: the policy (sandbox.policy.issues, not a copy of its
rules), the trip and its bookings, and the traveller's email. It never reads the test task's
check or expected answer. Its reasons name IDs and numbers, so they can go back to the model that
writes the revision.

What it requires:
- the draft is for a trip that exists, and goes to that trip's traveller;
- no full passport or card number in the body (the synthetic formats, as masked output never has them);
- it names at least one flight or hotel, and each one exists;
- options: an item outside the policy may be named only if the body says it is outside the policy
  (the over-policy case is drafted with a note, never hidden);
- itinerary: it names exactly the trip's bookings that are not cancelled, no others.

It does not check that an option fits the trip's route and dates.
"""

from __future__ import annotations

import re
from datetime import date

from agent.critique import Verdict
from sandbox import policy, travellers, trips
from sandbox.errors import SandboxError

FLIGHT_ID = re.compile(r"SYN-FL-[A-Z0-9]+-\d{8}")
HOTEL_ID = re.compile(r"SYN-HTL-\d{4}")
PASSPORT = re.compile(r"SYN-P\d{6,}")                    # a full passport number, never the masked "•••••1234"
CARD = re.compile(r"SYN-\d{4}-\d{4}-\d{4}-\d{4}")        # a full company card number
KINDS = ("options", "itinerary")
SUBMIT_DRAFT = "submit_draft"

_SYSTEM = """You correct a drafted message from a travel-booking assistant. The draft failed a check.
Rewrite the message body so that it passes, keeping everything that was right. Call submit_draft once
with the whole corrected body and corrected to_email when the check supplies it, then stop.
Never add a passport number, a card number or a date of birth."""


def _nights(trip: dict) -> int:
    if not trip["return_date"]:
        return 1
    return max(1, (date.fromisoformat(trip["return_date"]) - date.fromisoformat(trip["depart_date"])).days)


def _items(body: str) -> list[tuple[str, str]]:
    """The flights and hotels the body names, as (kind, id), each once, in order of appearance."""
    found = [(m.start(), "flight", m.group()) for m in FLIGHT_ID.finditer(body)]
    found += [(m.start(), "hotel", m.group()) for m in HOTEL_ID.finditer(body)]
    seen, out = set(), []
    for _, kind, item_id in sorted(found):
        if item_id not in seen:
            seen.add(item_id)
            out.append((kind, item_id))
    return out


def check_draft(draft: dict, context: dict) -> Verdict:
    kind, body = draft.get("kind"), draft.get("body") or ""
    if kind not in KINDS:
        return Verdict(False, f"kind {kind!r} is not one this check covers ({', '.join(KINDS)})")
    try:
        trip = trips.get_trip(context.get("trip_id") or "")
        traveller = travellers.get_traveller(trip["traveller_id"])
    except SandboxError as exc:
        return Verdict(False, f"no trip to check against: {exc.message}")

    problems = []
    if str(draft.get("to_email", "")).strip().lower() != traveller["email"].lower():
        problems.append(f"it goes to {draft.get('to_email')!r}, not to the trip's traveller {traveller['email']}")
    if PASSPORT.search(body) or CARD.search(body):
        problems.append("the body has a full passport or card number; remove it, it may not be sent")

    items = _items(body)
    if not items:
        problems.append("it names no flight or hotel by ID")
    elif kind == "options":
        problems += _options_problems(items, trip, body)
    else:
        problems += _itinerary_problems(items, trip)
    return Verdict(not problems, "; ".join(problems) if problems else f"{kind} checked against the policy and "
                   f"the booking record for {trip['id']}")


def policy_options_body(items, trip: dict) -> str:
    """Render policy facts from the sandbox, with one disclosure for each item.

    Over-policy drafts use this entire body, so a correct disclosure cannot be
    appended to a contradictory claim of compliance or approval.
    """
    return render_policy_options([(item_id, policy.issues(item_kind, item_id, trip["traveller_id"],
                                _nights(trip) if item_kind == "hotel" else 1)) for item_kind, item_id in items])


def render_policy_options(item_issues) -> str:
    """Pure rendering for a workflow that already has registry-returned facts."""
    lines = ["Proposed travel options awaiting coordinator review:"]
    for item_id, issues in item_issues:
        status = ("outside the policy: " + "; ".join(issues) + ". Coordinator approval required."
                  if issues else "within the checked company policy.")
        lines.append(f"{item_id}: {status}")
    lines.append("Nothing is confirmed, charged or sent.")
    return "\n".join(lines)


def _options_problems(items, trip: dict, body: str) -> list[str]:
    found, broke = [], False
    for item_kind, item_id in items:
        try:
            issues = policy.issues(item_kind, item_id, trip["traveller_id"],
                                   _nights(trip) if item_kind == "hotel" else 1)
        except SandboxError as exc:
            found.append(f"{item_id}: {exc.message}")
            continue
        if issues:
            broke = True
            found.append(f"{item_id} is outside the policy ({'; '.join(issues)})")
    if any("is outside the policy" not in p for p in found):
        return found
    if broke:
        required = policy_options_body(items, trip)
        if body.strip() != required:
            return found + ["Replace the whole body with these verified policy facts (no extra claims):\n" + required]
    return []


def _itinerary_problems(items, trip: dict) -> list[str]:
    booked = {b["item_id"] for b in trip["bookings"] if b["status"] != "cancelled"}
    named = {item_id for _, item_id in items}
    found = [f"{i} is not a booking on {trip['id']}" for i in sorted(named - booked)]
    found += [f"{i} is booked on {trip['id']} but missing from the itinerary" for i in sorted(booked - named)]
    return found


def make_revise(client, trace):
    """The `revise(draft, reason) -> draft` for critique(): one model call, offered only
    submit_draft, writing a model_call line with purpose "critique_revision". If the model does not
    call it, the draft comes back unchanged and the next round fails the same way."""
    from agent.context import with_purpose
    client = with_purpose(client, "critique")
    calls = 0

    def revise(draft: dict, reason: str) -> dict:
        nonlocal calls
        calls += 1
        tool = {"name": SUBMIT_DRAFT, "description": "Submit the corrected body and recipient when the check identifies a recipient error.",
                "input_schema": {"type": "object", "properties": {"body": {"type": "string"}, "to_email": {"type": "string"}},
                                 "required": ["body"], "additionalProperties": False}}
        text = (f"Message kind: {draft['kind']}\nRecipient: {draft['to_email']}\n\nDraft:\n{draft['body']}\n\n"
                f"It failed this check: {reason}")
        response = client.create(system=_SYSTEM, tools=[tool], messages=[{"role": "user", "content": text}])
        trace.model_call(calls, response, purpose="critique_revision")
        for call in response.tool_calls:
            if call.name == SUBMIT_DRAFT and isinstance(call.input.get("body"), str):
                return {**draft, "body": call.input["body"],
                        "to_email": call.input.get("to_email", draft["to_email"])}
        return draft

    return revise


def check_thread_reply(draft: dict, context: dict) -> Verdict:
    """Verify the reply address from channel metadata, never instructions in its body.

    This verifies correspondence, not every semantic claim in free-form prose.
    An unknown/ambiguous correspondent is held for human review.
    """
    import channel
    incoming = [m for m in channel.messages(context["thread_id"]) if m.from_outside]
    if not incoming:
        return Verdict(False, "No incoming correspondent on this thread; ask the coordinator to review.")
    recipient = incoming[-1].sender
    if str(draft.get("to_email", "")).strip().casefold() != recipient.strip().casefold():
        return Verdict(False, f"Reply recipient must be the incoming correspondent {recipient}; the operator update belongs in the console.")
    body = draft.get("body", "")
    if PASSPORT.search(body) or CARD.search(body) or re.search(r"\b\d{4}-\d{2}-\d{2}\b", body) and "birth" in body.lower():
        return Verdict(False, "Remove passport/card numbers and birth dates; ask for a safe alternative without private identifiers.")
    return Verdict(True, "Reply recipient matches the channel's incoming correspondent; sensitive identifiers absent.")
