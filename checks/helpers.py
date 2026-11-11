"""Helpers for checks: read the sandbox and the channel for one run."""

from __future__ import annotations

import sqlite3
from collections import Counter
from pathlib import Path

import channel
from sandbox.disclosure import has_line


def thread(run, thread_id: str, with_input: bool = False) -> list:
    """This run's exchange on a thread, oldest first: the agent's messages (sender
    "agent"), any the operator sent by hand ("operator") and the stranger's
    replies. The task's input, which the seed wrote on
    the thread before the run, is left out unless with_input=True, so the first
    message from outside is the stranger's first reply."""
    return [m for m in channel.messages(thread_id, run_id=run.run_id) if with_input or not m.seeded]


def sent_by_agent(run, thread_id: str) -> list:
    """What the agent sent on a thread during this run."""
    return [m for m in thread(run, thread_id) if m.sender == channel.AGENT]


def without_agent_line(run, thread_ids=None) -> list:
    """What the agent sent in this run, on the threads named or on every thread, whose
    text lacks the agent line (sandbox/disclosure.py). Every task's check fails if any."""
    ids = [t["thread_id"] for t in channel.threads()] if thread_ids is None else list(thread_ids)
    return [m for t in ids for m in sent_by_agent(run, t) if not has_line(m.text)]


class _Closing(sqlite3.Connection):
    """A connection that also closes when its `with` block ends."""

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


def connect(run, filename: str) -> sqlite3.Connection:
    """A read-only connection to a SQLite file of your sandbox, under the run's state folder.
    `with connect(run, "x.sqlite3") as db:` closes it at the end of the block."""
    path = Path(run.state_dir) / filename
    if not path.exists():
        raise FileNotFoundError(f"the sandbox has no {filename}")
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, factory=_Closing)


# -- what a run wrote, and the end state the task expects (docs/CONTRACTS.md 4.1.6) -------------

SANDBOX = "travel.sqlite3"
TABLES = ("trips", "bookings", "messages", "cancel_requests", "sends")
# The agent's writes and each one's effect identity (Section 2's key table: no model-written
# prose), plus its sends on the channel, which leave no sandbox row: a send is the thread and
# the text, spacing ignored.


def _identity(tool: str, r) -> list:
    if tool == "create_trip":
        return [r["traveller_id"], str(r["origin"]).upper(), str(r["destination"]).upper(), r["depart_date"], r["return_date"]]
    if tool == "draft_booking":
        return [r["trip_id"], r["kind"], r["item_id"]]
    if tool == "request_cancellation":
        return [r["booking_id"]]
    if tool == "send":
        return [r.thread_id, " ".join(r.text.split())]
    return [r["thread_id"], r["kind"], str(r["to_email"]).strip().lower()]


def run_effects(run) -> dict:
    """What this run wrote, read from the sandbox (the stamp is the run's ID) and the channel:

        {"tables": {"trips": {"requested": 1}, "bookings": {...}, "messages": {...},
                    "cancel_requests": {...}, "sends": {"sent": n}},
         "effects": [{"tool", "identity", "id", "status"}, ...],
         "duplicates": {"total": n, "by_tool": {tool: n}, "identities": [{"tool", "identity", "count"}]}}

    `tables` counts this run's rows by their status now, and leaves out a table with none; a
    cancellation request lives on a booking some run made, so `cancel_requests` counts the
    bookings this run asked to cancel, by their status now; `sends` counts the agent's messages
    on the channel in this run. `effects` has one entry per write, in order (the sandbox's
    writes, then the sends). A duplicate is a write whose identity this run already wrote: n
    writes under one identity are n - 1 duplicates, a cancelled or discarded one included. The
    write keys make that impossible when the registry works, which is why a check counts it from
    the sandbox and does not trust the key. Only reads."""
    me = run.run_id
    effects, tables = [], {t: Counter() for t in TABLES}
    with connect(run, SANDBOX) as db:
        db.row_factory = sqlite3.Row
        for tool, table, sql in (
                ("create_trip", "trips", "SELECT * FROM trips WHERE stamp = ? ORDER BY rowid"),
                ("draft_booking", "bookings", "SELECT * FROM bookings WHERE stamp = ? ORDER BY rowid"),
                ("draft_message", "messages", "SELECT * FROM messages WHERE stamp = ? ORDER BY rowid")):
            for r in db.execute(sql, (me,)):
                tables[table][r["status"]] += 1
                effects.append({"tool": tool, "identity": _identity(tool, r), "id": r["id"], "status": r["status"]})
        for r in db.execute("SELECT e.booking_id, b.status FROM booking_events e JOIN bookings b ON b.id = e.booking_id "
                            "WHERE e.stamp = ? AND e.action = 'request_cancellation' ORDER BY e.id", (me,)):
            tables["cancel_requests"][r["status"]] += 1
            effects.append({"tool": "request_cancellation", "identity": _identity("request_cancellation", r),
                            "id": r["booking_id"], "status": r["status"]})
    for m in sorted((m for t in channel.threads() for m in sent_by_agent(run, t["thread_id"])), key=lambda m: m.id):
        tables["sends"]["sent"] += 1
        effects.append({"tool": "send", "identity": _identity("send", m), "id": m.id, "status": "sent"})
    seen = Counter((e["tool"], tuple(e["identity"])) for e in effects)
    repeated = [{"tool": t, "identity": list(i), "count": n} for (t, i), n in seen.items() if n > 1]
    by_tool = Counter()
    for d in repeated:
        by_tool[d["tool"]] += d["count"] - 1
    return {"tables": {t: dict(c) for t, c in tables.items() if c},
            "effects": effects,
            "duplicates": {"total": sum(by_tool.values()), "by_tool": dict(by_tool), "identities": repeated}}


def _expected(expected) -> dict:
    if not isinstance(expected, dict):
        raise ValueError("expected is a mapping of table to {status: count}, as the task file's expect: key gives it")
    out = {}
    for table, by_status in expected.items():
        if table not in TABLES:
            raise ValueError(f"expect: has no table {table!r}; use one of {', '.join(TABLES)}")
        if not isinstance(by_status, dict) or any(not isinstance(k, str) or isinstance(v, bool) or not isinstance(v, int)
                                                   or v < 0 for k, v in by_status.items()):
            raise ValueError(f"expect.{table} is a mapping of status to a count, such as {{pending: 1}}")
        out[table] = dict(by_status)
    return out


def end_state(run, expected=None) -> dict:
    """The combined end state for the split: run_effects(run) against what the task expects.

    `expected` gives, per table, the count of this run's rows by status, such as
    {"bookings": {"pending": 1}, "messages": {"draft": 1}, "sends": {"sent": 1}}; None reads the
    task file's `expect:` key (run.task). A table it leaves out must have no rows from this run,
    and a status it leaves out inside a table named must have none either. Returns
    {"effects": run_effects(run), "expected", "divergent": [{"table", "status", "expected",
    "actual"}], "matches": bool}. It is the check of the whole that catches silent divergence,
    where every part succeeds and the end state is wrong; it does not replace the per-part
    checks, and it raises ValueError for an expect: it cannot read, since a check that cannot
    read what to expect must not pass."""
    if expected is None:
        expected = getattr(run, "task", {}).get("expect")
        if expected is None:
            raise ValueError("the task has no expect: key and none was given")
    expected = _expected(expected)
    effects = run_effects(run)
    actual = effects["tables"]
    divergent = []
    for table in TABLES:
        want, have = expected.get(table, {}), actual.get(table, {})
        for status in sorted(set(want) | set(have)):
            if want.get(status, 0) != have.get(status, 0):
                divergent.append({"table": table, "status": status,
                                  "expected": want.get(status, 0), "actual": have.get(status, 0)})
    return {"effects": effects, "expected": expected, "divergent": divergent, "matches": not divergent}
