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
from sandbox import airports, flights, hotels, travellers, policy, trips, bookings, drafts
from sandbox.errors import SandboxError, InvalidArgument

WRITES = frozenset(
    {"create_trip", "draft_booking", "request_cancellation", "draft_message"}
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


def _invoke(name, args, key, client, trace, switch):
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
        return _cap_trip(
            trips.create_trip(**{**{"purpose": "", "thread_id": None}, **args}, key=key)
        )
    if name == "draft_booking":
        if args["kind"] == "hotel":
            trip = trips.get_trip(args["trip_id"])
            hotel = hotels.get_hotel(args["item_id"])
            expected = airports.city_of(trip["destination"])
            if hotel["city"] != expected:
                raise InvalidArgument(f"hotel is in {hotel['city']}, trip destination is {expected}",
                                      f"search_hotels for {expected} and the trip's dates; select an available result")
        return bookings.draft_booking(
            **{**args, "note": args.get("note") or ""}, key=key
        )
    if name == "request_cancellation":
        return bookings.request_cancellation(**args, key=key)
    if name == "draft_message":
        from agent.attach import draft_with_critique

        existing = next(
            (r for r in drafts.list_messages(limit=1000) if r["key"] == key), None
        )
        if existing:
            return existing

        def write(kind, to_email, body, trip_id):
            run = runtime.current_run()
            scope = run.run_id if run else (runtime.current_session() or trace.session_id)
            final_key = effect_key("draft_message", {**args, "kind": kind, "to_email": to_email}, scope)
            return drafts.draft_message(
                kind, to_email, body, final_key, trip_id, args.get("thread_id")
            )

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


def dispatch(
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
            allowed = (hook or allow_registered)(name, args) is True
        except Exception:
            allowed = False
        if not allowed:
            error = True
            content = failure(
                "denied", "Policy hook denied this call.", "Ask the operator to review."
            )
        else:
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
                    if name in WRITES:
                        run = runtime.current_run()
                        scope = (
                            run.run_id
                            if run
                            else (runtime.current_session() or trace.session_id)
                        )
                        key = effect_key(name, args, scope)
                    content = _invoke(
                        name, args, key, client, trace, switch or runtime.switch
                    )
                    if name in WRITES and isinstance(content, dict) and content.get("key"):
                        key = content["key"]
                    problems = list(Draft202012Validator(RESULT_SCHEMAS[name]).iter_errors(content))
                    if problems:
                        # A write may already exist. Never retry it just because its
                        # returned representation broke the contract.
                        trace.event("tool_result_rejected", tool=name, key=key,
                                    violations=[{"path": list(p.absolute_path),
                                                 "rule": p.validator} for p in problems])
                        error = True
                        content = failure(
                            "invalid_result", "Tool returned an invalid result shape.",
                            "Stop and ask the coordinator to inspect the records and trace; "
                            "a write may already have happened. Do not assume no effect or retry blindly.",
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
