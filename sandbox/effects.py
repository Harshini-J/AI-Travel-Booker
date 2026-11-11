"""What the agent's writes did, and how to undo them (docs/CONTRACTS.md 4.1.2 and 4.1.3).

`effect_for_key` is for B's three exits and for the recovery test: did a keyed write
happen? It only reads. `compensate` is for B's rollback: it undoes one agent write with
the sandbox's own operator functions, or says there is nothing to do and why. Neither
is ever an agent tool.

The four agent writes and where each leaves its key:

    create_trip          trips.key
    draft_booking        bookings.key
    request_cancellation bookings.cancel_key  (on the booking it asked to cancel)
    draft_message        messages.key

Nothing here writes except through the existing functions of trips, bookings and
drafts, so every rule those functions enforce still holds.
"""

from __future__ import annotations

import sqlite3

from sandbox import bookings, db, drafts, trips
from sandbox.errors import InvalidArgument, NotFound, Unavailable

# (table, key column, the agent tool that wrote it)
_KEYS = (
    ("trips", "key", "create_trip"),
    ("bookings", "key", "draft_booking"),
    ("bookings", "cancel_key", "request_cancellation"),
    ("messages", "key", "draft_message"),
)

TOOLS = tuple(tool for _, _, tool in _KEYS)


def effect_for_key(key: str) -> dict:
    """Whether a write made under this key happened.

    Returns {"happened": False}, or {"happened": True, "tool", "id", "status", "stamp",
    "record"}. `stamp` is who made that write (the run or session ID), so the caller can
    tell its own earlier attempt from someone else's; for request_cancellation it is the
    stamp of the cancellation request, not of the booking's creation (None if no request
    event is recorded). `id` is the record the write made, or the booking a cancellation
    was requested on.

    B's three exits: happened means carry on with the record; not happened means retry
    under the same key; Unavailable means the outcome cannot be told, so escalate.

    Raises InvalidArgument for an empty key (a caller's bug: there is nothing to retry
    under), and Unavailable if the sandbox cannot be read.
    """
    if not isinstance(key, str) or not key.strip():
        raise InvalidArgument("effect_for_key needs a key", "pass the key the registry gave the write")
    try:
        with db.connect() as conn:
            for table, column, tool in _KEYS:
                found = db.by_key(conn, table, key, column=column)
                if found is None:
                    continue
                record = db.row(found)
                stamp = record["stamp"]
                if tool == "request_cancellation":
                    event = conn.execute(
                        "SELECT stamp FROM booking_events WHERE booking_id = ? AND action = 'request_cancellation' "
                        "ORDER BY id DESC LIMIT 1", (record["id"],)).fetchone()
                    stamp = event["stamp"] if event else None
                return {"happened": True, "tool": tool, "id": record["id"], "status": record["status"],
                        "stamp": stamp, "record": record}
    except sqlite3.Error as exc:
        raise Unavailable("the sandbox cannot be read, so it is not known whether the write happened",
                          "do not assume either way; escalate to the operator") from exc
    return {"happened": False}


def compensate(tool: str, record_id: str) -> dict:
    """Undo one agent write with the operator function that reverses it.

    Returns {"compensation": <function name>, "result": <what it returned>}, or
    {"compensation": "none", "result": None, "reason": ...} where the write cannot be
    undone from this state: it is already undone, something built on it must be undone
    first, it cannot be taken back, or the tool has no compensation at all (such as a
    message the agent sent on the channel). So the rollback can always print "none".

    `record_id` is the record the write made: a trip, a booking (for draft_booking and
    for request_cancellation, which acts on a booking) or a message. B calls this newest
    write first, as the operator's command, through the hook, and logs each.

    Raises NotFound for a record that does not exist.
    """
    handler = _COMPENSATIONS.get(tool)
    if handler is None:
        return _none(f"{tool} has no compensation")
    return handler(record_id)


def _none(reason: str) -> dict:
    return {"compensation": "none", "result": None, "reason": reason}


def _row(table: str, record_id: str, what: str) -> dict:
    with db.connect() as conn:
        found = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
    if found is None:
        raise NotFound(f"no {what} {record_id!r}", "use the ID the write returned")
    return db.row(found)


def _undo_create_trip(trip_id: str) -> dict:
    trip = trips.get_trip(trip_id)
    if trip["status"] == "cancelled":
        return _none(f"trip {trip_id} is already cancelled (its bookings were undone)")
    live = ([b["id"] for b in trip["bookings"] if b["status"] != "cancelled"]
            + [m["id"] for m in trip["messages"] if m["status"] != "discarded"])
    if live:
        return _none(f"trip {trip_id} still has {', '.join(live)}: undo the writes on it first")
    return {"compensation": "trips.close_empty_trip",
            "result": trips.close_empty_trip(trip_id, undone_children_ok=True)}


def _undo_draft_booking(booking_id: str) -> dict:
    booking = _row("bookings", booking_id, "booking")
    if booking["status"] == "cancelled":
        return _none(f"booking {booking_id} is already cancelled")
    if booking["status"] == "cancel_requested":
        return _none(f"booking {booking_id} has a cancellation requested: undo that first")
    if booking["decided_at"]:
        return _none(f"booking {booking_id} was confirmed by the operator; cancel it from the booking page if wanted")
    return {"compensation": "bookings.cancel_booking", "result": bookings.cancel_booking(booking_id, "rolled back")}


def _undo_request_cancellation(booking_id: str) -> dict:
    booking = _row("bookings", booking_id, "booking")
    if booking["status"] != "cancel_requested":
        return _none(f"booking {booking_id} is {booking['status']}, no longer waiting on a cancellation request")
    return {"compensation": "bookings.dismiss_cancellation", "result": bookings.dismiss_cancellation(booking_id)}


def _undo_draft_message(message_id: str) -> dict:
    message = _row("messages", message_id, "message")
    if message["status"] == "sent":
        return _none(f"message {message_id} was already sent; a sent message cannot be taken back")
    if message["status"] != "draft":
        return _none(f"message {message_id} is {message['status']}, not a draft")
    return {"compensation": "drafts.discard", "result": drafts.discard(message_id)}


_COMPENSATIONS = {
    "create_trip": _undo_create_trip,
    "draft_booking": _undo_draft_booking,
    "request_cancellation": _undo_request_cancellation,
    "draft_message": _undo_draft_message,
}
