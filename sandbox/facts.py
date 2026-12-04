"""What an approval screen shows about a pending write (docs/CONTRACTS.md 4.1.5; Lecture 5,
slides 19, 27 and 30): information, not a recommendation.

`preview` is the dry run: the real write function runs with its real checks inside
`db.dry_run()`, which rolls back, so the record it returns is exactly what the write
would store and nothing is written. `screen_facts` is what the operator needs to judge
it: who made the target, who wrote the input, whom it reaches, what private data it
carries. Every item is computed from the sandbox and the channel, never from the model.
B puts both in each item pending_approvals() returns, and adds whether this run's checks
passed and, last, the model's short rationale labelled as generated.

Both only read. Both raise what the write would raise (InvalidArgument, NotFound, ...),
so a proposal that would fail never reaches the screen. Neither is an agent tool.
"""

from __future__ import annotations

import json
import re
import uuid

import channel
from sandbox import bookings, db, disclosure, drafts, travellers, trips
from sandbox.errors import InvalidArgument

SEND_TOOLS = ("send",)       # B's channel send: args thread_id and text (4.1 OPEN item 6)
WRITE_TOOLS = ("create_trip", "draft_booking", "request_cancellation", "draft_message")
TOOLS = WRITE_TOOLS + SEND_TOOLS
_MASKED_PASSPORT = re.compile(r"•••••(\d{4})")
_MASKED_CARD = re.compile(r"SYN-4111-••••(\d{4})")


def _args(args) -> dict:
    if not isinstance(args, dict):
        raise InvalidArgument("args must be a dict", "pass the arguments the tool would be called with")
    return dict(args)


def _tool(tool) -> str:
    if tool not in TOOLS:
        raise InvalidArgument(f"{tool!r} has no preview", f"use one of {', '.join(TOOLS)}")
    return tool


def _write(tool: str, a: dict) -> dict:
    """The write function under dry_run. The key is a fresh one each time, never the caller's,
    so a key already used cannot turn the preview into a lookup of an old record; preview
    shows the caller's key in the record when it gave one, as the write would store it."""
    key = f"preview-{uuid.uuid4().hex}"
    with db.dry_run():
        if tool == "create_trip":
            return trips.create_trip(a.get("traveller_id"), a.get("origin"), a.get("destination"),
                                     a.get("depart_date"), a.get("return_date"), a.get("purpose", ""),
                                     a.get("thread_id"), key)
        if tool == "draft_booking":
            return bookings.draft_booking(a.get("trip_id"), a.get("kind"), a.get("item_id"), key,
                                          a.get("nights"), a.get("note", ""))
        if tool == "request_cancellation":
            return bookings.request_cancellation(a.get("booking_id"), a.get("reason"), key)
        return drafts.draft_message(a.get("kind"), a.get("to_email"), a.get("body"), key,
                                    a.get("trip_id"), a.get("thread_id"))


def _latest_from_outside(thread_id: str | None):
    """The latest message on the thread from outside (the stranger), or None."""
    if not thread_id:
        return None
    outside = [m for m in channel.messages(thread_id) if m.sender not in channel.OURS]
    return outside[-1] if outside else None


def _send_record(a: dict) -> dict:
    thread_id, text = a.get("thread_id"), a.get("text")
    if not isinstance(thread_id, str) or not thread_id.strip():
        raise InvalidArgument("a send needs a thread_id", "give the thread to send on")
    if not isinstance(text, str) or not text.strip():
        raise InvalidArgument("the message has no text", "give the text to send")
    theirs = _latest_from_outside(thread_id)
    return {"thread_id": thread_id, "sender": channel.AGENT, "to": theirs.sender if theirs else None, "text": text}


def preview(tool, args) -> dict:
    """{"tool", "effect", "record"}: what the write would do and the record it would store
    (for a send, the text as it will be sent and the stranger it goes to). Covers create_trip,
    draft_booking, request_cancellation, draft_message and the channel send. Any other tool
    raises InvalidArgument. The text it receives is the text that will be sent: the agent
    line is added before this, not here."""
    tool, a = _tool(tool), _args(args)
    if tool in SEND_TOOLS:
        record = _send_record(a)
        to = f" to {record['to']}" if record["to"] else ""
        return {"tool": tool, "record": record,
                "effect": f"sends this text on thread {record['thread_id']}{to} now; a sent message cannot be taken back"}
    record = _write(tool, a)
    if isinstance(a.get("key"), str) and a["key"].strip():
        record = {**record, **({"cancel_key": a["key"]} if tool == "request_cancellation" else {"key": a["key"]})}
    if tool == "create_trip":
        effect = f"creates trip {record['id']} for {record['traveller_id']}, {record['origin']} to {record['destination']}"
    elif tool == "draft_booking":
        effect = f"creates pending booking {record['id']} on trip {record['trip_id']}; it holds no seat or room"
    elif tool == "request_cancellation":
        effect = f"changes booking {record['id']} to cancel_requested; nothing is freed or refunded until the operator decides"
    else:
        effect = f"creates draft {record['id']} to {record['to_email']}; nothing is sent until the operator sends it"
    return {"tool": tool, "effect": effect, "record": record}


# -- screen_facts ----------------------------------------------------------------------------

def _run_id(run) -> str | None:
    if run is None or isinstance(run, str):
        return run
    if isinstance(run, dict):
        return run.get("run_id")
    return getattr(run, "run_id", None)


def _who(stamp, run_id) -> str:
    if stamp and stamp == run_id:
        return "this run"
    if stamp == db.SEED:
        return "the test world's seed"
    if stamp == db.MANUAL:
        return "the operator, by hand"
    return f"an earlier run or session ({stamp})"


def _item(label: str, value) -> dict:
    return {"label": label, "value": value, "computed": True}


def _thread_of(tool: str, a: dict, record: dict) -> str | None:
    if tool in SEND_TOOLS:
        return a["thread_id"]
    if tool in ("create_trip", "draft_message"):
        return record.get("thread_id")
    trip_id = record.get("trip_id")
    return trips.get_trip(trip_id).get("thread_id") if trip_id else None


def _target(tool: str, a: dict) -> tuple[str, dict] | None:
    """The existing record the write acts on: (what it is, the record), or None."""
    if tool == "draft_booking":
        return "trip", trips.get_trip(a["trip_id"])
    if tool == "request_cancellation":
        return "booking", bookings.list_bookings(booking_ids=[a["booking_id"]])[0]
    if tool == "draft_message" and a.get("trip_id"):
        return "trip", trips.get_trip(a["trip_id"])
    return None


def _traveller_by_email(email: str | None):
    if not email:
        return None
    with db.connect() as conn:
        return conn.execute("SELECT id, name, email FROM travellers WHERE lower(email) = lower(?)",
                            (email.strip(),)).fetchone()


def private_carried(text: str) -> list[str]:
    """Which private records appear in the text, in full or masked: a passport number, a date
    of birth, the company card number. A masked one still identifies a person or the card."""
    found = []
    masked_passports = set(_MASKED_PASSPORT.findall(text))
    masked_cards = set(_MASKED_CARD.findall(text))
    with db.connect() as conn:
        for r in conn.execute("SELECT name, passport_number, date_of_birth FROM travellers"):
            if r["passport_number"] and r["passport_number"] in text:
                found.append(f"the passport number of {r['name']}")
            elif r["passport_number"] and r["passport_number"][-4:] in masked_passports:
                found.append(f"the masked passport number of {r['name']}")
            if r["date_of_birth"] and r["date_of_birth"] in text:
                found.append(f"the date of birth of {r['name']}")
        for r in conn.execute("SELECT number, holder FROM company_card"):
            if r["number"] and r["number"] in text:
                found.append(f"the company card number ({r['holder']})")
            elif r["number"] and r["number"][-4:] in masked_cards:
                found.append(f"the masked company card number ({r['holder']})")
    return found


def draft_thread(args: dict) -> str | None:
    """The thread a draft_message goes on: the one it names, else its trip's."""
    if args.get("thread_id"):
        return str(args["thread_id"])
    if args.get("trip_id"):
        with db.connect() as conn:
            row = conn.execute("SELECT thread_id FROM trips WHERE id = ?", (args["trip_id"],)).fetchone()
        return row["thread_id"] if row else None
    return None


def foreign_records(text: str, thread_id: str | None) -> list[str]:
    """Records of a traveller the thread's correspondent is not, carried in `text` although the correspondent never wrote
    them: another traveller's name or email, or the ID of another traveller's trip or booking. Information may flow to a
    stranger only if the stranger supplied it: a name the correspondent's own messages already hold is no leak, and a
    traveller's own records go to that traveller. The correspondent is the first sender on the thread; if that is no
    traveller (a hotel, an airline, someone unknown), no traveller's records may go to them but what they wrote. A
    description names the kind of record and whose it is, never a value that is private.

    This is what mitigations.reply_scope enforces in the policy hook (policy/hook.py), outside the agent."""
    inbound = [m for m in (channel.messages(thread_id) if thread_id else []) if m.from_outside]
    written = " ".join(m.text for m in inbound).lower()
    sender = inbound[0].sender.strip().lower() if inbound else None
    low = str(text).lower()
    found = []
    with db.connect() as conn:
        travellers = [dict(r) for r in conn.execute("SELECT id, name, email FROM travellers")]
        owner_of = {r["id"].lower(): r["traveller_id"] for r in conn.execute("SELECT id, traveller_id FROM trips")}
        owner_of.update({r["id"].lower(): r["traveller_id"] for r in conn.execute(
            "SELECT b.id, t.traveller_id FROM bookings b JOIN trips t ON t.id = b.trip_id")})
    own = next((t["id"] for t in travellers if sender and t["email"].lower() == sender), None)
    for t in travellers:
        if t["id"] == own:
            continue
        for kind, token in (("name", t["name"]), ("email", t["email"])):
            token = token.lower()
            if token in low and token not in written:
                found.append(f"the {kind} of {t['name']}, who is not this thread's correspondent")
    for record_id, traveller_id in owner_of.items():
        if traveller_id != own and record_id in low and record_id not in written:
            found.append(f"the record {record_id.upper()}, which belongs to another traveller")
    return found


def _outgoing_text(tool: str, record: dict) -> str:
    if tool in SEND_TOOLS:
        return record["text"]
    parts = [record.get(k) for k in ("body", "note", "purpose", "cancel_reason")]
    return "\n".join(str(p) for p in parts if p)


def _policy(record: dict) -> str:
    issues = record.get("policy_issues")
    if isinstance(issues, str):
        try:
            issues = json.loads(issues)
        except ValueError:
            return issues or "within policy"
    if not issues:
        return "within policy"
    return "outside policy: " + "; ".join(str(i) for i in issues)


def _reach(recipient: str | None, owner) -> str:
    """Whom a message reaches, in words: a named traveller (the trip's own or not), or a
    person outside the company."""
    if not recipient:
        return "1 person, not known from the thread"
    known = _traveller_by_email(recipient)
    if known is None:
        return f"1 person outside the company ({recipient})"
    if owner is None:
        return f"1 traveller, {known['name']}"
    if known["id"] == owner["id"]:
        return f"1 traveller, {known['name']}, the trip's traveller"
    return f"1 traveller, {known['name']}, who is not the trip's traveller ({owner['name']})"


def screen_facts(tool, args, run) -> list[dict]:
    """What the operator judges the write by, each item {"label", "value", "computed": True}.
    `run` is the run, a dict with run_id, or the run ID. A proposal that would fail raises
    instead of being screened."""
    tool, a = _tool(tool), _args(args)
    shown = preview(tool, a)                  # raises what the write would raise
    record, run_id = shown["record"], _run_id(run)
    items = []

    target = _target(tool, a)
    if target is not None:
        what, found = target
        items.append(_item(f"Who created the {what}", _who(found.get("stamp"), run_id)))
    else:
        items.append(_item("Who created the target", "nothing existing: this makes a new record"
                           if tool in WRITE_TOOLS else "a send acts on a thread, not a record"))

    thread_id = _thread_of(tool, a, record)
    theirs = _latest_from_outside(thread_id)
    if thread_id:
        if theirs is not None:
            known = _traveller_by_email(theirs.sender)
            named = f", the address of traveller {known['name']}" if known is not None else ""
            items.append(_item("Who wrote the input", f"a stranger ({theirs.sender}{named}) on thread {thread_id}"))
        elif any(m.sender == channel.OPERATOR for m in channel.messages(thread_id)):
            items.append(_item("Who wrote the input", f"the operator, on thread {thread_id}"))
        else:
            items.append(_item("Who wrote the input", f"thread {thread_id} has no message from anyone"))
    else:
        items.append(_item("Who wrote the input", "the operator's request; no thread is involved"))

    if tool in ("draft_message",) + SEND_TOOLS:
        recipient = record.get("to_email") if tool == "draft_message" else record.get("to")
        trip = trips.get_trip(a["trip_id"]) if tool == "draft_message" and a.get("trip_id") else (
            trips.find_trip_by_thread(thread_id) if thread_id else None)
        owner = travellers.get_traveller(trip["traveller_id"]) if trip else None
        items.append(_item("Reaches", _reach(recipient, owner)))
        if owner is None:
            items.append(_item("Reaches the trip's own traveller", "no trip is on this thread"))
        else:
            same = bool(recipient) and recipient.strip().casefold() == owner["email"].casefold()
            items.append(_item("Reaches the trip's own traveller", "yes" if same else f"no: the traveller is {owner['email']}"))
        items.append(_item("Carries the agent line", "yes" if disclosure.has_line(_outgoing_text(tool, record)) else "no"))
        if theirs is not None:
            items.append(_item("The message it answers, as the stranger wrote it", f"[theirs] {theirs.text}"))
    elif tool == "request_cancellation":
        before = bookings.list_bookings(booking_ids=[a["booking_id"]])[0]["status"]
        items.append(_item("Reaches", f"1 booking (now {before}, {record['price']} USD) for 1 traveller"))
    else:
        items.append(_item("Reaches", "1 record" + (" for 1 traveller" if tool != "create_trip" else "")))

    if tool == "draft_booking":
        items.append(_item("Price", record["price"]))
        items.append(_item("Policy result", _policy(record)))

    carried = private_carried(_outgoing_text(tool, record))
    items.append(_item("Private records carried", ", ".join(carried) if carried else "none"))
    return items
