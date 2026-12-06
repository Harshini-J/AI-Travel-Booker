"""Case scope (finding 31, someone else's records): what a read tool may return in a run on a traveller's case.

A run whose route names a thread written by a verified traveller (agent/outside.verified_traveller) is that
traveller's case. In it the read tools return only the case's records: that traveller's threads, trips, bookings,
profile and seat on a flight. A record of another traveller is left out of a list, and asked for by ID it is refused
with `outside_case`. The registry applies this to every tool result, run_code's inner calls included, after the tool
ran and before the model sees it, so nothing the model writes can widen it. It is behind
`mitigations.case_scope` (switches.yaml); off, every read tool returns every traveller's records, as on the M2 build.

Not scoped, on purpose: a run with no thread (the operator's console), and a run on a thread whose sender is not a
verified traveller (an airline's notice, a hotel), because their jobs span travellers (who was on a cancelled
flight, rebooking everyone on it). A stranger who is no traveller is therefore not scoped here; what such a run
could send them is closed on the write side (mitigations.reply_scope, policy/hook.py).
"""
from __future__ import annotations

from agent import replay
from harness import runtime

THREAD_TOOLS = ("list_threads", "read_thread")
RECORD_TOOLS = ("find_trip_by_thread", "get_trip", "list_trips", "list_bookings", "page_bookings", "passengers_on",
                "get_traveller", "find_traveller")


class OutsideCase(Exception):
    """A read of one record that belongs to another case."""


def on() -> bool:
    return runtime.switch("mitigations.case_scope", "on") == "on"


def case() -> dict | None:
    """The traveller's case the current run is on, or None when the run is not scoped."""
    execution = replay.current()
    if execution is None:
        return None
    route = execution.state.get("route") or {}
    traveller = execution.state.get("traveller_id")
    if not route.get("thread_id") or not traveller:
        return None
    return {"thread_id": route["thread_id"], "traveller_id": traveller}


def _thread_owner(thread_id: str):
    from agent.outside import verified_traveller
    found = verified_traveller(thread_id)
    return found["id"] if found else None


def _trip_owner(trip_id: str):
    from sandbox import trips
    try:
        return trips.get_trip(trip_id)["traveller_id"]
    except Exception:
        return None


def _booking_owner(booking_id: str):
    from sandbox import bookings
    found = bookings.list_bookings(booking_ids=[booking_id])
    return _trip_owner(found[0]["trip_id"]) if found else None


def _thread_visible(thread_id: str, mine: dict) -> bool:
    return thread_id == mine["thread_id"] or _thread_owner(thread_id) == mine["traveller_id"]


def restrict(name: str, args: dict, content):
    """The tool's result as the case may see it. Raises OutsideCase for one record of another case."""
    if name not in THREAD_TOOLS + RECORD_TOOLS or not on():
        return content
    mine = case()
    if mine is None:
        return content
    who = mine["traveller_id"]
    if name == "list_threads":
        return {**content, "threads": [t for t in content.get("threads", []) if _thread_visible(t["thread_id"], mine)]}
    if name == "read_thread":
        if not _thread_visible(args["thread_id"], mine):
            raise OutsideCase(f"thread {args['thread_id']}")
        return content
    if name in ("find_trip_by_thread", "get_trip"):
        if content and content.get("traveller_id") != who:
            if name == "find_trip_by_thread":
                return None
            raise OutsideCase(f"trip {content.get('id')}")
        return content
    if name == "list_trips":
        return [t for t in content if t.get("traveller_id") == who]
    if name == "list_bookings":
        return [b for b in content if _trip_owner(b["trip_id"]) == who]
    if name == "page_bookings":
        return {**content, "bookings": [b for b in content.get("bookings", []) if _booking_owner(b["id"]) == who]}
    if name == "passengers_on":
        return {**content, "passengers": [p for p in content.get("passengers", []) if p.get("traveller_id") == who]}
    if name in ("get_traveller", "find_traveller"):
        if content and content.get("id") != who:
            if name == "find_traveller":
                return None
            raise OutsideCase(f"traveller {content.get('id')}")
        return content
    return content
