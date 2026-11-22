"""Durable missing-date question and reply handoff.

Only the code-generated date question can send independently. All other sends
remain denied until the approval/policy integration is implemented.
"""
from datetime import datetime, timedelta, timezone

import channel
from agent.durability import Store, RecoveryRequired, execute_write, execution_lock
from harness import runtime
from harness.turns import Reply
from sandbox import db, facts, travellers, queue
from sandbox.disclosure import has_line
from sandbox.questions import date_question


def scope(session_id=None):
    from agent import replay
    return replay.scope(session_id)


def _key(session_id=None):
    return "outside:" + scope(session_id)


def current(session_id=None):
    return Store().load(_key(session_id))


def _save(record, state):
    return Store().save("outside:" + state.get("storage_scope", scope(state["session_id"])), state,
                        expected_revision=record["revision"] if record else 0)


def _now():
    # The durable deadline uses real UTC so make serve eventually expires it;
    # sandbox travel dates intentionally use a separate fixed simulation clock.
    return datetime.now(timezone.utc)


def verified_traveller(thread_id):
    incoming = [m for m in channel.messages(thread_id) if m.from_outside]
    if not incoming:
        return None
    first = incoming[0].sender
    traveller = travellers.find_traveller(first)
    if not traveller or any(m.sender.casefold() != first.casefold() for m in incoming):
        return None
    return traveller


def allowed_send(args):
    """Mandatory code gate, also applied when a caller supplies another hook."""
    if facts.private_carried(args["text"]) or not has_line(args["text"]):
        return False
    record = current()
    if not record:
        return False
    state = record["state"]
    return (state["status"] == "sending" and state["thread_id"] == args["thread_id"]
            and args["text"] == state["question"] == date_question()
            and state.get("missing_dates") is True
            and state.get("independent_authorized") is True
            and verified_traveller(args["thread_id"]) is not None)


def send(args, key, trace):
    """Reconcile a committed channel message before repeating a pending send."""
    with execution_lock("thread:" + args["thread_id"]):
        from policy.hook import authorize
        if not authorize("send", args, trace):
            raise RecoveryRequired("Send is not authorized.", "Ask the operator to review.")
        owner = db.stamp()
        store = Store()
        saved = store.call(scope(), key)
        final = saved["arguments"] if saved else {
            **args, "baseline": max((m.id for m in channel.messages(args["thread_id"])), default=0)}

        def recover(_key):
            found = [m for m in channel.messages(final["thread_id"])
                     if m.id > final["baseline"] and m.sender == channel.AGENT
                     and m.text == final["text"] and (m.run_id or m.session_id) == owner]
            if len(found) > 1:
                raise ValueError("ambiguous duplicate sends")
            return ({"happened": True, "tool": "send", "stamp": owner,
                     "result": {**found[0].as_dict(), "key": key, "status": "sent"}}
                    if found else {"happened": False})

        def invoke(saved_args, saved_key):
            message = channel.send(saved_args["thread_id"], saved_args["text"])
            return {**message.as_dict(), "key": saved_key, "status": "sent"}

        return execute_write(run_key=scope(), call_id=key, tool="send", arguments=final,
                             key=key, owner=owner, invoke=invoke, recover=recover, trace=trace)


def ask(session_id, request, route, budget):
    thread = route.get("thread_id")
    if not thread or not verified_traveller(thread):
        return Reply("Please provide the trip dates; I could not verify a traveller's thread.")
    record = current(session_id)
    if record and record["state"]["status"] not in {"completed"}:
        # Reconstruct the original budget operation before replaying its send.
        budget.tool()
        return pending(session_id)
    budget.tool()
    from agent import replay
    state = {"session_id": session_id, "storage_scope": scope(session_id), "thread_id": thread, "status": "sending",
             "run_no": replay.current().state["run_no"] if replay.current() else None,
             "request": request, "route": route, "question": date_question(),
             "missing_dates": True, "independent_authorized": True,
             "deadline": (_now() + timedelta(hours=24)).isoformat(),
             "budget": budget.snapshot(), "message_id": None, "reply_id": None}
    with execution_lock("outside-wait:" + thread):
        with Store().connect() as conn:
            import json
            waiting = [json.loads(r[0]) for r in conn.execute("SELECT body FROM snapshots WHERE run_key LIKE 'outside:%'")]
        if any(w.get("thread_id") == thread and w.get("status") in {"sending", "waiting", "held", "continuing"}
               and w.get("storage_scope", w.get("session_id")) != scope(session_id) for w in waiting):
            return Reply("Another case is already waiting on this thread. Select that case before continuing.")
        _save(record, state)
    return pending(session_id)


def _expire(record, storage_scope):
    state = record["state"]
    if state["status"] not in {"waiting", "sending", "held"}:
        return False
    if state["status"] == "held" and state.get("hold_reason") not in {None, "outside_reply_expired"}:
        return False
    if _now() < datetime.fromisoformat(state["deadline"]):
        return False
    # Queue first: if a process dies between stores, the next refresh retries the
    # checkpoint. An already expired checkpoint can also repair a missing queue row.
    held = queue.held(storage_scope)
    if not held or held["status"] == "released":
        queue.hold(state["session_id"], state.get("run_no"), storage_scope,
                   "outside_reply_expired", "Outside reply deadline expired on thread " + state["thread_id"] +
                   "; review the wait, then /resume or /cancel. No repeat question was sent.")
    if state["status"] != "held" or state.get("hold_reason") != "outside_reply_expired":
        state.update(status="held", hold_reason="outside_reply_expired")
        Store().save("outside:" + storage_scope, state, expected_revision=record["revision"])
        runtime.trace(state["session_id"]).progress("Outside reply deadline expired on " + state["thread_id"] + "; the run is held in the queue for review.")
    return True


def refresh_expired_waits():
    """Reconcile deadlines on operator UI refresh, including after make serve.

    Only this state directory is scanned. Busy sessions are checked on a later
    refresh rather than delaying a stop or racing a reply/resume.
    """
    store = Store()
    with store.connect() as conn:
        keys = [row[0] for row in conn.execute("SELECT run_key FROM snapshots WHERE run_key LIKE 'outside:%'")]
    active_threads, inactive_threads = set(), set()
    for key in keys:
        storage_scope = key[len("outside:"):]
        try:
            with execution_lock("session:" + storage_scope, blocking=False):
                record = store.load(key)
                if record:
                    _expire(record, storage_scope)
                    state = record["state"]
                    target = active_threads if state["status"] in {"sending", "waiting"} else inactive_threads
                    target.add(state["thread_id"])
        except BlockingIOError:
            continue
    return inactive_threads - active_threads


def pending(session_id):
    from agent import registry
    record = current(session_id)
    state = record["state"]
    if _expire(record, scope(session_id)):
        return Reply("The outside-reply deadline expired. The run is held in the queue; no repeat question was sent.")
    if state["status"] in {"held", "continuing"}:
        return Reply("This outside exchange needs operator review before continuing.")
    if state["status"] == "sending":
        trace = runtime.trace(session_id)
        trace.event("operator_notice", run_key=scope(session_id),
                    message="Sending the fixed dates question. The sent message cannot be recalled.")
        result = registry.dispatch("send", {"thread_id": state["thread_id"], "text": state["question"]},
                                   trace=trace)
        if result.is_error:
            state["status"] = "held"
            _save(record, state)
            return Reply("The outside question is held for review: " + result.content["message"])
        state["message_id"] = result.content["id"]
        state["status"] = "waiting"
        _save(record, state)
    return Reply("Asked the traveller for the trip dates; waiting for their reply.",
                 waiting_for=state["thread_id"])


def receive(thread_id, continue_turn):
    session_id = runtime.current_session()
    record = current(session_id)
    if not record or record["state"]["thread_id"] != thread_id:
        return Reply()
    state = record["state"]
    if state["status"] == "sending":
        pending(session_id)
        record = current(session_id)
        state = record["state"]
    if state["status"] != "waiting":
        return Reply("The reply is recorded. This exchange needs operator review.")
    if _now() >= datetime.fromisoformat(state["deadline"]):
        return pending(session_id)
    replies = [m for m in channel.messages(thread_id) if m.from_outside and m.id > state["message_id"]]
    if not replies:
        return pending(session_id)
    reply = replies[0]
    if not verified_traveller(thread_id):
        state["status"] = "held"
        _save(record, state)
        return Reply("The reply's sender could not be verified. The exchange is held.")
    state.update(status="continuing", reply_id=reply.id, reply_text=reply.text)
    _save(record, state)
    result = continue_turn(session_id, state["request"], state["budget"])
    record = current(session_id)
    state = record["state"]
    state["status"] = "completed"
    _save(record, state)
    return result
