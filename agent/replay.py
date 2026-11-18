"""Deterministic continuation from a durable tree of model and tool operations.

Completed operations return their saved result on resume. Pending tool operations
re-enter with the same arguments and recover effects through the write journal.
Nested critique calls have their own child paths, so skipping a completed parent
cannot shift the model-call cursor. A lost model response is held, never silently
regenerated under a potentially different plan or uncounted budget.
"""
import contextvars
import hashlib
import json
from copy import deepcopy
from dataclasses import asdict

from agent.durability import Store
from harness import runtime
from harness.client import ModelResponse, Usage

_active = contextvars.ContextVar("execution", default=None)


class Paused(BaseException):
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


class Replacement(Paused):
    def __init__(self, text):
        self.text = text
        super().__init__("Operator replaced the task")


def current():
    return _active.get()


def scope(session=None):
    run = runtime.current_run()
    return run.run_id if run else (session or runtime.current_session())


def saved(session):
    return Store().load("execution:" + scope(session))


class Execution:
    def __init__(self, session, request, trace, prior=None, resume=False):
        self.store = Store()
        self.session = session
        self.key = "execution:" + scope(session)
        record = self.store.load(self.key)
        if resume:
            if not record or record["state"]["status"] == "completed":
                raise ValueError("no unfinished execution to resume")
            self.state = record["state"]
        else:
            number = record["state"].get("run_no", 0) + 1 if record else 1
            self.state = {"session_id": session, "run_key": f"{scope(session)}:{number}",
                          "run_no": number, "request": request, "status": "running",
                          "nodes": {}, "history": [line for line in trace.lines() if line.get("type") != "final_checkpoint"], "prior": prior,
                          "budget": prior or {"calls": 0, "tools": 0, "tokens": 0, "elapsed_s": 0},
                          "plan": None, "step_status": {}, "current_step": None,
                          "baseline_calls": self.completed_calls(), "reply": None}
        self.revision = record["revision"] if record else 0
        self.trace = trace
        self.path = []
        self.counters = [0]
        self.state["status"] = "running"
        self.mode = "sync"  # Routing is a durable prefix; execution kind follows it.
        self.flush(force=True)

    def completed_calls(self):
        with self.store.connect() as conn:
            return [r[0] for r in conn.execute("SELECT call_id FROM calls WHERE run_key=? AND status='completed'",
                                              (scope(self.session),))]

    def set_mode(self, mode):
        if mode not in {"sync", "exit"}:
            raise ValueError("Unsupported durability mode")
        self.state["durability"] = mode
        self.mode = mode
        self.trace.event("durability_mode", mode=mode, scope="execution_after_routing")

    def flush(self, force=False):
        if self.mode == "exit" and not force:
            return
        self.revision = self.store.save(self.key, self.state, expected_revision=self.revision)
        archive_key = "run:" + self.state["run_key"]
        previous = self.store.load(archive_key)
        self.store.save(archive_key, self.state, expected_revision=previous["revision"] if previous else 0)

    def __enter__(self):
        self.token = _active.set(self)
        return self

    def __exit__(self, *args):
        _active.reset(self.token)

    def operation(self, kind, arguments, fn, encode=lambda x: x, decode=lambda x: x):
        index = self.counters[-1]
        self.counters[-1] += 1
        path = ".".join(map(str, self.path + [index]))
        def canonical(value):
            if isinstance(value, dict):
                return {k: canonical(v) for k, v in value.items()}
            if isinstance(value, list):
                return [canonical(v) for v in value]
            if isinstance(value, str) and value.lstrip().startswith(("{", "[")):
                try:
                    return {"json_text": canonical(json.loads(value))}
                except (ValueError, TypeError):
                    pass
            return value
        # Rebuilt model data may have JSON object keys reordered by SQLite
        # serialization. Tool arguments, including outgoing text, remain exact.
        identity = canonical(arguments) if kind == "model" else arguments
        fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True, default=str).encode()).hexdigest()
        node = self.state["nodes"].get(path)
        if node:
            if node["kind"] != kind or node["fingerprint"] != fingerprint:
                raise Paused("The saved execution no longer matches this code or its inputs; review before resuming.")
            if node["status"] == "completed":
                self.trace.event("operation_replayed", path=path, operation=kind)
                return decode(deepcopy(node["result"]))
            if kind == "model":
                raise Paused("A model call lost its response. Its usage is uncertain; review before starting another call.")
        else:
            node = {"kind": kind, "fingerprint": fingerprint, "input": deepcopy(arguments),
                    "status": "pending", "result": None}
            self.state["nodes"][path] = node
            self.state["current_step"] = path
            self.flush()
        self.path.append(index)
        self.counters.append(0)
        try:
            value = fn()
            node.update(status="completed", result=encode(value))
            self.flush()
            return value
        finally:
            self.path.pop()
            self.counters.pop()


def operation(kind, arguments, fn, encode=lambda x: x, decode=lambda x: x):
    execution = current()
    return execution.operation(kind, arguments, fn, encode, decode) if execution else fn()


def model(arguments, fn):
    def decode(value):
        value["usage"] = Usage(**value["usage"])
        response = ModelResponse(**value)
        response._replayed = True
        return response
    return operation("model", arguments, fn, asdict, decode)


class Trace:
    def __init__(self, trace):
        self.trace = trace

    def __getattr__(self, name):
        return getattr(self.trace, name)

    def event(self, kind, **fields):
        execution = current()
        if execution:
            if kind == "step_result":
                execution.state["step_status"][str(fields["step"])] = fields["status"]
            if kind in {"plan", "plan_validated"}:
                execution.state["plan"] = fields
            if kind in {"step_result", "plan", "plan_validated"}:
                execution.flush()
        return self.trace.event(kind, **fields)

    def write(self, line):
        execution = current()
        if execution and line.get("type") == "plan":
            execution.state["plan"] = line
            execution.flush()
        return self.trace.write(line)


    def plan(self, version, value, **fields):
        execution = current()
        if execution:
            execution.state["plan"] = deepcopy(value)
            execution.flush()
        return self.trace.plan(version, value, **fields)

    def model_call(self, step, response, **fields):
        if getattr(response, "_replayed", False):
            return self.trace.event("model_response_replayed", step=step, purpose=fields.get("purpose"))
        return self.trace.model_call(step, response, **fields)
