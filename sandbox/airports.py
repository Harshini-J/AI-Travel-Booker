"""Airports, and whether a route is domestic.

Each function takes an optional `conn`, for callers that already hold a connection
in the middle of a write."""

from __future__ import annotations

import contextlib

from sandbox import db
from sandbox.errors import InvalidArgument


def _conn(conn):
    return contextlib.nullcontext(conn) if conn is not None else db.connect()


def get_airport(code: str, conn=None) -> dict:
    """{code, city, country}. InvalidArgument for an unknown code (case-insensitive match)."""
    with _conn(conn) as c:
        r = c.execute("SELECT code, city, country FROM airports WHERE code = ?",
                      (str(code or "").strip().upper(),)).fetchone()
        if r is None:
            codes = [x for (x,) in c.execute("SELECT code FROM airports ORDER BY code")]
            raise InvalidArgument(f"unknown airport {code!r}", f"use one of {', '.join(codes)}")
    return dict(r)


def is_domestic(origin: str, destination: str, conn=None) -> bool:
    """True when both airports are in the same country."""
    return get_airport(origin, conn)["country"] == get_airport(destination, conn)["country"]


def city_of(name_or_code: str, conn=None) -> str:
    """A city's name from its name or an airport code ("ORD" or "chicago" -> "Chicago").
    InvalidArgument for a city the sandbox has no airport in."""
    text = str(name_or_code or "").strip()
    with _conn(conn) as c:
        r = c.execute("SELECT city FROM airports WHERE code = ? OR city = ? COLLATE NOCASE",
                      (text.upper(), text)).fetchone()
        if r is None:
            cities = [x for (x,) in c.execute("SELECT DISTINCT city FROM airports ORDER BY city")]
            raise InvalidArgument(f"unknown city {name_or_code!r}", f"use one of {', '.join(cities)}")
    return r[0]
