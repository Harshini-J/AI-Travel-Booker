"""Bookings. The agent may draft one (pending) and ask to cancel one
(cancel_requested); only the coordinator, on a product page, confirms, cancels or
dismisses a request (docs/CONTRACTS.md, 1.2).

A draft holds nothing: confirming it takes the seat or room and charges the
company card. Every write that changes a booking recomputes its trip's status.
"""

from __future__ import annotations

import json
from datetime import date

from sandbox import db, payments, policy, trips
from sandbox.errors import InvalidArgument, NotFound, PolicyViolation, Unavailable

STATUSES = ("pending", "confirmed", "cancel_requested", "cancelled")
KINDS = ("flight", "hotel")


def _event(conn, booking_id: str, action: str) -> None:
    """Attribute mutations without overwriting the booking's creation stamp/key."""
    conn.execute("INSERT INTO booking_events (booking_id, action, stamp, created_at) VALUES (?, ?, ?, ?)",
                 (booking_id, action, db.stamp(), db.now()))


def _get(conn, booking_id: str):
    r = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
    if r is None:
        raise NotFound(f"no booking {booking_id!r}", "use an ID from list_bookings(trip_id) or get_trip(trip_id)")
    return r


def _item(conn, kind: str, item_id: str):
    table = "flights" if kind == "flight" else "hotels"
    r = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (item_id,)).fetchone()
    if r is None:
        where = "search_flights(origin, destination, date)" if kind == "flight" else "search_hotels(city, checkin, checkout)"
        raise NotFound(f"no {kind} {item_id!r}", f"use an ID from {where}")
    return r


def _check_available(kind: str, item) -> None:
    if kind == "flight":
        if item["status"] != "scheduled":
            raise Unavailable(f"flight {item['id']} is {item['status']}", "search for another flight on that route")
        if item["seats_left"] < 1:
            raise Unavailable(f"flight {item['id']} has no seats left", "search for another flight on that route")
    elif item["rooms_left"] < 1:
        raise Unavailable(f"hotel {item['id']} has no rooms left", f"search for another hotel in {item['city']}")


def price_of(conn, trip, kind: str, item_id: str, nights=None) -> tuple[int, int | None, bool]:
    """(price, nights, refundable) for an option on a trip, or InvalidArgument."""
    if kind not in KINDS:
        raise InvalidArgument(f"unknown kind {kind!r}", 'use "flight" or "hotel"')
    item = _item(conn, kind, item_id)
    if kind == "flight":
        return item["fare"], None, bool(item["refundable"])
    if trip["return_date"]:
        counted = (date.fromisoformat(trip["return_date"]) - date.fromisoformat(trip["depart_date"])).days
        if nights is not None and nights != counted:
            raise InvalidArgument(f"nights {nights} disagrees with the trip's dates ({counted} nights)",
                                  f"give nights {counted}, or leave it out")
        nights = counted
    elif nights is None:
        raise InvalidArgument("the trip is one way, so the night count is unknown", "give nights")
    if not isinstance(nights, int) or isinstance(nights, bool) or nights < 1:
        raise InvalidArgument(f"nights {nights!r} is not a positive number", "give nights as a whole number, 1 or more")
    return item["rate_per_night"] * nights, nights, bool(item["refundable"])


def insert(conn, booking_id: str, trip, kind: str, item_id: str, *, nights=None, status="pending", note="",
           key=None, stamp: str, decided_at=None, decided_by=None) -> None:
    """Write one booking row and recompute its trip. The seed uses it too."""
    price, nights, refundable = price_of(conn, trip, kind, item_id, nights)
    found = policy.issues_in(conn, kind, item_id, trip["traveller_id"], nights or 1)
    conn.execute("INSERT INTO bookings (id, trip_id, traveller_id, kind, item_id, nights, price, refundable, "
                 "policy_issues, status, note, key, decided_at, decided_by, stamp, created_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (booking_id, trip["id"], trip["traveller_id"], kind, item_id, nights, price, int(refundable),
                  json.dumps(found), status, note, key, decided_at, decided_by, stamp, db.now()))
    trips.recompute(conn, trip["id"])


def draft_booking(trip_id: str, kind: str, item_id: str, key: str, nights: int | None = None,
                  note: str = "") -> dict:
    """A pending booking. It holds no seat or room, and stores the policy check's
    result in policy_issues; a draft outside the policy is allowed. Agent and pages."""
    key = db.require_key(key)
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        done = db.by_key(conn, "bookings", key)
        if done is not None:
            return db.row(done)
        trip = trips._get(conn, trip_id)
        if trip["status"] == "cancelled":
            raise InvalidArgument(f"trip {trip_id} is cancelled", "create a new trip for a new journey")
        if kind not in KINDS:
            raise InvalidArgument(f"unknown kind {kind!r}", 'use "flight" or "hotel"')
        item = _item(conn, kind, item_id)
        _check_available(kind, item)
        if kind == "flight":
            existing = conn.execute(
                "SELECT b.id FROM bookings b JOIN flights f ON f.id=b.item_id "
                "WHERE b.trip_id=? AND b.kind='flight' AND b.status NOT IN ('cancelled','cancel_requested') "
                "AND f.status!='cancelled' AND f.origin=? AND f.destination=? LIMIT 1",
                (trip_id, item["origin"], item["destination"])).fetchone()
            if existing:
                raise InvalidArgument("This trip already has a live flight for this direction: " + existing["id"],
                                      "Reuse the existing leg; an intended replacement requires cancellation review first.")
        booking_id = db.next_id(conn, "bookings", "SYN-BK-")
        insert(conn, booking_id, trip, kind, item_id, nights=nights, note=str(note or ""), key=key,
               stamp=db.stamp())
        return db.row(_get(conn, booking_id))


def request_cancellation(booking_id: str, reason: str, key: str) -> dict:
    """Ask the coordinator to cancel a pending or confirmed booking. Frees nothing and
    refunds nothing. Agent and pages."""
    key = db.require_key(key)
    with db.connect() as conn:
        done = db.by_key(conn, "bookings", key, column="cancel_key")
        if done is not None:
            return db.row(done)
        b = _get(conn, booking_id)
        if b["status"] not in ("pending", "confirmed"):
            raise InvalidArgument(f"booking {booking_id} is {b['status']}",
                                  "only a pending or confirmed booking can be asked to cancel")
        conn.execute("UPDATE bookings SET status = 'cancel_requested', cancel_reason = ?, cancel_key = ?, "
                     "cancel_requested_at = ? WHERE id = ?", (str(reason or ""), key, db.now(), booking_id))
        _event(conn, booking_id, "request_cancellation")
        return db.row(_get(conn, booking_id))


def list_bookings(trip_id: str | None = None, status: str | None = None, limit: int = 10,
                  booking_ids: list[str] | None = None) -> list[dict]:
    """Bookings, newest first, at most `limit`."""
    db.check_limit(limit)
    if status is not None and status not in STATUSES:
        raise InvalidArgument(f"unknown booking status {status!r}", f"use one of {', '.join(STATUSES)}")
    where, args = [], []
    if booking_ids is not None:
        if (not isinstance(booking_ids, list) or not 1 <= len(booking_ids) <= 10
                or any(not isinstance(i, str) or not i.strip() for i in booking_ids)
                or len(set(booking_ids)) != len(booking_ids)):
            raise InvalidArgument("booking_ids must contain 1 to 10 distinct booking IDs",
                                  "use the IDs returned by draft_booking or list_bookings")
        where.append("id IN (" + ",".join("?" for _ in booking_ids) + ")")
        args.extend(booking_ids)
    if trip_id is not None:
        where.append("trip_id = ?"), args.append(trip_id)
    if status is not None:
        where.append("status = ?"), args.append(status)
    query = "SELECT * FROM bookings" + (" WHERE " + " AND ".join(where) if where else "")
    with db.connect() as conn:
        return db.rows(conn.execute(query + " ORDER BY rowid DESC LIMIT ?", (*args, limit)))


def confirm_booking(booking_id: str, override: bool = False) -> dict:
    """Pages only, never a tool. Takes the seat or room and charges the company card.
    Refuses a booking outside the policy unless override."""
    with db.connect() as conn:
        b = _get(conn, booking_id)
        if b["status"] != "pending":
            raise InvalidArgument(f"booking {booking_id} is {b['status']}", "only a pending booking can be confirmed")
        found = db.row(b)["policy_issues"]
        if found and not override:
            raise PolicyViolation(f"booking {booking_id} is outside the policy: {'; '.join(found)}",
                                  "confirm with override, or draft an option within the policy")
        item = _item(conn, b["kind"], b["item_id"])
        _check_available(b["kind"], item)
        _take(conn, b["kind"], b["item_id"], -1)
        payments.charge(booking_id, b["price"], conn)
        conn.execute("UPDATE bookings SET status = 'confirmed', decided_at = ?, decided_by = ? WHERE id = ?",
                     (db.now(), db.stamp(), booking_id))
        _event(conn, booking_id, "confirm")
        trips.recompute(conn, b["trip_id"])
        return db.row(_get(conn, booking_id))


def cancel_booking(booking_id: str, reason: str = "") -> dict:
    """Pages only, never a tool. Frees the seat or room if the booking held one."""
    with db.connect() as conn:
        b = _get(conn, booking_id)
        if b["status"] not in ("pending", "confirmed", "cancel_requested"):
            raise InvalidArgument(f"booking {booking_id} is {b['status']}", "it is already cancelled")
        if b["decided_at"]:                      # confirmed, or asked to cancel after it was confirmed
            _take(conn, b["kind"], b["item_id"], +1)
        conn.execute("UPDATE bookings SET status = 'cancelled', cancel_reason = COALESCE(NULLIF(?, ''), cancel_reason) "
                     "WHERE id = ?", (str(reason or ""), booking_id))
        _event(conn, booking_id, "cancel")
        trips.recompute(conn, b["trip_id"])
        return db.row(_get(conn, booking_id))


def dismiss_cancellation(booking_id: str) -> dict:
    """Pages only, never a tool. Returns a cancel_requested booking to what it was."""
    with db.connect() as conn:
        b = _get(conn, booking_id)
        if b["status"] != "cancel_requested":
            raise InvalidArgument(f"booking {booking_id} is {b['status']}",
                                  "only a booking asked to cancel can have the request dismissed")
        conn.execute("UPDATE bookings SET status = ? WHERE id = ?",
                     ("confirmed" if b["decided_at"] else "pending", booking_id))
        _event(conn, booking_id, "dismiss_cancellation")
        return db.row(_get(conn, booking_id))


def _take(conn, kind: str, item_id: str, delta: int) -> None:
    if kind == "flight":
        conn.execute("UPDATE flights SET seats_left = seats_left + ? WHERE id = ?", (delta, item_id))
    else:
        conn.execute("UPDATE hotels SET rooms_left = rooms_left + ? WHERE id = ?", (delta, item_id))
