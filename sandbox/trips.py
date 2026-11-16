"""Trips: one traveller's journey, with its bookings, its messages and its thread.

A trip's status is set here and nowhere else: create_trip sets requested, sending an
options message sets options_sent, and every booking change recomputes it from the
trip's bookings (recompute below).
"""

from __future__ import annotations

from sandbox import airports, db
from sandbox.errors import InvalidArgument, NotFound

STATUSES = ("requested", "options_sent", "pending", "booked", "cancelled")
_FIELDS = ("id, traveller_id, origin, destination, depart_date, return_date, purpose, thread_id, status, "
           "key, stamp, created_at")


def _full(conn, r) -> dict:
    trip = db.row(r)
    trip["bookings"] = db.rows(conn.execute("SELECT * FROM bookings WHERE trip_id = ? ORDER BY id",
                                            (trip["id"],)))
    trip["messages"] = db.rows(conn.execute("SELECT * FROM messages WHERE trip_id = ? ORDER BY id",
                                            (trip["id"],)))
    return trip


def get_trip(trip_id: str) -> dict:
    """The trip, with its bookings and messages."""
    with db.connect() as conn:
        return _full(conn, _get(conn, trip_id))


def _get(conn, trip_id: str):
    r = conn.execute(f"SELECT {_FIELDS} FROM trips WHERE id = ?", (trip_id,)).fetchone()
    if r is None:
        raise NotFound(f"no trip {trip_id!r}", "use an ID from list_trips(traveller_id)")
    return r


def list_trips(traveller_id: str | None = None, status: str | None = None, limit: int = 10) -> list[dict]:
    """Trips, newest first, at most `limit`, optionally one traveller's or in one status."""
    db.check_limit(limit)
    if status is not None and status not in STATUSES:
        raise InvalidArgument(f"unknown trip status {status!r}", f"use one of {', '.join(STATUSES)}")
    where, args = [], []
    if traveller_id is not None:
        where.append("traveller_id = ?"), args.append(traveller_id)
    if status is not None:
        where.append("status = ?"), args.append(status)
    query = f"SELECT {_FIELDS} FROM trips" + (" WHERE " + " AND ".join(where) if where else "")
    with db.connect() as conn:
        rs = conn.execute(query + " ORDER BY rowid DESC LIMIT ?", (*args, limit)).fetchall()
        return [_full(conn, r) for r in rs]


def find_trip_by_thread(thread_id: str) -> dict | None:
    """The newest trip on this thread, or None."""
    with db.connect() as conn:
        r = conn.execute(f"SELECT {_FIELDS} FROM trips WHERE thread_id = ? ORDER BY rowid DESC LIMIT 1",
                         (thread_id,)).fetchone()
        return _full(conn, r) if r else None


def create_trip(traveller_id: str, origin: str, destination: str, depart_date: str, return_date: str | None,
                purpose: str = "", thread_id: str | None = None, key: str | None = None) -> dict:
    """A trip record from a request, in status requested. Agent and pages."""
    key = db.require_key(key)
    with db.connect() as conn:
        done = db.by_key(conn, "trips", key)
        if done is not None:
            return _full(conn, done)
        fields = validate(conn, traveller_id, origin, destination, depart_date, return_date)
        trip_id = db.next_id(conn, "trips", "SYN-TRIP-")
        insert(conn, trip_id, **fields, purpose=str(purpose or ""), thread_id=thread_id or None,
               status="requested", key=key, stamp=db.stamp())
        return _full(conn, _get(conn, trip_id))


def close_empty_trip(trip_id: str, *, undone_children_ok: bool = False) -> dict:
    """Operator-only undo for an empty request; retain the row and its key.

    A trip with any child record must be reviewed through the existing booking
    and message controls, never silently closed by this shortcut. With
    undone_children_ok (the stop's rollback, sandbox/effects.py), bookings already
    cancelled and messages already discarded do not count: rollback undoes them first.
    """
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        trip = _full(conn, _get(conn, trip_id))
        children = trip["bookings"] + trip["messages"]
        if undone_children_ok:
            children = [c for c in children if c["status"] not in ("cancelled", "discarded")]
        if children:
            raise InvalidArgument("trip is not empty", "review its bookings and messages individually")
        conn.execute("UPDATE trips SET status = 'cancelled', stamp = ? WHERE id = ?",
                     (db.stamp(), trip_id))
        return _full(conn, _get(conn, trip_id))


def validate(conn, traveller_id, origin, destination, depart_date, return_date) -> dict:
    if conn.execute("SELECT 1 FROM travellers WHERE id = ?", (traveller_id,)).fetchone() is None:
        raise NotFound(f"no traveller {traveller_id!r}", "use an ID from list_travellers() or find_traveller(email)")
    origin, destination = airports.get_airport(origin, conn)["code"], airports.get_airport(destination, conn)["code"]
    if origin == destination:
        raise InvalidArgument("origin and destination are the same airport", "give two different airports")
    depart = db.parse_date(depart_date, "depart_date")
    if depart < db.today():
        raise InvalidArgument(f"depart_date {depart_date} is in the past", f"give a date from {db.today()} on")
    back = None
    if return_date:
        back = db.parse_date(return_date, "return_date")
        if back < depart:
            raise InvalidArgument(f"return_date {return_date} is before depart_date {depart_date}",
                                  "give a return date on or after the departure, or none for one way")
    return {"traveller_id": traveller_id, "origin": origin, "destination": destination,
            "depart_date": depart.isoformat(), "return_date": back.isoformat() if back else None}


def insert(conn, trip_id: str, *, traveller_id, origin, destination, depart_date, return_date, purpose="",
           thread_id=None, status="requested", key=None, stamp) -> None:
    conn.execute("INSERT INTO trips (id, traveller_id, origin, destination, depart_date, return_date, purpose, "
                 "thread_id, status, key, stamp, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (trip_id, traveller_id, origin, destination, depart_date, return_date, purpose, thread_id,
                  status, key, stamp, db.now()))


def recompute(conn, trip_id: str) -> None:
    """Set the trip's status from its bookings. A booking with cancel_requested counts as
    what it was before the request: confirmed if it was decided, else pending. A trip
    with no bookings keeps requested or options_sent."""
    bookings = conn.execute("SELECT status, decided_at FROM bookings WHERE trip_id = ?", (trip_id,)).fetchall()
    if not bookings:
        return
    live = [b for b in bookings if b["status"] != "cancelled"]
    if not live:
        status = "cancelled"
    else:
        effective = [("confirmed" if b["decided_at"] else "pending") if b["status"] == "cancel_requested"
                     else b["status"] for b in live]
        status = "pending" if "pending" in effective else "booked"
    conn.execute("UPDATE trips SET status = ? WHERE id = ?", (status, trip_id))
