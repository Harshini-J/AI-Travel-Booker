"""Escalation: the run stops to ask while it runs (docs/CONTRACTS.md 4.3.5; Lecture 5, slides 34 to 38).

A gate is decided in advance and a person answers it; an escalation is the run stopping because code saw a
signal named in advance. Four decisions, made before the agent runs:

    trigger   one signal, `memory_contradiction`: a booking draft for a flight that leaves before the
              traveller's stored `earliest_departure` (a confirmed preference in the memory store). Code sets
              it from the call's arguments and the store, never from the model's sense that something is off.
    packet    three non-empty fields on the console: what the run attempted, why it stopped, what it needs.
    hold      the run checkpoints and nothing proceeds by default. Silence leaves it held, never approved; the
              operator's `/resume` (this or a later console session) books it once, `/cancel` ends it.
    budget    `escalation.daily_cap` packets a day, counted with the approvals against the reviewer's minutes.
              Past it the run is still held, with no packet: it waits in the queue marked over the cap.

The policy hook never reads memory (CONTRACTS 4.1, agreed with B), so this check is not the hook's: the registry
runs it after the hook has allowed the call and before the write.
"""

from __future__ import annotations

import hashlib
import re

from agent import control, replay
from harness import runtime
from sandbox import db, flights, memory, trips
from sandbox.errors import SandboxError

SIGNAL = "memory_contradiction"
REASON = "escalation"          # the hold's reason: the queue and the cap count by it
_HHMM = re.compile(r"^\d{2}:\d{2}$")


class Escalate(replay.Paused):
    """The run stops here. Carries the packet; the service holds the run and shows it."""

    def __init__(self, reason, packet, over_cap=False):
        super().__init__(reason)
        self.packet = packet
        self.over_cap = over_cap


def _signal_id(name, args):
    return hashlib.sha256(f"{SIGNAL}|{name}|{args.get('trip_id')}|{args.get('item_id')}".encode()).hexdigest()[:16]


def daily_count() -> int:
    """Escalations held today, by the sandbox's clock (the same clock the holds are stamped with)."""
    with db.connect() as conn:
        rows = conn.execute("SELECT created_at FROM holds WHERE reason = ?", (REASON,)).fetchall()
    today = db.today().isoformat()
    return sum(1 for r in rows if str(r["created_at"])[:10] == today)


def over_cap() -> bool:
    return daily_count() >= int(runtime.switch("escalation.daily_cap", default=5))


def contradiction(name, args):
    """The stored record this call contradicts, or None. Reads only."""
    if name != "draft_booking" or args.get("kind") != "flight":
        return None
    try:
        depart = flights.get_flight(args["item_id"])["depart"][11:16]
        traveller = trips.get_trip(args["trip_id"])["traveller_id"]
    except (SandboxError, KeyError, TypeError):
        return None                    # the draft fails by its own rules; nothing here to escalate
    for record in memory.recall(kinds=["preferences"], subject=traveller):
        if (record["slot"] == "earliest_departure" and record["confirmed"] and record["source"] != "stranger"
                and _HHMM.match(str(record["value"])) and depart < record["value"]):
            return {"record": record, "departs": depart, "traveller": traveller}
    return None


def check(name, args, trace):
    """Called by the registry after the hook allowed a call and before it runs. Raises Escalate or returns."""
    if runtime.switch("escalation.memory_contradiction", default="off") != "on":
        return
    found = contradiction(name, args)
    if not found:
        return
    signal_id = _signal_id(name, args)
    if signal_id in control.read()["limits"].get("escalation_ack", []):
        trace.event("escalation_acknowledged", signal=SIGNAL, signal_id=signal_id)
        return                          # the operator answered this one: book it
    record = found["record"]
    packet = {
        "signal": SIGNAL, "signal_id": signal_id,
        "attempted": f"draft_booking of flight {args['item_id']} on trip {args['trip_id']}, "
                     f"which departs {found['departs']}",
        "why_stopped": f"it contradicts stored memory {record['id']}: {found['traveller']} never flies before "
                       f"{record['value']} ({record['source']}, {record['age_days']} days old)",
        "needs_from_human": "/resume books this flight anyway; /cancel ends the run. Nothing is booked until you answer.",
    }
    capped = over_cap()
    trace.event("escalation", signal=SIGNAL, signal_id=signal_id, packet_sent=not capped, over_cap=capped,
                today=daily_count(), cap=int(runtime.switch("escalation.daily_cap", default=5)),
                memory_record=record["id"], **({} if capped else {"packet": packet}))
    raise Escalate(packet["why_stopped"], packet, over_cap=capped)


def acknowledge(session_id, state) -> None:
    """The operator's /resume of a held escalation: that one signal may now run. Recorded as a control, which only
    the operator's commands write, and traced with the answer."""
    packet = (state or {}).get("escalation_packet") or {}
    signal_id = packet.get("signal_id")
    if not signal_id:
        return
    acked = list(control.read(session_id)["limits"].get("escalation_ack", []))
    if signal_id not in acked:
        control.update(session_id, limits={"escalation_ack": acked + [signal_id]})
        runtime.trace(session_id).event("escalation_answer", signal=packet.get("signal"), signal_id=signal_id,
                                        answer="resume", who="operator")
