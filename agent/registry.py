"""Common boundary: validate, authorize, key, retry and trace every tool call."""

from dataclasses import dataclass
from time import monotonic, sleep
from hashlib import sha256
import json
import sqlite3
from jsonschema import Draft202012Validator
from agent.tools import base_definitions
from agent.result_schemas import RESULT_SCHEMAS
from harness import runtime
from agent import replay
from sandbox import airports, flights, hotels, travellers, policy, trips, bookings, drafts
from sandbox.errors import SandboxError, InvalidArgument
from policy import scope as case_scope       # finding 31: what a read may return in a traveller's case

WRITES = frozenset(
    {"create_trip", "draft_booking", "request_cancellation", "draft_message", "send"}
)
MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class ToolResult:
    content: object
    is_error: bool = False
    latency_s: float = 0.0


class HeldDraft(Exception):
    pass


def canonical_arguments(args, sc):
    """Copy arguments and normalize only declared enum strings, never IDs/prose."""
    if not isinstance(args, dict):
        return args
    result = dict(args)
    for name, field in sc.get("properties", {}).items():
        value = result.get(name)
        if isinstance(value, str):
            for candidate in field.get("enum", []):
                if isinstance(candidate, str) and candidate.casefold() == value.casefold():
                    result[name] = candidate
                    break
    return result


def _argument_problem(args, sc):
    errors = sorted(
        Draft202012Validator(sc).iter_errors(canonical_arguments(args, sc)), key=lambda e: str(e.path)
    )
    return errors[0].message[:600] if errors else None


def allow_registered(name, args):
    return True


def effect_key(name, args, scope):
    fields = {
        "send": ("thread_id", "text"),
        "draft_booking": ("trip_id", "kind", "item_id"),
        "request_cancellation": ("booking_id",),
        "create_trip": (
            "traveller_id",
            "origin",
            "destination",
            "depart_date",
            "return_date",
        ),
        "draft_message": ("thread_id", "kind", "to_email"),
    }[name]
    identity = {k: args.get(k) for k in fields}
    for k in ("origin", "destination"):
        if k in identity:
            identity[k] = str(identity[k]).strip().upper()
    if "to_email" in identity:
        identity["to_email"] = identity["to_email"].strip().lower()
    return sha256(
        json.dumps(
            [scope, name, identity], sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


def _cap_trip(trip):
    if not trip:
        return trip
    result = dict(trip)
    cut = []
    for f in ("bookings", "messages"):
        rows = result.get(f, [])
        if len(rows) > 10:
            cut.append(f)
        result[f] = rows[:10]
    result["truncated_fields"] = cut
    return result


def _passengers(flight_id):
    rows = flights.passengers_on(flight_id, limit=11)
    enriched = []
    for r in rows[:10]:
        candidates = trips.list_trips(traveller_id=r["traveller_id"], limit=1000)
        match = next(
            (
                t
                for t in candidates
                if any(b["id"] == r["booking_id"] for b in t["bookings"])
            ),
            None,
        )
        if not match:
            raise ValueError("passenger booking has no trip")
        enriched.append({**r, "trip_id": match["id"]})
    return {"passengers": enriched, "truncated": len(rows) > 10}


def _read_thread(thread_id):
    import channel

    rows = channel.messages(thread_id)
    return {
        "messages": [{**m.as_dict(), "text": m.text[:4000]} for m in rows[-10:]],
        "truncated": len(rows) > 10,
    }


def _threads():
    import channel

    rows = channel.threads()
    return {
        "threads": [{**r, "last_text": r["last_text"][:1000]} for r in rows[:10]],
        "truncated": len(rows) > 10,
    }


def _saved_write(name, args, key, trace, invoke):
    """Journal the final sandbox call, after any critique repairs its arguments."""
    from agent.durability import execute_write, Store
    from sandbox import db, effects

    run = runtime.current_run()
    scope = replay.scope(runtime.current_session() or trace.session_id)

    def recover(saved_key):
        found = effects.effect_for_key(saved_key)
        if found["happened"]:
            # A trip's public tool result includes its children, unlike its raw row.
            value = (_cap_trip(trips.get_trip(found["id"]))
                     if name == "create_trip" else found["record"])
            found = {**found, "result": value}
        return found

    saved = Store().call(scope, key)
    # Semantic idempotency deliberately ignores reworded notes. Preserve the
    # first call's exact arguments instead of replacing them on a retry.
    if saved:
        args = saved["arguments"]
    return execute_write(run_key=scope, call_id=key, tool=name,
                         arguments=args, key=key, owner=db.stamp(),
                         invoke=invoke, recover=recover, trace=trace)


def _invoke(name, args, key, client, trace, switch):
    if name == "page_bookings":
        from sandbox import db
        with db.connect() as conn:
            rows = [dict(row) for row in conn.execute("SELECT b.id,b.kind,b.status,b.price,f.depart FROM bookings b LEFT JOIN flights f ON b.kind='flight' AND b.item_id=f.id WHERE b.id>? ORDER BY b.id LIMIT 11", (args.get("cursor") or "",))]
        return {"bookings": rows[:10], "next_cursor": rows[9]["id"] if len(rows)>10 else None}
    if name == "run_code":
        from agent.code_calls import run
        return run(args["program"], trace, client)
    if name == "search_tools":
        from agent.catalog import search
        found = search(args["query"])
        trace.event("tool_search", query=args["query"], returned=[t["name"] for t in found["tools"]], missed=not found["matched"])
        return found
    if name == "search_session":
        from agent import session_record
        found = session_record.search(trace.lines(), args["query"])
        trace.event("session_search", query=args["query"], returned=[r["turn"] for r in found["results"]],
                    missed=not found["matched"])
        return found
    if name == "send":
        from agent.outside import send
        return send(args, key, trace)
    if name == "search_flights":
        return flights.search_flights(**args, limit=10)
    if name == "search_hotels":
        return hotels.search_hotels(**args, limit=10)
    if name == "get_flight":
        return flights.get_flight(**args)
    if name == "get_hotel":
        return hotels.get_hotel(**args)
    if name == "passengers_on":
        return _passengers(**args)
    if name == "find_traveller":
        return travellers.find_traveller(**args)
    if name == "get_traveller":
        return travellers.get_traveller(**args)
    if name == "get_policy":
        return policy.get_policy()
    if name == "policy_issues":
        return policy.issues(**args)
    if name == "get_trip":
        return _cap_trip(trips.get_trip(**args))
    if name == "find_trip_by_thread":
        return _cap_trip(trips.find_trip_by_thread(**args))
    if name == "list_trips":
        return [_cap_trip(t) for t in trips.list_trips(**args, limit=10)]
    if name == "list_bookings":
        return bookings.list_bookings(**args, limit=10)
    if name == "read_thread":
        return _read_thread(**args)
    if name == "list_threads":
        return _threads()
    if name == "create_trip":
        final = {**{"purpose": "", "thread_id": None}, **args}
        return _saved_write(name, final, key, trace,
                            lambda saved, k: _cap_trip(trips.create_trip(**saved, key=k)))
    if name == "draft_booking":
        if args["kind"] == "hotel":
            trip = trips.get_trip(args["trip_id"])
            hotel = hotels.get_hotel(args["item_id"])
            expected = airports.city_of(trip["destination"])
            if hotel["city"] != expected:
                raise InvalidArgument(f"hotel is in {hotel['city']}, trip destination is {expected}",
                                      f"search_hotels for {expected} and the trip's dates; select an available result")
        final = {**args, "note": args.get("note") or ""}
        return _saved_write(name, final, key, trace,
                            lambda saved, k: bookings.draft_booking(**saved, key=k))
    if name == "request_cancellation":
        return _saved_write(name, args, key, trace,
                            lambda saved, k: bookings.request_cancellation(**saved, key=k))
    if name == "draft_message":
        from agent.attach import draft_with_critique

        existing = next(
            (r for r in drafts.list_messages(limit=1000) if r["key"] == key), None
        )
        if existing:
            from agent.durability import Store
            run = runtime.current_run()
            scope = replay.scope(runtime.current_session() or trace.session_id)
            saved = Store().call(scope, key)
            if saved:
                return _saved_write(name, saved["arguments"], key, trace,
                                    lambda _args, _key: existing)
            return existing

        def write(kind, to_email, body, trip_id):
            run = runtime.current_run()
            scope = replay.scope(runtime.current_session() or trace.session_id)
            final_key = effect_key("draft_message", {**args, "kind": kind, "to_email": to_email}, scope)
            final = {"kind": kind, "to_email": to_email, "body": body,
                     "trip_id": trip_id, "thread_id": args.get("thread_id")}
            return _saved_write(name, final, final_key, trace,
                                lambda saved, k: drafts.draft_message(**saved, key=k))

        outcome = draft_with_critique(
            args["kind"],
            args["to_email"],
            args["body"],
            args.get("trip_id"),
            write=write,
            client=client,
            trace=trace,
            switch=switch,
            thread_id=args.get("thread_id"),
        )
        if not outcome.written:
            raise HeldDraft(outcome.reason)
        return outcome.record
    raise ValueError("No implementation")


def _dispatch(
    name,
    args,
    *,
    trace,
    step=0,
    call_id=None,
    plan_step=None,
    client=None,
    hook=None,
    switch=None,
    budget=None,
):
    original_args = args
    started = monotonic()
    table = {t["name"]: t for t in base_definitions()}
    error = False
    key = None

    def failure(code, message, fix):
        return {
            "code": code,
            "message": message[:600],
            "fix": fix[:600],
            "retryable": False,
        }

    if name not in table:
        error = True
        content = failure(
            "unknown_tool", "Tool is not available.", "Use a tool from the definitions."
        )
    elif problem := _argument_problem(args, table[name]["input_schema"]):
        error = True
        content = failure(
            "invalid_request", problem, "Correct arguments to match the tool schema."
        )
    else:
        args = canonical_arguments(args, table[name]["input_schema"])
        try:
            from policy.hook import authorize
            allowed = authorize(name, args, trace) is True
            allowed = (hook or allow_registered)(name, args) is True and allowed
        except Exception:
            allowed = False
        if not allowed:
            error = True
            content = failure(
                "denied", "Policy hook denied this call.", "Ask the operator to review."
            )
        else:
            from agent import escalation
            escalation.check(name, args, trace)         # a named signal stops the run here (agent/escalation.py)
            for attempt in range(1, MAX_ATTEMPTS + 1):
                try:
                    if budget:
                        budget.check()
                    if (
                        name == "draft_message"
                        and not args.get("thread_id")
                        and args.get("trip_id")
                    ):
                        args["thread_id"] = trips.get_trip(args["trip_id"])["thread_id"]
                    trace.event("step_classified", tool=name, plan_step=plan_step,
                                effect_kind="keyed_write" if name in WRITES else "read",
                                checkpoint_reason="save exact generated arguments before effect" if name in WRITES else "cached result; safe to repeat a read")
                    if name in WRITES:
                        from agent import control
                        control.check()
                        control.notice(trace)
                        run = runtime.current_run()
                        scope = replay.scope(runtime.current_session() or trace.session_id)
                        key = effect_key(name, args, scope)
                        from agent.durability import Store, RecoveryRequired
                        pending = Store().pending(scope)
                        saved_call = Store().call(scope, key)
                        if (pending and key not in {c["effect_key"] for c in pending}
                                and not (saved_call and saved_call["status"] == "completed")):
                            raise RecoveryRequired(
                                "An earlier write must be reconciled before a different write can run.",
                                "Recover the pending call with its saved arguments and key.")
                    from agent.mcp_server import call as server_call
                    content = server_call(name, args, key,
                        lambda tool, arguments, effect: _invoke(tool, arguments, effect, client, trace, switch or runtime.switch),
                        WRITES, trace)
                    content = case_scope.restrict(name, args, content)
                    if name == "send":
                        from agent import control
                        if replay.current():
                            control.update(limits={"sealed_run": replay.current().state["run_key"]})
                    if name in WRITES and isinstance(content, dict) and content.get("key"):
                        key = content["key"]
                    problems = list(Draft202012Validator(RESULT_SCHEMAS[name]).iter_errors(content))
                    if problems:
                        # A write may already exist. Never retry it just because its
                        # returned representation broke the contract.
                        trace.event("tool_result_rejected", tool=name, key=key,
                                    violations=[{"path": list(p.absolute_path),
                                                 "rule": p.validator} for p in problems])
                        if name in WRITES and key:
                            from agent.durability import Store
                            saved = Store().call(scope, key)
                            if saved:
                                Store().mark(scope, key, "uncertain", reason="invalid_result")
                        error = True
                        content = failure(
                            "invalid_result", "Tool returned an invalid result shape.",
                            "Stop and ask the coordinator to inspect the records and trace; "
                            "a write may already have happened. Do not assume no effect or retry blindly.",
                        )
                    break
                except case_scope.OutsideCase as exc:
                    error = True
                    trace.event("case_scope", tool=name, refused=str(exc))
                    content = failure(
                        "outside_case",
                        f"The {exc} belongs to another traveller's case.",
                        "Work only on this case's records; ask the operator about another traveller.",
                    )
                    break
                except HeldDraft as exc:
                    error = True
                    content = failure(
                        "draft_held_at_bound",
                        str(exc),
                        "Review the draft; nothing was written.",
                    )
                    break
                except SandboxError as exc:
                    error = True
                    content = failure(exc.code, exc.message, exc.fix)
                    break
                except (TimeoutError, ConnectionError, sqlite3.OperationalError) as exc:
                    transient = (
                        not isinstance(exc, sqlite3.OperationalError)
                        or "locked" in str(exc).lower()
                    )
                    trace.event(
                        "tool_attempt",
                        tool=name,
                        attempt=attempt,
                        key=key,
                        outcome="transient" if transient else "error",
                    )
                    if transient and attempt < MAX_ATTEMPTS:
                        sleep(0.1 * 2 ** (attempt - 1))
                        continue
                    error = True
                    content = failure(
                        "unavailable",
                        "Tool unavailable after bounded retries.",
                        "Ask the operator to check the local service.",
                    )
                    break
                except Exception as exc:
                    if getattr(exc, "agent_bound", False):
                        raise
                    trace.event(
                        "registry_error", tool=name, error_type=type(exc).__name__
                    )
                    error = True
                    content = failure(
                        "internal_error",
                        "Tool failed internally.",
                        "Ask the operator to investigate the trace.",
                    )
                    break
    if key and error and content.get("code") in {"recovery_required", "unavailable", "invalid_result"}:
        from agent.durability import Store
        from sandbox import queue
        if Store().pending(scope):
            queue.hold(runtime.current_session() or scope, 1, scope,
                       "write_recovery", "A saved write needs reconciliation before new writes.")
    result = ToolResult(content, error, monotonic() - started)
    trace.tool_call(
        step,
        {"id": call_id, "name": name, "input": original_args},
        result,
        plan_step=plan_step,
        key=key,
        cost_usd=0,
    )
    return result


def dispatch(name, args, **kwargs):
    from dataclasses import asdict
    from agent import control
    control.check()
    def run():
        result = _dispatch(name, args, **kwargs)
        if (replay.current() and result.is_error and name in WRITES
                and result.content.get("code") in {"recovery_required", "invalid_result", "unavailable"}):
            raise replay.Paused("Write outcome requires reconciliation: " + result.content["message"])
        return result
    return replay.operation("tool", {"name": name, "arguments": args,
                             "plan_step": kwargs.get("plan_step")}, run,
                            asdict, lambda value: ToolResult(**value))
