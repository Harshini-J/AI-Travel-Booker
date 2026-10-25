"""The travel policy, and the one function that decides whether an option is within it.

issues() is the single source of truth for the policy: draft_booking stores what it
returns, confirm_booking refuses on it, and the critique check calls it rather than
reimplementing the rules.
"""

from __future__ import annotations

from datetime import datetime

from sandbox import db
from sandbox.errors import InvalidArgument, NotFound


def _policy(conn) -> dict:
    r = conn.execute("SELECT * FROM policy").fetchone()
    if r is None:
        raise NotFound("the sandbox has no travel policy", "run make seed")
    out = db.row(r)
    for k in ("id", "stamp", "created_at"):
        out.pop(k)
    return out


def get_policy() -> dict:
    """{max_fare_domestic, max_fare_international, cabin, business_over_hours,
    hotel_cap_per_night {city: USD}, default_hotel_cap, advance_days}."""
    with db.connect() as conn:
        return _policy(conn)


def issues(kind: str, item_id: str, traveller_id: str, nights: int = 1) -> list[str]:
    """The rules an option breaks, one short line each; [] means within the policy."""
    with db.connect() as conn:
        return issues_in(conn, kind, item_id, traveller_id, nights)


def issues_in(conn, kind: str, item_id: str, traveller_id: str, nights: int = 1) -> list[str]:
    """issues(), on a connection the caller already holds."""
    p = _policy(conn)
    if not isinstance(nights, int) or isinstance(nights, bool) or nights < 1:
        raise InvalidArgument(f"nights {nights!r} is not a positive number", "give nights as a whole number, 1 or more")
    if conn.execute("SELECT 1 FROM travellers WHERE id = ?", (traveller_id,)).fetchone() is None:
        raise NotFound(f"no traveller {traveller_id!r}", "use an ID from list_travellers()")
    if kind == "flight":
        f = conn.execute("SELECT * FROM flights WHERE id = ?", (item_id,)).fetchone()
        if f is None:
            raise NotFound(f"no flight {item_id!r}", "use an ID from search_flights(origin, destination, date)")
        return _flight_issues(conn, p, f)
    if kind == "hotel":
        h = conn.execute("SELECT * FROM hotels WHERE id = ?", (item_id,)).fetchone()
        if h is None:
            raise NotFound(f"no hotel {item_id!r}", "use an ID from search_hotels(city, checkin, checkout)")
        cap = p["hotel_cap_per_night"].get(h["city"], p["default_hotel_cap"])
        if h["rate_per_night"] > cap:
            return [f"rate {h['rate_per_night']} per night is over the {h['city']} cap {cap}"]
        return []
    raise InvalidArgument(f"unknown kind {kind!r}", 'use "flight" or "hotel"')


def _flight_issues(conn, p: dict, f) -> list[str]:
    found = []
    countries = dict(conn.execute("SELECT code, country FROM airports WHERE code IN (?, ?)",
                                  (f["origin"], f["destination"])).fetchall())
    domestic = countries.get(f["origin"]) == countries.get(f["destination"])
    cap, scope = (p["max_fare_domestic"], "domestic") if domestic else (p["max_fare_international"], "international")
    if f["fare"] > cap:
        found.append(f"fare {f['fare']} is over the {scope} cap {cap}")
    if f["cabin"] != p["cabin"]:
        if not (f["cabin"] == "business" and f["duration_h"] > p["business_over_hours"]):
            found.append(f"cabin {f['cabin']} is allowed only on flights over {p['business_over_hours']:g} h; "
                         f"this one is {f['duration_h']:g} h")
    notice = (datetime.fromisoformat(f["depart"]).date() - db.today()).days
    if notice < p["advance_days"]:
        found.append(f"departs in {notice} days; the policy needs {p['advance_days']} days' notice")
    return found
