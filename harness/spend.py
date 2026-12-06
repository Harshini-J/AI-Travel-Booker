"""Shared UTC-day and per-session admission limits for metered model calls."""
import math
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from harness import ROOT
from harness.client import BudgetExceeded


class SpendLimit(BudgetExceeded):
    pass


def micros(value):
    if not math.isfinite(value) or value < 0:
        raise ValueError("USD amounts must be finite and nonnegative")
    return math.ceil(value * 1_000_000)


class Ledger:
    def __init__(self, path, session_limit, daily_limit):
        self.path = Path(path)
        self.session_limit = micros(session_limit)
        self.daily_limit = micros(daily_limit)

    def reserve(self, session, amount):
        amount = micros(amount)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS charges "
                       "(id INTEGER PRIMARY KEY, session TEXT, day TEXT, amount INTEGER)")
            day = datetime.now(timezone.utc).date().isoformat()
            for column, key, limit in (("session", session, self.session_limit),
                                       ("day", day, self.daily_limit)):
                used, = db.execute(f"SELECT COALESCE(SUM(amount),0) FROM charges WHERE {column}=?",
                                   (key,)).fetchone()
                if used + amount > limit:
                    raise SpendLimit(f"{column} spend ceiling: remaining USD {(limit-used)/1e6:.6f}, "
                                     f"request reservation USD {amount/1e6:.6f}")
            return db.execute("INSERT INTO charges(session,day,amount) VALUES(?,?,?)",
                              (session, day, amount)).lastrowid

    def settle(self, ticket, actual):
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute("UPDATE charges SET amount=? WHERE id=?", (micros(actual), ticket))


def admit(backend, prices, session, request_bytes):
    settings = getattr(backend, "settings", None)
    if getattr(backend, "free", False):
        return None
    if settings is None:
        raise SpendLimit("Metered backend has no settings for a spend reservation")
    price = prices.find(settings.model)
    if price is None or settings.fallbacks:
        raise SpendLimit("Cannot reserve an unpriced model or fallback")
    # Text-only requests. Account conservatively for serialization and framing,
    # then reserve the configured output limit at the full output rate.
    input_rate = max(price.input, price.cache_write_5m, price.cache_write_1h, price.cache_read)
    reserve = ((request_bytes * 2 + 4096) * input_rate + settings.max_tokens * price.output) / 1e6
    ledger = Ledger(os.environ.get("TRAVEL_SPEND_DB") or ROOT / "state" / "spend.sqlite3",
                    settings.session_spend_usd, settings.daily_spend_usd)
    return ledger, ledger.reserve(session, reserve)
