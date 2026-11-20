"""The work waiting, for the app's queue page, and the runs held by an escalation
(docs/CONTRACTS.md 4.1.4).

waiting() returns one dict per open item, each with `id`, `summary`, `status`, `since`
and `kind`: trips in requested, bookings in pending or cancel_requested, messages in
draft, and held runs (kind `held_run`, with `session_id`, `run_no`, `run_key`,
`reason` and `over_cap` too). `over_cap` is its own column, so a run held past the
cap is still marked so after it ends held: no packet was ever sent for it. The queue page adds the threads that wait for an outside reply and
anything waiting for approval, so those are left out here.

Held runs live in the `holds` table so that this module never imports agent/ and the
harness stays unchanged. B's escalation calls hold() when it holds a run and release()
when the run resumes or is cancelled. B's checkpoint is authoritative about the run; a
hold only makes it visible here. hold() and release() are never agent tools.

A hold's status:
    held            waiting for the operator, with a packet on the console
    held_over_cap   held past the day's escalation cap: no packet, waits here until opened
    ended_held      the run ended still held (the timeout passed with no answer): never
                    approved, still waiting here, and an answer in a later session resumes it
    released        resumed or cancelled: no longer waiting
"""

from __future__ import annotations

from sandbox import db
from sandbox.errors import InvalidArgument, NotFound

RELEASES = ("resumed", "cancelled", "ended_held")
OPEN = ("held", "held_over_cap", "ended_held")


def _text(value, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidArgument(f"{name} must be a non-empty string", f"give {name} as text")
    return " ".join(value.split())


def _get(conn, run_key: str):
    return conn.execute("SELECT * FROM holds WHERE run_key = ?", (run_key,)).fetchone()


def hold(session_id, run_no, run_key, reason, summary, over_cap: bool = False) -> dict:
    """Hold a run in the queue. Idempotent on run_key: a second call for the same run
    updates its row (reason, summary, cap) and holds it again if it had been released,
    so a run escalated twice is one row. Returns the hold."""
    run_key, reason, summary = _text(run_key, "run_key"), _text(reason, "reason"), _text(summary, "summary")
    if session_id is not None:
        session_id = _text(session_id, "session_id")
    if run_no is not None and (not isinstance(run_no, int) or isinstance(run_no, bool) or run_no < 1):
        raise InvalidArgument(f"run_no {run_no!r} is not a run number", "give run_no as 1 or more, or None")
    if not isinstance(over_cap, bool):
        raise InvalidArgument(f"over_cap {over_cap!r} is not true or false", "give over_cap as a bool")
    status = "held_over_cap" if over_cap else "held"
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if _get(conn, run_key) is None:
            conn.execute("INSERT INTO holds (id, run_key, session_id, run_no, reason, summary, status, over_cap, "
                         "stamp, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (db.next_id(conn, "holds", "SYN-HOLD-"), run_key, session_id, run_no, reason, summary,
                          status, int(over_cap), db.stamp(), db.now()))
        else:
            conn.execute("UPDATE holds SET session_id = ?, run_no = ?, reason = ?, summary = ?, status = ?, "
                         "over_cap = ?, released_how = NULL, released_at = NULL WHERE run_key = ?",
                         (session_id, run_no, reason, summary, status, int(over_cap), run_key))
        return db.row(_get(conn, run_key))


def release(run_key, how) -> dict:
    """Record how a held run left its hold: `resumed` or `cancelled` take it off the queue;
    `ended_held` keeps it waiting, marked so (the run ended with no answer, never
    approved). Idempotent: once resumed or cancelled, a later release changes nothing and
    returns the hold as it is. NotFound if the run was never held."""
    run_key = _text(run_key, "run_key")
    if how not in RELEASES:
        raise InvalidArgument(f"{how!r} is not a way to release a hold", f"use one of {', '.join(RELEASES)}")
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        found = _get(conn, run_key)
        if found is None:
            raise NotFound(f"no hold for run {run_key!r}", "hold() the run before releasing it")
        if found["status"] != "released":
            status = "ended_held" if how == "ended_held" else "released"
            conn.execute("UPDATE holds SET status = ?, released_how = ?, released_at = ? WHERE run_key = ?",
                         (status, how, db.now(), run_key))
        return db.row(_get(conn, run_key))


def held(run_key) -> dict | None:
    """The hold for a run, or None. Only reads."""
    with db.connect() as conn:
        return db.row(_get(conn, _text(run_key, "run_key")))


def waiting() -> list[dict]:
    with db.connect() as conn:
        items = [{"id": r["id"], "summary": f"{r['name']}: {r['origin']} to {r['destination']}, "
                                            f"{r['depart_date']}" + (f" to {r['return_date']}" if r["return_date"] else ""),
                  "status": "requested", "since": r["created_at"], "kind": "trip"}
                 for r in conn.execute("SELECT t.*, v.name FROM trips t JOIN travellers v ON v.id = t.traveller_id "
                                       "WHERE t.status = 'requested' ORDER BY t.rowid")]
        items += [{"id": r["id"], "summary": f"{r['name']}: {r['kind']} {r['item_id']}, {r['price']} USD"
                                             + (" (outside the policy)" if r["policy_issues"] not in ("[]", "") else ""),
                   "status": r["status"], "since": r["cancel_requested_at"] or r["created_at"], "kind": "booking"}
                  for r in conn.execute("SELECT b.*, v.name FROM bookings b JOIN travellers v ON v.id = b.traveller_id "
                                        "WHERE b.status IN ('pending', 'cancel_requested') ORDER BY b.rowid")]
        items += [{"id": r["id"], "summary": f"{r['kind']} to {r['to_email']}", "status": "draft",
                   "since": r["created_at"], "kind": "message"}
                  for r in conn.execute("SELECT * FROM messages WHERE status = 'draft' ORDER BY rowid")]
        items += [{"id": r["id"], "summary": r["summary"], "status": r["status"], "since": r["created_at"],
                   "kind": "held_run", "session_id": r["session_id"], "run_no": r["run_no"],
                   "run_key": r["run_key"], "reason": r["reason"], "over_cap": bool(r["over_cap"])}
                  for r in conn.execute("SELECT * FROM holds WHERE status IN (?, ?, ?) ORDER BY rowid", OPEN)]
    from sandbox import notifications
    items += [{"id": "outside-" + str(n["message_id"]), "kind": "outside_message",
               "summary": "An outside message needs operator review; no new work was started.",
               "status": "unread", "since": n["created_at"], "thread_id": n["thread_id"],
               "message_id": n["message_id"]} for n in notifications.unread()]
    return items
