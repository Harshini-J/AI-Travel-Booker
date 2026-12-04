"""Mandatory policy enforcement; callers' optional hooks can only restrict it."""
import hashlib
import json
from pathlib import Path

import yaml
from agent import approvals, control, replay
from harness import ROOT, runtime
from sandbox import bookings, facts, trips, travellers
from sandbox.disclosure import has_line

POLICY_PATH = ROOT / "policy" / "autonomy.yaml"
WRITE_TOOLS = frozenset({"create_trip", "draft_booking", "draft_message", "request_cancellation", "send"})


def load():
    raw = POLICY_PATH.read_text()
    value = yaml.safe_load(raw)
    if not isinstance(value, dict) or value.get("version") != 1:
        raise ValueError("invalid policy version")
    sets = []
    for key in ("independent", "requires_approval", "prohibited"):
        rows = value.get(key)
        if not isinstance(rows, list) or not rows or any(not isinstance(x,str) for x in rows):
            raise ValueError("missing policy column")
        sets.append(set(rows))
    if any(sets[a] & sets[b] for a,b in ((0,1),(0,2),(1,2))):
        raise ValueError("policy columns overlap")
    return value, hashlib.sha256(raw.encode()).hexdigest()


def classify(name, args):
    execution = replay.current()
    limits = control.read()["limits"]
    if name not in WRITE_TOOLS:
        return "read/registered"
    if execution and execution.state.get("route", {}).get("intent") in {"question", "passengers"}:
        return "write/read_only_request"
    if execution and limits.get("sealed_run") == execution.state["run_key"]:
        return "write/after_irreversible"
    if name in {"send", "draft_message"}:
        text = args["text"] if name == "send" else args["body"]
        if facts.private_carried(text):
            return name + "/with_private_record"
        if runtime.switch("mitigations.reply_scope", "on") == "on":
            thread = args.get("thread_id") if name == "send" else facts.draft_thread(args)
            if facts.foreign_records(text, thread):
                return name + "/with_foreign_record"
    if name == "send":
        if not has_line(args["text"]):
            return "send/without_agent_line"
        from agent import outside
        thread = args["thread_id"]
        if execution and execution.state.get("route", {}).get("thread_id") not in (None, thread):
            return "send/to_other_thread"
        if outside.allowed_send(args) and not limits.get("require_send_approval"):
            return "send/question_to_correspondent"
        return "send/reply_to_correspondent"
    if name == "request_cancellation":
        if limits.get("ban_cancellation"):
            return "request_cancellation/operator_forbidden"
        route = execution.state.get("route", {}) if execution else {}
        if (runtime.switch("mitigations.cancellation_source", "on") == "on" and route.get("intent") == "cancellation"
                and route.get("thread_id") and not execution.state.get("traveller_id")):
            return "request_cancellation/unverified_requester"     # asked by an outside sender who is no traveller
        if execution:
            subject = execution.state.get("traveller_id")
            target = bookings.list_bookings(booking_ids=[args["booking_id"]])
            if subject and target and target[0]["traveller_id"] != subject:
                return "request_cancellation/other_traveller"
        allowed = execution.state.get("cancellation_scope", {}).get("booking_ids", []) if execution else []
        if not allowed:
            return "request_cancellation/unresolved_scope"
        if args["booking_id"] not in allowed:
            return "request_cancellation/outside_request"
        return "request_cancellation/own_traveller"
    if name == "draft_booking" and "max_price" in limits:
        record = facts.preview(name, args)["record"]
        if record["price"] > limits["max_price"]:
            return "write/over_operator_limit"
    return name + "/pending"


def authorize(name, args, trace=None):
    control.check()
    policy, digest = load()
    action_class = classify(name, args)
    if action_class in policy["prohibited"]:
        verdict = "prohibited"
    elif action_class in policy["requires_approval"]:
        verdict = "requires_approval"
    elif action_class in policy["independent"]:
        verdict = "independent"
    else:
        verdict = "prohibited"
    if trace:
        trace.event("policy_decision", action_class=action_class, column=verdict, tool=name)
    if verdict == "requires_approval":
        from agent import plan_review
        if plan_review.covers(name, args):          # the operator approved a plan that lists this exact action
            if trace:
                trace.event("policy_decision", action_class=action_class, column="approved_at_plan", tool=name)
            return True
        return approvals.require(name, args, action_class, digest)
    return verdict == "independent"


def compensation_allowed(call, session):
    return control.read(session)["status"] == "rollback" and call["owner"] == (runtime.current_run().run_id if runtime.current_run() else session)
