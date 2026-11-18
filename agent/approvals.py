"""Persistent immutable approval proposals and operator decision records."""
import hashlib
import json
import time
from copy import deepcopy

from agent.durability import Store
from agent import control, replay
from harness import runtime
from sandbox import facts


def _initialize(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS approval_items (id TEXT PRIMARY KEY, scope TEXT NOT NULL, session_id TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL, created REAL NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS approval_decisions (id INTEGER PRIMARY KEY AUTOINCREMENT, approval_id TEXT NOT NULL, body TEXT NOT NULL)")


def _stable(value):
    if isinstance(value, dict):
        return {k: _stable(v) for k,v in value.items() if k not in {"key", "cancel_key"}}
    if isinstance(value, list):
        return [_stable(v) for v in value]
    return value


def proposal(name, args, action_class, policy_digest):
    execution = replay.current()
    session = runtime.current_session() or replay.scope()
    preview = facts.preview(name, args)
    computed = facts.screen_facts(name, args, replay.scope())
    body = {"tool": name, "arguments": deepcopy(args), "class": action_class,
            "preview": preview, "facts": computed,
            "checks": {"schema": "passed", "prohibitions": "passed"},
            "rationale": "Generated rationale: none supplied; review the computed facts.",
            "session_id": session, "run_key": execution.state["run_key"] if execution else replay.scope(),
            "policy_digest": policy_digest, "operator_limits": control.read()["limits"],
            "switch_setting": "action"}
    digest = hashlib.sha256(json.dumps(_stable(body), sort_keys=True).encode()).hexdigest()
    ident = "approval-" + digest[:24]
    with Store().connect() as conn:
        _initialize(conn)
        conn.execute("INSERT OR IGNORE INTO approval_items VALUES (?,?,?,?, 'pending',?)",
                     (ident, replay.scope(), session, json.dumps(body), time.time()))
        row = conn.execute("SELECT status FROM approval_items WHERE id=?", (ident,)).fetchone()
    return ident, row["status"]


def require(name, args, action_class, policy_digest):
    ident, status = proposal(name, args, action_class, policy_digest)
    if status == "approved":
        return True
    if status == "denied":
        return False
    raise replay.Paused("Approval required: " + ident)


def pending():
    with Store().connect() as conn:
        _initialize(conn)
        rows = conn.execute("SELECT * FROM approval_items WHERE status='pending' ORDER BY created,id").fetchall()
    return [{"id": row["id"], **json.loads(row["body"])} for row in rows
            if control.read(row["session_id"])["status"] == "running"]


def decide(ident, approved, note=""):
    with Store().connect() as conn:
        _initialize(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM approval_items WHERE id=?", (ident,)).fetchone()
        if row is None:
            raise ValueError("unknown approval")
        if row["status"] != "pending":
            raise ValueError("this approval has already been decided or withdrawn")
        body = json.loads(row["body"])
        # Read controls using this transaction: avoid waiting on our own writer.
        flag = conn.execute("SELECT status FROM operator_control WHERE scope=?", (row["scope"],)).fetchone()
        if flag and flag["status"] != "running":
            raise ValueError("the run is stopped; this approval cannot authorize a write")
        decision = "approved" if approved else "denied"
        conn.execute("UPDATE approval_items SET status=? WHERE id=?", (decision, ident))
        logged = {"approval_id": ident, "class": body["class"], "facts_shown": body["facts"],
                  "decision": decision, "who": "operator", "seconds": time.time()-row["created"],
                  "seconds_kind": "elapsed_queue_time_not_active_reading",
                  "switch_setting": body["switch_setting"], "run_key": body["run_key"], "note": note}
        conn.execute("INSERT INTO approval_decisions(approval_id,body) VALUES (?,?)", (ident, json.dumps(logged)))
    runtime.trace(row["session_id"]).event("approval_decision", **logged)
    return body


def withdraw(session):
    with Store().connect() as conn:
        _initialize(conn)
        conn.execute("UPDATE approval_items SET status='withdrawn' WHERE scope=? AND status IN ('pending','approved')",
                     (replay.scope(session),))


def reopen(session):
    with Store().connect() as conn:
        _initialize(conn)
        conn.execute("UPDATE approval_items SET status='pending',created=? WHERE scope=? AND status='withdrawn'",
                     (time.time(),replay.scope(session)))


def decision_log():
    with Store().connect() as conn:
        _initialize(conn)
        return [json.loads(r[0]) for r in conn.execute("SELECT body FROM approval_decisions ORDER BY id")]
