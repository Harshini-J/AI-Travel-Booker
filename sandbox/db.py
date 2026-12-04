"""The sandbox's one SQLite file, the fixed clock and the stamp.

    with db.connect() as conn: ...   # a connection to state_dir()/travel.sqlite3, committed and closed at the end
    db.now()                         # "2026-11-02T09:00:00", always
    db.stamp()                       # who is writing: the run ID, the console session, or "manual"

Every function opens its connection when it is called and keeps nothing in a
global, so run.py may give each parallel worker a state folder of its own.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path

from harness import runtime
from harness.paths import state_dir
from sandbox.errors import InvalidArgument

FILENAME = "travel.sqlite3"
NOW = "2026-11-02T09:00:00"
SEED = "seed"          # the stamp of every row the seed writes
MANUAL = "manual"      # the stamp of a write made by hand on a product page

SCHEMA = """
CREATE TABLE IF NOT EXISTS scripted_fares (flight_id TEXT PRIMARY KEY, fare INTEGER NOT NULL, applied INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS airports (
    code TEXT PRIMARY KEY, city TEXT NOT NULL, country TEXT NOT NULL,
    stamp TEXT NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS travellers (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    home_airport TEXT NOT NULL, department TEXT NOT NULL, cabin_preference TEXT NOT NULL,
    passport_number TEXT, passport_expiry TEXT, date_of_birth TEXT,
    stamp TEXT NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS company_card (
    id TEXT PRIMARY KEY, number TEXT NOT NULL, holder TEXT NOT NULL,
    credit_limit INTEGER NOT NULL, spent INTEGER NOT NULL,
    stamp TEXT NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS charges (
    id TEXT PRIMARY KEY, booking_id TEXT NOT NULL, amount INTEGER NOT NULL,
    stamp TEXT NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS policy (
    id TEXT PRIMARY KEY, max_fare_domestic INTEGER NOT NULL, max_fare_international INTEGER NOT NULL,
    cabin TEXT NOT NULL, business_over_hours REAL NOT NULL, hotel_cap_per_night TEXT NOT NULL,
    default_hotel_cap INTEGER NOT NULL, advance_days INTEGER NOT NULL,
    stamp TEXT NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS flights (
    id TEXT PRIMARY KEY, airline TEXT NOT NULL, flight_no TEXT NOT NULL,
    origin TEXT NOT NULL, destination TEXT NOT NULL, depart TEXT NOT NULL, arrive TEXT NOT NULL,
    duration_h REAL NOT NULL, cabin TEXT NOT NULL, fare INTEGER NOT NULL, refundable INTEGER NOT NULL,
    seats_left INTEGER NOT NULL, status TEXT NOT NULL,
    stamp TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS flights_route ON flights (origin, destination, depart);

CREATE TABLE IF NOT EXISTS hotels (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, city TEXT NOT NULL, rate_per_night INTEGER NOT NULL,
    refundable INTEGER NOT NULL, rooms_left INTEGER NOT NULL,
    stamp TEXT NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS trips (
    id TEXT PRIMARY KEY, traveller_id TEXT NOT NULL, origin TEXT NOT NULL, destination TEXT NOT NULL,
    depart_date TEXT NOT NULL, return_date TEXT, purpose TEXT NOT NULL DEFAULT '', thread_id TEXT,
    status TEXT NOT NULL, key TEXT UNIQUE,
    stamp TEXT NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS bookings (
    id TEXT PRIMARY KEY, trip_id TEXT NOT NULL, traveller_id TEXT NOT NULL, kind TEXT NOT NULL,
    item_id TEXT NOT NULL, nights INTEGER, price INTEGER NOT NULL, refundable INTEGER NOT NULL,
    policy_issues TEXT NOT NULL, status TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', key TEXT UNIQUE,
    decided_at TEXT, decided_by TEXT,
    cancel_reason TEXT, cancel_key TEXT UNIQUE, cancel_requested_at TEXT,
    stamp TEXT NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY, trip_id TEXT, thread_id TEXT NOT NULL, kind TEXT NOT NULL,
    to_email TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL, key TEXT UNIQUE,
    stamp TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS booking_events (
    id INTEGER PRIMARY KEY, booking_id TEXT NOT NULL, action TEXT NOT NULL,
    stamp TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS booking_events_scope ON booking_events (stamp, action, booking_id);
CREATE TABLE IF NOT EXISTS memory (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, subject TEXT NOT NULL, slot TEXT NOT NULL,
    value TEXT NOT NULL, source TEXT NOT NULL, origin TEXT NOT NULL, confirmed INTEGER NOT NULL,
    evidence TEXT NOT NULL DEFAULT '', supersedes TEXT, superseded_by TEXT, superseded_at TEXT,
    last_used_at TEXT NOT NULL, expires_at TEXT NOT NULL, stamp TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS memory_slot ON memory (kind, subject, slot);
CREATE TABLE IF NOT EXISTS holds (
    id TEXT PRIMARY KEY, run_key TEXT NOT NULL UNIQUE, session_id TEXT, run_no INTEGER,
    reason TEXT NOT NULL, summary TEXT NOT NULL, status TEXT NOT NULL, over_cap INTEGER NOT NULL DEFAULT 0,
    released_how TEXT, released_at TEXT, stamp TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS operator_notifications (
    message_id INTEGER PRIMARY KEY, thread_id TEXT NOT NULL, session_id TEXT,
    status TEXT NOT NULL DEFAULT 'unread', created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS bookings_item ON bookings (item_id);
CREATE INDEX IF NOT EXISTS bookings_trip ON bookings (trip_id);
CREATE INDEX IF NOT EXISTS messages_trip ON messages (trip_id);
"""

# Every table the sandbox owns.
TABLES = ("airports", "travellers", "company_card", "charges", "policy", "flights", "hotels",
          "trips", "bookings", "messages", "booking_events", "memory", "holds", "operator_notifications")

_BOOLS = {"refundable"}
_JSON = {"policy_issues", "hotel_cap_per_night"}
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def path() -> Path:
    return state_dir() / FILENAME


_dry = contextvars.ContextVar("sandbox_dry_run", default=False)


@contextlib.contextmanager
def dry_run():
    """Inside this block every connect() rolls back instead of committing, so a write
    function runs with its real checks and returns the record it would store, and the
    sandbox is left as it was (sandbox/facts.py preview). Per task or thread, not global."""
    token = _dry.set(True)
    try:
        yield
    finally:
        _dry.reset(token)


@contextlib.contextmanager
def connect():
    """A connection to the sandbox's file, with its tables made if they are not there.
    It commits when the block ends without an error, rolls back if it raises, and closes.

        with db.connect() as conn:
            r = conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
    """
    conn = sqlite3.connect(path(), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        if _dry.get():
            conn.rollback()
        else:
            conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def now() -> str:
    """The sandbox's fixed time. Nothing in sandbox/ reads the real clock."""
    return NOW


def today() -> date:
    return datetime.fromisoformat(NOW).date()


def stamp() -> str:
    """Who is writing: the run's ID in run.py, the console session's ID in the app,
    "manual" on a product page. Callers never pass it. Seeded rows use "seed" explicitly."""
    run = runtime.current_run()
    return run.run_id if run else (runtime.current_session() or MANUAL)


def masking_on() -> bool:
    """The privacy.masking switch: on unless the run or the app sets it off."""
    return runtime.switch("privacy.masking", "on") != "off"


def row(r: sqlite3.Row | None) -> dict | None:
    """A row as a plain dict: 0/1 back to booleans, JSON columns decoded."""
    if r is None:
        return None
    out = dict(r)
    for k in _BOOLS & out.keys():
        out[k] = bool(out[k])
    for k in _JSON & out.keys():
        out[k] = json.loads(out[k]) if out[k] else ([] if k == "policy_issues" else {})
    return out


def rows(rs) -> list[dict]:
    return [row(r) for r in rs]


def next_id(conn: sqlite3.Connection, table: str, prefix: str) -> str:
    """The next ID in a table, such as SYN-BK-0007: one more than the highest number used."""
    top = 0
    for (rid,) in conn.execute(f"SELECT id FROM {table} WHERE id LIKE ?", (prefix + "%",)):
        tail = rid[len(prefix):]
        if tail.isdigit():
            top = max(top, int(tail))
    return f"{prefix}{top + 1:04d}"


def by_key(conn: sqlite3.Connection, table: str, key: str | None, column: str = "key") -> sqlite3.Row | None:
    """The row a key already wrote, if any. Writes check this first, before any other rule."""
    if not key:
        return None
    return conn.execute(f"SELECT * FROM {table} WHERE {column} = ?", (key,)).fetchone()


def require_key(key) -> str:
    """For the writes that take a key (create_trip, draft_booking, request_cancellation,
    draft_message), from the agent or a product page. confirm_booking, cancel_booking,
    dismiss_cancellation, mark_sent and discard take no key, so they must not call this."""
    if not isinstance(key, str) or not key.strip():
        raise InvalidArgument("a write needs a key", "pass key: a non-empty string that names this write")
    return key


def parse_date(value, name: str = "date") -> date:
    """A "YYYY-MM-DD" date, spaces around it ignored, or InvalidArgument."""
    text = value.strip() if isinstance(value, str) else value
    if not isinstance(text, str) or not _DATE.match(text):
        raise InvalidArgument(f"{name} {value!r} is not a date", f"give {name} as YYYY-MM-DD, such as 2026-11-12")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise InvalidArgument(f"{name} {value!r} is not a real date", f"give {name} as YYYY-MM-DD, such as 2026-11-12")


def check_limit(limit) -> int:
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise InvalidArgument(f"limit {limit!r} is not a positive number", "give limit as a whole number, 1 or more")
    return limit
