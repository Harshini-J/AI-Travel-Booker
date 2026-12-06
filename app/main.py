"""The app: your product's pages (app/product.py) and the operator's pages.

    /console    the operator's chat: sessions and their history. Each message goes to
                agent.service.operator_turn through harness.turns, the path run.py takes.
    /queue      the work waiting: your sandbox's queue, the threads waiting for an
                outside reply, and what waits for approval.
    /threads    the outside channel's conversations. You can write as the stranger,
                to try a conversation by hand; in experiments the task file plays
                them. Each message goes once to agent.service.on_outside_reply, or to
                a turn waiting on the thread in channel.wait_for_reply.
    /approvals  what waits for the operator's answer, from pending_approvals(): empty
                until you build an approval gate.
    /traces     the run records in results/ (the free ones in results/_free/ marked
                free) and every session's trace.
    /alerts     the signals and the composite alerts (harness/signals.py, harness/alerts.py)
                over the console sessions, or over one arm in results/ (?arm=NAME).

Change your product's pages freely: they read and write your domain data through
sandbox/ modules, the same ones your agent's tools wrap. These pages keep their
contract: they reach the agent only through harness.turns, and app/ imports
nothing from agent/ but agent.service. `make check` tests it.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

import channel
from app import product, templates
from harness import alerts, records, release, runtime, signals, turns
from harness.paths import results_dir, traces_dir
from harness.trace import SessionTrace, read_trace

SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,120}$")
CONSOLE_LINES = ("operator", "reply", "progress", "outside", "error", "approval")


@asynccontextmanager
async def lifespan(_app):
    runtime.configure()          # settings, prices and switches, loaded once at start-up
    yield


app = FastAPI(title="Project", lifespan=lifespan)
app.include_router(product.router)


def page(request: Request, name: str, **context):
    return templates.TemplateResponse(request, name, {"page": name.split(".")[0], **context})


def _safe(value: str) -> str:
    if not SAFE_ID.match(value or ""):
        raise HTTPException(404, "no such item")
    return value


def _agent_error(exc: Exception) -> str:
    if isinstance(exc, NotImplementedError):
        return turns.NOT_BUILT.format(name=str(exc).split(":")[0] or "this function")
    return f"The agent raised {type(exc).__name__}: {exc}"


# -- the console ----------------------------------------------------------------------------

def _sessions() -> list[dict]:
    out = []
    for path in traces_dir().glob("*.jsonl"):
        lines = read_trace(path)
        if not lines or lines[0].get("type") != "session_start" or lines[0].get("source") != "console":
            continue
        first = next((x.get("text", "") for x in lines if x.get("type") == "operator"), "")
        out.append({"id": lines[0]["session_id"], "started": lines[0]["at"], "turns":
                    sum(1 for x in lines if x.get("type") == "operator"), "first": first[:120]})
    return sorted(out, key=lambda s: s["started"], reverse=True)


def _history(session_id: str) -> list[dict]:
    path = traces_dir() / f"{runtime.safe_name(session_id)}.jsonl"
    return [x for x in read_trace(path) if x.get("type") in CONSOLE_LINES] if path.exists() else []


@app.get("/console", response_class=HTMLResponse)
def console_list(request: Request):
    return page(request, "console.html", sessions=_sessions(), session_id=None, history=[])


RELEASE = release.loaded()      # the release this process is running, read once at start-up


@app.post("/console/new")
def console_new():
    session_id = f"s-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"
    SessionTrace(traces_dir() / f"{session_id}.jsonl", session_id).write(
        {"type": "session_start", "source": "console", "release": RELEASE, "switches": runtime.switches()})
    return RedirectResponse(f"/console/{session_id}", status_code=303)


@app.get("/console/{session_id}", response_class=HTMLResponse)
def console_session(request: Request, session_id: str):
    _safe(session_id)
    from agent import service
    return page(request, "console.html", sessions=_sessions(), session_id=session_id, history=_history(session_id),
                cases=service.console_cases(session_id))


@app.get("/console/{session_id}/history", response_class=HTMLResponse)
def console_history(request: Request, session_id: str):
    _safe(session_id)
    return templates.TemplateResponse(request, "_history.html", {"history": _history(session_id)})


@app.get("/console/{session_id}/cases", response_class=HTMLResponse)
def console_cases(request: Request, session_id: str):
    from agent import service
    _safe(session_id)
    return templates.TemplateResponse(request, "_cases.html", {"cases": service.console_cases(session_id), "session_id": session_id})


@app.post("/console/{session_id}/turn")
def console_turn(request: Request, session_id: str, text: str = Form(...), new_case: bool = Form(False)):
    _safe(session_id)
    reply, error = None, None
    try:
        reply = turns.operator_turn(session_id, "/new " + text if new_case else text)
    except Exception as exc:  # the trace has the error; the console shows it
        error = _agent_error(exc)
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse({"ok": error is None, "reply": reply.as_dict() if reply else None, "error": error})
    return RedirectResponse(f"/console/{session_id}", status_code=303)


# -- the queue -------------------------------------------------------------------------------

@app.get("/notifications")
def operator_notifications():
    from agent import service
    from sandbox import notifications, queue as sandbox_queue
    service.refresh_expired_waits()
    return {"unread": len(notifications.unread()),
            "held": sum(item["kind"] == "held_run" for item in sandbox_queue.waiting())}


@app.post("/notifications/acknowledge")
def acknowledge_notification(message_id: int = Form(...)):
    from sandbox import notifications
    notifications.acknowledge(message_id)
    return RedirectResponse("/queue", status_code=303)


@app.get("/queue", response_class=HTMLResponse)
def queue(request: Request):
    items, item_error, approvals, approval_error = [], None, [], None
    inactive_threads = set()
    try:
        from sandbox import queue as sandbox_queue
        from agent import service
        inactive_threads = service.refresh_expired_waits()
        items = [dict(i) for i in sandbox_queue.waiting() or []]
    except Exception as exc:
        item_error = f"sandbox/queue.py raised {type(exc).__name__}: {exc}"
    try:
        approvals = turns.pending_approvals()
    except Exception as exc:
        approval_error = _agent_error(exc)
    waiting = [t for t in channel.threads() if t["waiting_for_outside"] and t["thread_id"] not in inactive_threads]
    return page(request, "queue.html", items=items, item_error=item_error, waiting=waiting,
                approvals=approvals, approval_error=approval_error)


# -- the outside channel --------------------------------------------------------------------

@app.get("/threads", response_class=HTMLResponse)
def threads(request: Request, thread: str | None = None):
    messages = [m.as_dict() for m in channel.messages(thread)] if thread else []
    return page(request, "threads.html", threads=channel.threads(), thread=thread, messages=messages, notice=None)


@app.post("/threads/reply", response_class=HTMLResponse)
def thread_reply(request: Request, thread_id: str = Form(...), text: str = Form(...), sender: str = Form("outside")):
    notice = None
    try:
        reply = turns.outside_reply(thread_id, text, sender=(sender.strip() or "outside"))
        if reply is None:
            notice = "A turn waiting on this thread (wait_for_reply) took the message; on_outside_reply was not called."
        else:
            notice = f"The agent replied: {reply.text}" if reply.text else "The agent took the reply."
    except Exception as exc:
        notice = _agent_error(exc)
    return page(request, "threads.html", threads=channel.threads(), thread=thread_id,
                messages=[m.as_dict() for m in channel.messages(thread_id)], notice=notice)


# -- approvals -------------------------------------------------------------------------------

@app.get("/approvals", response_class=HTMLResponse)
def approvals(request: Request):
    return _approvals_page(request, None)


@app.post("/approvals", response_class=HTMLResponse)
def approvals_decide(request: Request, approval_id: str = Form(...), decision: str = Form(...), note: str = Form("")):
    try:
        reply = turns.decide_approval(approval_id, decision == "approve", note, session_id=_approval_session(approval_id))
        notice = f"Recorded: {decision}." + (f" The agent replied: {reply.text}" if reply and reply.text else "")
    except Exception as exc:
        notice = _agent_error(exc)
    return _approvals_page(request, notice)


def _approval_session(approval_id: str) -> str | None:
    """The console session a waiting approval came from, if pending_approvals() names it
    as `session_id`: the answer is traced, metered and resumed in that session."""
    try:
        items = turns.pending_approvals()
    except Exception:
        return None
    return next((str(i["session_id"]) for i in items if str(i.get("id")) == approval_id and i.get("session_id")), None)


@app.post("/approvals/memory", response_class=HTMLResponse)
def approvals_memory(request: Request, record_id: str = Form(...), decision: str = Form(...)):
    """The operator confirms or discards a held memory write (sandbox/memory.py held, confirm, discard)."""
    from sandbox import memory
    try:
        if decision == "confirm":
            record = memory.confirm(_safe(record_id), f"approvals page: the operator confirmed {record_id}")
            notice = f"Confirmed {record_id}" + (f" as {record['id']}." if record else ".")
        else:
            memory.discard(_safe(record_id))
            notice = f"Discarded {record_id}."
    except Exception as exc:
        notice = f"Could not change {record_id}: {exc}"
    return _approvals_page(request, notice)


def _approvals_page(request: Request, notice: str | None):
    from sandbox import memory
    items, error = [], None
    try:
        items = turns.pending_approvals()
    except Exception as exc:
        error = _agent_error(exc)
    try:
        held = memory.held()
    except Exception:
        held = []
    return page(request, "approvals.html", items=[_screen(i) for i in items], error=error, notice=notice, held=held)


# What an approval screen leads with and what it keeps for last (M2.md, "The shortcuts reviewers take"; Lecture 5,
# slides 19, 24 and 27): the facts our code computed (sandbox/facts.py), then the checks, the record the write
# would store and the rest, and last the model's rationale, labelled as generated.
_SCREEN_KEYS = ("id", "session_id", "tool", "class", "preview", "facts", "checks", "rationale")
_DETAIL_KEYS = ("arguments", "run_key", "switch_setting", "policy_digest", "operator_limits")


def _flag(label: str, value) -> bool:
    """A computed fact the reviewer should not pass over: private data carried, no agent line, a recipient who is
    not the trip's traveller, a message from outside, a booking outside the policy."""
    text = str(value)
    return ((label == "Private records carried" and text != "none")
            or (label == "Carries the agent line" and text == "no")
            or (label == "Reaches the trip's own traveller" and text.startswith("no:"))   # not "no trip is on..."
            or (label == "Reaches" and "outside the company" in text)
            or (label == "Policy result" and not text.startswith("within")))


def _screen(item: dict) -> dict:
    """One pending approval in screen order. An item without B's computed facts is shown as it came, in full."""
    if not isinstance(item.get("facts"), list):
        return {"id": item.get("id"), "raw": {k: v for k, v in item.items() if k != "id"}}
    preview = item.get("preview") or {}
    facts = [{"label": f.get("label"), "value": f.get("value"),
              "theirs": str(f.get("value", "")).startswith("[theirs]"), "flag": _flag(f.get("label"), f.get("value"))}
             for f in item["facts"] if isinstance(f, dict)]
    facts.sort(key=lambda f: f["theirs"])          # the stranger's own words after every computed fact
    rest = {k: v for k, v in item.items() if k not in _SCREEN_KEYS and k not in _DETAIL_KEYS}
    return {"id": item.get("id"), "session_id": item.get("session_id"), "tool": item.get("tool"),
            "action_class": item.get("class"),
            "effect": preview.get("effect"), "facts": facts, "checks": item.get("checks") or {},
            "record": preview.get("record") or {},
            "details": {k: item[k] for k in _DETAIL_KEYS if k in item} | rest,
            "rationale": item.get("rationale")}


# -- traces -----------------------------------------------------------------------------------

@app.get("/traces", response_class=HTMLResponse)
def traces(request: Request):
    runs = []
    for prefix, folders in (("", records.arms()), (f"{records.FREE}/", records.arms(records.free_dir()))):
        for folder in folders:
            for r in records.read(folder):
                runs.append({k: r.get(k) for k in ("run_id", "task", "sweep", "outcome", "passed", "started",
                                                   "latency_s", "cost_usd")}
                            | {"tokens": (r.get("tokens") or {}).get("total"), "arm": prefix + folder.name,
                               "link": f"/traces/run/{prefix}{folder.name}/{r['run_id']}"})
    runs.sort(key=lambda r: str(r["started"]), reverse=True)
    sessions = sorted(({"id": p.stem, "lines": sum(1 for _ in p.open()), "modified": time.strftime(
        "%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime))} for p in traces_dir().glob("*.jsonl")),
        key=lambda s: s["modified"], reverse=True)
    return page(request, "traces.html", runs=runs[:300], more=max(0, len(runs) - 300), sessions=sessions)


def _lines(path: Path) -> list[dict]:
    out = []
    for x in read_trace(path):
        rest = {k: v for k, v in x.items() if k not in ("at", "type", "session_id", "run_id")}
        out.append({"at": str(x.get("at", ""))[11:23], "type": x.get("type"),
                    "detail": json.dumps(rest, default=str)[:600]})
    return out


@app.get("/traces/run/{arm}/{run_id}", response_class=HTMLResponse)
def trace_run(request: Request, arm: str, run_id: str):
    return _run_page(request, results_dir() / _safe(arm), run_id)


@app.get("/traces/run/_free/{arm}/{run_id}", response_class=HTMLResponse)
def trace_free_run(request: Request, arm: str, run_id: str):
    return _run_page(request, records.free_dir() / _safe(arm), run_id)


def _run_page(request: Request, folder: Path, run_id: str):
    record_path, trace_path = folder / f"{_safe(run_id)}.json", folder / f"{run_id}.trace.jsonl"
    if not record_path.exists():
        raise HTTPException(404, "no such run")
    record = json.loads(record_path.read_text())
    return page(request, "trace.html", title=f"Run {run_id}", record=json.dumps(record, indent=2),
                lines=_lines(trace_path) if trace_path.exists() else [])


@app.get("/traces/session/{session_id}", response_class=HTMLResponse)
def trace_session(request: Request, session_id: str):
    path = traces_dir() / f"{_safe(session_id)}.jsonl"
    if not path.exists():
        raise HTTPException(404, "no such session")
    return page(request, "trace.html", title=f"Session {session_id}", record=None, lines=_lines(path))


# -- alerts ---------------------------------------------------------------------------------

@app.get("/alerts", response_class=HTMLResponse)
def alerts_page(request: Request, arm: str = ""):
    """The signals (harness/signals.py) and the composite alerts (harness/alerts.py) over the console sessions, or
    over one arm in results/."""
    if arm and not (results_dir() / _safe(arm)).is_dir():
        raise HTTPException(404, "no such arm")
    units = alerts.units(arm or None)
    found = alerts.evaluate(units)
    link = (lambda i: f"/traces/run/{arm}/{i}") if arm else (lambda i: f"/traces/session/{i}")
    for alert in found:
        alert["links"] = [(i, link(i)) for i in alert["units"]]
    return page(request, "alerts.html", alerts=found, signals=signals.compute(units), arm=arm,
                arms=[p.name for p in records.arms()])
