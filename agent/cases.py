"""Persistent case selection within a console session; no model-owned controls.

A case keeps its own execution, journal, outside wait and controls. Console
history and the metered model client remain shared by the parent session.
Runner runs already have an isolated scope and bypass this console adapter.
"""
import contextlib
import contextvars
import json
from agent.durability import Store
from harness import runtime

_active = contextvars.ContextVar("console_case", default=None)


def scope(session=None):
    run = runtime.current_run()
    if run:
        return run.run_id
    active = _active.get()
    if active and (session is None or session == active["session_id"]):
        return active["scope"]
    return session or runtime.current_session()


@contextlib.contextmanager
def bind(case):
    token = _active.set(case)
    try:
        yield case
    finally:
        _active.reset(token)


def _init(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS console_cases (session_id TEXT NOT NULL, number INTEGER NOT NULL, scope TEXT UNIQUE NOT NULL, request TEXT NOT NULL, PRIMARY KEY(session_id,number))")
    conn.execute("CREATE TABLE IF NOT EXISTS console_case_selection (session_id TEXT PRIMARY KEY, number INTEGER NOT NULL)")


def choose(session, number=None, *, new=False, request=""):
    with Store().connect() as conn:
        _init(conn)
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute("SELECT * FROM console_cases WHERE session_id=? ORDER BY number", (session,)).fetchall()
        if not rows:
            # Keep a pre-upgrade execution/wait addressable without rewriting it.
            legacy = conn.execute("SELECT 1 FROM snapshots WHERE run_key IN (?,?)", ("execution:" + session, "outside:" + session)).fetchone()
            if legacy:
                conn.execute("INSERT INTO console_cases VALUES (?,1,?,?)", (session, session, "Saved case from earlier session"))
                rows = conn.execute("SELECT * FROM console_cases WHERE session_id=?", (session,)).fetchall()
        if new or (not rows and number is None):
            number = max((r["number"] for r in rows), default=0) + 1
            conn.execute("INSERT INTO console_cases VALUES (?,?,?,?)", (session, number, f"{session}:case:{number}", request[:300]))
        elif number is None:
            selected = conn.execute("SELECT number FROM console_case_selection WHERE session_id=?", (session,)).fetchone()
            number = selected[0] if selected else rows[-1]["number"]
        row = conn.execute("SELECT * FROM console_cases WHERE session_id=? AND number=?", (session, number)).fetchone()
        if row is None:
            raise ValueError("No such case in this console session.")
        conn.execute("INSERT INTO console_case_selection VALUES (?,?) ON CONFLICT(session_id) DO UPDATE SET number=excluded.number", (session, number))
        return dict(row)


def get(session, number):
    with Store().connect() as conn:
        _init(conn)
        row = conn.execute("SELECT * FROM console_cases WHERE session_id=? AND number=?", (session, number)).fetchone()
    if row is None:
        raise ValueError("No such case in this console session.")
    return dict(row)


def for_scope(session, storage_scope):
    with Store().connect() as conn:
        _init(conn)
        row = conn.execute("SELECT * FROM console_cases WHERE session_id=? AND scope=?", (session, storage_scope)).fetchone()
    if row:
        return dict(row)
    if storage_scope == session:
        return {"session_id": session, "scope": session, "number": 1, "request": "Saved case"}
    raise ValueError("The saved case does not belong to this session.")


def status(case):
    from agent import control
    with bind(case):
        controls = control.read()
        if controls["status"] != "running":
            return controls["status"]
        wait = Store().load("outside:" + case["scope"])
        if wait and wait["state"]["status"] != "completed":
            return wait["state"]["status"]
        execution = Store().load("execution:" + case["scope"])
        return execution["state"]["status"] if execution else "ready"


def listing(session):
    with Store().connect() as conn:
        _init(conn)
        rows = [dict(r) for r in conn.execute("SELECT * FROM console_cases WHERE session_id=? ORDER BY number", (session,))]
        selected = conn.execute("SELECT number FROM console_case_selection WHERE session_id=?", (session,)).fetchone()
    return [{**r, "status": status(r), "selected": bool(selected and r["number"] == selected[0])} for r in rows]


def for_reply(session, thread):
    with Store().connect() as conn:
        _init(conn)
        records = conn.execute("SELECT run_key,body FROM snapshots WHERE run_key LIKE 'outside:%'").fetchall()
    found = []
    for row in records:
        state = json.loads(row["body"])
        if state.get("session_id") == session and state.get("thread_id") == thread and state.get("status") in {"sending", "waiting"}:
            found.append(for_scope(session, row["run_key"][len("outside:"):]))
    if len(found) > 1:
        raise ValueError("More than one case is waiting on this thread; operator review required.")
    return found[0] if found else None
