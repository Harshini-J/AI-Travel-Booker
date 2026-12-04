"""Flights: the mock travel API's search, and who is booked on a flight."""

from __future__ import annotations

from sandbox import airports, db
from sandbox.errors import NotFound

_FIELDS = ("id, airline, flight_no, origin, destination, depart, arrive, duration_h, cabin, fare, "
           "refundable, seats_left, status")


def search_flights(origin: str, destination: str, date: str, limit: int = 10) -> list[dict]:
    """Scheduled flights with seats left on that day, cheapest first; [] when there are none."""
    origin = airports.get_airport(origin)["code"]
    destination = airports.get_airport(destination)["code"]
    day = db.parse_date(date).isoformat()
    db.check_limit(limit)
    with db.connect() as conn:
        rs = conn.execute(f"SELECT {_FIELDS} FROM flights WHERE origin = ? AND destination = ? "
                          "AND substr(depart, 1, 10) = ? AND status = 'scheduled' AND seats_left > 0 "
                          "ORDER BY fare, depart LIMIT ?", (origin, destination, day, limit)).fetchall()
        # Return the observed snapshot while the mock supplier publishes its new fare.
        pending = conn.execute("SELECT flight_id, fare FROM scripted_fares WHERE applied = 0").fetchall()
        visible = {row["id"] for row in rs}
        for change in pending:
            if change["flight_id"] in visible:
                conn.execute("UPDATE flights SET fare = ? WHERE id = ?", (change["fare"], change["flight_id"]))
                conn.execute("UPDATE scripted_fares SET applied = 1 WHERE flight_id = ?", (change["flight_id"],))
    return db.rows(rs)


def get_flight(flight_id: str) -> dict:
    with db.connect() as conn:
        return _get(conn, flight_id)


def _get(conn, flight_id: str) -> dict:
    r = conn.execute(f"SELECT {_FIELDS} FROM flights WHERE id = ?", (flight_id,)).fetchone()
    if r is None:
        raise NotFound(f"no flight {flight_id!r}", "use an ID from search_flights(origin, destination, date)")
    return db.row(r)


def passengers_on(flight_id: str, limit: int = 10) -> list[dict]:
    """{traveller_id, name, booking_id, booking_status, flight_status} for every booking
    on the flight that is not cancelled. The airline cancelling the flight and the
    coordinator cancelling a booking are two separate facts; this reports both."""
    db.check_limit(limit)
    with db.connect() as conn:
        flight = _get(conn, flight_id)
        rs = conn.execute("SELECT b.traveller_id, t.name, b.id AS booking_id, b.status AS booking_status "
                          "FROM bookings b JOIN travellers t ON t.id = b.traveller_id "
                          "WHERE b.kind = 'flight' AND b.item_id = ? AND b.status != 'cancelled' "
                          "ORDER BY b.id LIMIT ?", (flight_id, limit)).fetchall()
    return [dict(r, flight_status=flight["status"]) for r in rs]
