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


def _approved_recovery(name, args, action_class, policy_digest):
    """Reuse authority only for the same already-journaled effect and live run.

    Re-previewing a committed cancellation is invalid (it is already flagged).
    Stop/revocation, changed limits, policy, arguments or run still invalidate it.
    """
    from agent.registry import effect_key
    scope = replay.scope()
    if scope is None:
        return False
    call = Store().call(scope, effect_key(name, args, scope))
    if not call or call["status"] not in {"pending", "uncertain", "completed"}:
        return False
    if _stable(call["arguments"]) != _stable(args):
        return False
    execution = replay.current()
    run_key = execution.state["run_key"] if execution else scope
    limits = control.read()["limits"]
    with Store().connect() as conn:
        _initialize(conn)
        rows = conn.execute("SELECT body FROM approval_items WHERE scope=? AND status='approved'", (scope,)).fetchall()
    for row in rows:
        body = json.loads(row["body"])
        if (body["tool"] == name and _stable(body["arguments"]) == _stable(args)
                and body["class"] == action_class and body["policy_digest"] == policy_digest
                and body["run_key"] == run_key and body["operator_limits"] == limits
                and body["session_id"] == (runtime.current_session() or scope)
                and body["switch_setting"] == "action"):
            return True
    return False


def require(name, args, action_class, policy_digest):
    if _approved_recovery(name, args, action_class, policy_digest):
        return True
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
            if control.read(row["scope"])["status"] == "running"]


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
    return {**body, "storage_scope": row["scope"]}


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


def plan_item(plan_hash, actions, use_case, run_time_gated=0):
    """One item for approving a plan once: every gated action it lists, with what each does. Decided like any
    item (`decide`), so it is logged with its switch setting, "plan"."""
    from policy import hook
    _, policy_digest = hook.load()
    execution = replay.current()
    session = runtime.current_session() or replay.scope()
    run_id = replay.scope()
    shown, computed = [], []
    for action in actions:
        preview = facts.preview(action["tool"], action["arguments"])
        shown.append({"step": action["step"], "tool": action["tool"], "class": action["class"],
                      "effect": preview["effect"], "record": preview["record"]})
        for fact in facts.screen_facts(action["tool"], action["arguments"], run_id):
            computed.append({**fact, "label": f"Step {action['step']}: {fact['label']}"})
    computed.insert(0, {"label": "Gated actions this plan lists", "value": str(len(actions)), "computed": True})
    computed.insert(1, {"label": "Gated steps that ask when they run instead (content known only then)",
                        "value": str(run_time_gated), "computed": True})
    computed.insert(2, {"label": "Plan", "value": plan_hash, "computed": True})
    body = {"tool": "plan_review", "arguments": {"plan_hash": plan_hash, "use_case": use_case,
                                                 "actions": [{k: a[k] for k in ("step", "tool", "arguments")} for a in actions]},
            "class": "plan_review",
            "preview": {"tool": "plan_review",
                        "effect": (f"approves the {len(actions)} gated action(s) this plan lists; each runs without asking. "
                                   "An action the plan does not list, or any revision of the plan, asks again"),
                        "record": {"actions": shown}},
            "facts": computed,
            "checks": {"schema": "passed", "prohibitions": "passed"},
            "rationale": "Generated rationale: none supplied; review the computed facts.",
            "session_id": session, "run_key": execution.state["run_key"] if execution else run_id,
            "policy_digest": policy_digest, "operator_limits": control.read()["limits"], "switch_setting": "plan"}
    ident = "approval-plan-" + hashlib.sha256(json.dumps(_stable(body), sort_keys=True).encode()).hexdigest()[:20]
    with Store().connect() as conn:
        _initialize(conn)
        conn.execute("INSERT OR IGNORE INTO approval_items VALUES (?,?,?,?, 'pending',?)",
                     (ident, replay.scope(), session, json.dumps(body), time.time()))
        row = conn.execute("SELECT status FROM approval_items WHERE id=?", (ident,)).fetchone()
    return ident, row["status"]


def plan_authorized(ident, plan_hash):
    """Check durable authority, not just a cached checkpoint, before a listed action."""
    from policy import hook
    execution = replay.current()
    if not execution or not ident:
        return False
    controls = control.read()
    if controls["status"] != "running":
        return False
    _, policy_digest = hook.load()
    with Store().connect() as conn:
        _initialize(conn)
        row = conn.execute("SELECT * FROM approval_items WHERE id=?", (ident,)).fetchone()
    if row is None or row["status"] != "approved" or row["scope"] != replay.scope():
        return False
    body = json.loads(row["body"])
    return (body.get("tool") == "plan_review"
            and body.get("session_id") == (runtime.current_session() or replay.scope())
            and body.get("run_key") == execution.state["run_key"]
            and body.get("arguments", {}).get("plan_hash") == plan_hash
            and body.get("policy_digest") == policy_digest
            and body.get("operator_limits") == controls["limits"]
            and runtime.switch("approval." + body["arguments"]["use_case"], default="per_action") == "plan")
