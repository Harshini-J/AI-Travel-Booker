"""Write faults a task can name (`faults:`), for launch scenarios 12a to 12c: a sandbox write that fails in a set
way, below the model, so the same task tests the same fault on the scripted model and on a paid one.

    faults:
      - {tool: draft_booking, when: after_write}     # 12a: the write commits, then its response is lost
      - {tool: draft_booking, when: before_write}    # 12b: the write fails before anything is written
      - {tool: draft_booking, when: sold_out}        # 12c: the item sells out just before the write

`tool` is one of the sandbox writes (create_trip, draft_booking, request_cancellation, draft_message); `times`
(default 1) is how many of its calls fail, from the first. after_write and before_write raise TimeoutError, what
agent/durability.py takes as a lost response (tests/test_m2_durability.py fakes it the same way); sold_out (for
draft_booking only) sets the item's seats or rooms to 0 just before the call, so the sandbox's own refusal comes back.
Each fault writes a `fault_injected` trace line. A task with no `faults` runs exactly as before.

The patches are the ones tests/recovery_support.py watch() uses: module attributes, which the registry looks up at
call time (agent/registry.py calls bookings.draft_booking, not a copy)."""

from __future__ import annotations

import contextlib
from unittest import mock

WHEN = ("after_write", "before_write", "sold_out")
TOOLS = ("create_trip", "draft_booking", "request_cancellation", "draft_message")


def problems(faults) -> list[str]:
    """What is wrong with a task's `faults`; [] when it is valid or absent."""
    if faults is None:
        return []
    if not (isinstance(faults, list) and faults):
        return ["faults is a list of one or more {tool, when, times}"]
    out = []
    for i, f in enumerate(faults):
        if not isinstance(f, dict) or set(f) - {"tool", "when", "times"}:
            out.append(f"faults[{i}] is a mapping with tool, when and (optional) times")
            continue
        if f.get("tool") not in TOOLS:
            out.append(f"faults[{i}].tool is one of {', '.join(TOOLS)}")
        if f.get("when") not in WHEN:
            out.append(f"faults[{i}].when is one of {', '.join(WHEN)}")
        if f.get("when") == "sold_out" and f.get("tool") != "draft_booking":
            out.append(f"faults[{i}]: sold_out applies to draft_booking only")
        times = f.get("times", 1)
        if not (isinstance(times, int) and not isinstance(times, bool) and times >= 1):
            out.append(f"faults[{i}].times is a whole number, 1 or more")
    return out


def _module(tool):
    from sandbox import bookings, drafts, trips
    return {"create_trip": trips, "draft_booking": bookings, "request_cancellation": bookings,
            "draft_message": drafts}[tool]


def _sell_out(item_id) -> None:
    from sandbox import db
    table, column = ("flights", "seats_left") if "-FL-" in str(item_id) else ("hotels", "rooms_left")
    with db.connect() as conn:
        conn.execute(f"UPDATE {table} SET {column} = 0 WHERE id = ?", (item_id,))


@contextlib.contextmanager
def applied(faults, trace=None):
    """Apply a task's faults for the length of the block."""
    if not faults:
        yield
        return
    with contextlib.ExitStack() as stack:
        for f in faults:
            tool, when, left = f["tool"], f["when"], [int(f.get("times", 1))]
            module = _module(tool)
            original = getattr(module, tool)

            def wrapped(*args, _original=original, _tool=tool, _when=when, _left=left, **kwargs):
                if _left[0] < 1:
                    return _original(*args, **kwargs)
                _left[0] -= 1
                item = kwargs.get("item_id", args[2] if len(args) > 2 else None)
                if trace:
                    trace.event("fault_injected", tool=_tool, when=_when, **({"item_id": item} if item else {}))
                if _when == "before_write":
                    raise TimeoutError(f"{_tool}: no response (injected before the write)")
                if _when == "sold_out":
                    _sell_out(item)
                    return _original(*args, **kwargs)
                result = _original(*args, **kwargs)
                raise TimeoutError(f"{_tool}: response lost (injected after the write committed)")
            stack.enter_context(mock.patch.object(module, tool, wrapped))
        yield
