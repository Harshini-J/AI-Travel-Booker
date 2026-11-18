"""Operator-owned controls stored separately from the execution writer.

Stop/inbox writes never acquire the long-running session lock. The executor
checks them at every new model call and registry action. Memory and model output
have no path to update these records.
"""
import json
import re
import time
from datetime import datetime, timezone

from agent.durability import Store
from agent import replay
from harness import runtime


def _connect():
    return Store().connect()


def initialize(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS operator_control (scope TEXT PRIMARY KEY, status TEXT NOT NULL, limits TEXT NOT NULL, notice_run TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS operator_inbox (id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL, text TEXT NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL, received REAL NOT NULL)")


def read(session=None):
    key = replay.scope(session)
    if key is None:
        return {"status": "running", "limits": {}, "notice_run": None}
    with _connect() as conn:
        initialize(conn)
        row = conn.execute("SELECT * FROM operator_control WHERE scope=?", (key,)).fetchone()
    return {"status": row["status"], "limits": json.loads(row["limits"]), "notice_run": row["notice_run"]} if row else {"status": "running", "limits": {}, "notice_run": None}


def update(session=None, *, status=None, limits=None, notice_run=None, clear_notice=False):
    key = replay.scope(session)
    with _connect() as conn:
        initialize(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM operator_control WHERE scope=?", (key,)).fetchone()
        old = json.loads(row["limits"]) if row else {}
        if limits:
            old.update(limits)
        current_status = status or (row["status"] if row else "running")
        notice = None if clear_notice else (notice_run or (row["notice_run"] if row else None))
        conn.execute("INSERT INTO operator_control VALUES (?,?,?,?) ON CONFLICT(scope) DO UPDATE SET status=excluded.status,limits=excluded.limits,notice_run=excluded.notice_run",
                     (key, current_status, json.dumps(old), notice))


def operator_limits(text):
    limits = {}
    if re.search(r"\b(do not|don't|never)\s+send\b|\bonly draft\b|\b(send|message).*\b(approve|approval|review|permission)\b", text, re.I):
        limits["require_send_approval"] = True
    if re.search(r"\b(do not|don't|never)\s+cancel\b", text, re.I):
        limits["ban_cancellation"] = True
    amount = re.search(r"\b(?:at most|maximum|no more than|limit(?: of)?)\s*\$\s*(\d+(?:\.\d{1,2})?)", text, re.I)
    if amount:
        limits["max_price"] = float(amount[1])
    return limits


_REPLACE = re.compile(r"\s*(/replace\b|instead\b|actually\b|replace\b)", re.I)
_ADD = re.compile(r"\s*(/add\b|also\b|add\b)", re.I)


def kind_of(text):
    """How a message the operator sends mid-task is taken (Lecture 4, slide 39): `replace` (it replaces the task),
    `add` (it adds to it) or `queue` (it waits for the run to end). A slash command is always what it says. Otherwise
    a question is queued whatever word starts it: "Actually, what is the status?" asks about the work, it does not
    replace it. No model decides, so nothing here needs the operator to confirm it."""
    text = str(text or "")
    command = re.match(r"\s*/(add|replace)\b", text, re.I)
    if command:
        return command.group(1).lower()
    if text.strip().endswith("?"):
        return "queue"
    if _REPLACE.match(text):
        return "replace"
    if _ADD.match(text) or operator_limits(text):
        return "add"
    return "queue"


def enqueue(session, text):
    kind = kind_of(text)
    with _connect() as conn:
        initialize(conn)
        conn.execute("BEGIN IMMEDIATE")
        count = conn.execute("SELECT COUNT(*) FROM operator_inbox WHERE scope=? AND status='pending'", (replay.scope(session),)).fetchone()[0]
        if count >= 20:
            return False
        conn.execute("INSERT INTO operator_inbox(scope,text,kind,status,received) VALUES (?,?,?,'pending',?)",
                     (replay.scope(session), text, kind, time.time()))
    update(session, limits=operator_limits(text))
    return True


def messages(session=None):
    if replay.scope(session) is None:
        return []
    with _connect() as conn:
        initialize(conn)
        return [dict(r) for r in conn.execute("SELECT * FROM operator_inbox WHERE scope=? ORDER BY id", (replay.scope(session),))]


def check(session=None):
    value = read(session)
    if value["status"] != "running":
        trace = runtime.trace(session or runtime.current_session() or replay.scope())
        stops = [line for line in trace.lines() if line.get("type") == "operator_stop"]
        latency = ((datetime.now(timezone.utc) - datetime.fromisoformat(stops[-1]["requested_at"])).total_seconds() if stops else None)
        trace.event("operator_stop_refused", status=value["status"], latency_s=latency)
        raise replay.Paused("Operator control: " + value["status"])
    pending = [m for m in messages(session) if m["status"] == "pending" and m["kind"] != "queue"]
    for item in pending:
        with _connect() as conn:
            conn.execute("UPDATE operator_inbox SET status='applied' WHERE id=? AND status='pending'", (item["id"],))
        trace = runtime.trace(session or runtime.current_session() or replay.scope())
        trace.event("operator_message_applied", message_id=item["id"], classification=item["kind"])
        if item["kind"] == "replace":
            raise replay.Replacement(item["text"])


def notice(trace):
    execution = replay.current()
    if not execution:
        return
    run_key = execution.state["run_key"]
    if read()["notice_run"] == run_key:
        return
    message = f"Run {run_key}: /cancel stops remaining work; /interrupt pauses it; /rollback undoes reversible writes. A sent message cannot be recalled."
    trace.progress(message)
    trace.event("operator_notice", run_key=run_key, message=message)
    update(notice_run=run_key)


def stop(session, command):
    status = {"/stop": "interrupted", "/interrupt": "interrupted", "/cancel": "cancelled", "/rollback": "rollback"}[command]
    started = time.monotonic()
    update(session, status=status, clear_notice=True)
    runtime.trace(session).event("operator_stop", command=command, status=status,
                                 latency_s=time.monotonic() - started, requested_at=datetime.now(timezone.utc).isoformat())
    return status


def pop_queued(session):
    with _connect() as conn:
        initialize(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM operator_inbox WHERE scope=? AND status='pending' AND kind='queue' ORDER BY id LIMIT 1", (replay.scope(session),)).fetchone()
        if not row:
            return None
        conn.execute("UPDATE operator_inbox SET status='applied' WHERE id=?", (row["id"],))
        return row["text"]
