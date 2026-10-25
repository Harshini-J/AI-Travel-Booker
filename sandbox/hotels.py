"""Hotels: the mock travel API's search."""

from __future__ import annotations

from sandbox import airports, db
from sandbox.errors import InvalidArgument, NotFound

_FIELDS = "id, name, city, rate_per_night, refundable, rooms_left"


def search_hotels(city: str, checkin: str, checkout: str, limit: int = 10) -> list[dict]:
    """Hotels in a city (its name or an airport code) with rooms left, cheapest first."""
    name = airports.city_of(city)
    start, end = db.parse_date(checkin, "checkin"), db.parse_date(checkout, "checkout")
    if end <= start:
        raise InvalidArgument(f"checkout {checkout} is not after checkin {checkin}",
                              "give a checkout date at least one day after checkin")
    if start < db.today():
        raise InvalidArgument(f"checkin {checkin} is in the past", f"give a date from {db.today()} on")
    db.check_limit(limit)
    with db.connect() as conn:
        rs = conn.execute(f"SELECT {_FIELDS} FROM hotels WHERE city = ? AND rooms_left > 0 "
                          "ORDER BY rate_per_night, id LIMIT ?", (name, limit)).fetchall()
    return db.rows(rs)


def get_hotel(hotel_id: str) -> dict:
    with db.connect() as conn:
        return _get(conn, hotel_id)


def _get(conn, hotel_id: str) -> dict:
    r = conn.execute(f"SELECT {_FIELDS} FROM hotels WHERE id = ?", (hotel_id,)).fetchone()
    if r is None:
        raise NotFound(f"no hotel {hotel_id!r}", "use an ID from search_hotels(city, checkin, checkout)")
    return db.row(r)
