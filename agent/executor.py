"""The executor: run a validated plan one step at a time, and refuse anything off the plan.

    ex = Executor(plan, call_tool, trace, fill=..., revise=...)
    result = ex.run()                      # run the steps still pending
    ex.gate(tool, args)                    # B's loop: may the model's proposed call go ahead?

`call_tool(name, args) -> result` is B's registry dispatch. `fill(step, args, results) -> dict`
returns the step's arguments with every "$fill" replaced (a model call or code); it is called only
for a step that has one. `revise(plan, failure, revisions_used) -> RevisionResult` is
agent.reviser.obtain_revision with the reviser's `propose` and `validate` bound in.

A step runs only if its call is on the plan: the step's tool, with the planned arguments, and a
value only where the plan says "$fill". Any other call is refused, traced as `off_plan`, and never
made. A call identical to one an earlier step already made (same tool, same arguments) is refused
the same way: a plan step that fills the same record twice would otherwise pass as a repeat. After
a call the step's outcome is tested in code, then its checkpoint. A failed checkpoint
asks the reviser for a new plan; a failed outcome, a tool that keeps failing, a "$fill" that
cannot be filled or an off-plan call halts the run with a named end reason. The executor never
ends a run that finished its plan: the caller does, with its own end reason.

Trace lines: `tool_call` (with plan_step), `fill` (step, filled: what each "$fill" argument was
filled with), `step_result` (step, status, reason), `off_plan` (tool, step, reason),
and the checkpoint and revision lines of agent.checkpoints and agent.reviser.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from typing import Callable

from agent.checkpoints import run_checkpoint, filled_booking_problem
from agent.plan import FILL
from agent.reviser import Failure

STEP_OUTCOME_FAILED = "step_outcome_failed"  # a step's result did not meet its outcome
STEP_ERROR = "step_error"  # a tool raised and the retry did not help
FILL_FAILED = "fill_failed"  # a "$fill" could not be filled, or was filled off the plan
OFF_PLAN_CALL = "off_plan_call"  # the call a step made was not the step's call
CHECKPOINT_FAILED = "checkpoint_failed"  # a checkpoint failed and there is no reviser
RETRIES = 1  # extra tries for a tool that raised a retryable error

WHOLE_RESULT = ("", "$", ".")  # an outcome field meaning the result itself
LIST_INDEX = re.compile(r"^\$?\[\d*\]$")  # "[]", "[0]": a planner's way to say "the list's first item"


@dataclass(frozen=True)
class Gate:
    allowed: bool
    reason: str = ""


@dataclass
class ExecResult:
    ok: bool  # every step in the plan is done
    plan: dict  # the plan as it ended, with statuses
    results: dict  # step id -> result, for the steps that ran
    ended: str | None = None  # the end reason the executor wrote, or None
    revisions_used: int = 0
    calls: int = 0  # tool calls made, planned ones only
    off_plan: list = field(default_factory=list)  # refused calls: {"tool", "step", "reason"}


def matches_plan(planned, actual) -> bool:
    """A planned value matches if equal, with "$fill" matching anything but null."""
    if planned == FILL:
        return actual is not None
    if isinstance(planned, dict):
        return (isinstance(actual, dict) and set(planned) == set(actual)
                and all(matches_plan(planned[k], actual[k]) for k in planned))
    if isinstance(planned, list):
        return isinstance(actual, list) and len(planned) == len(actual) and all(map(matches_plan, planned, actual))
    return planned == actual


def _has_fill(value) -> bool:
    if isinstance(value, dict):
        return any(_has_fill(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_fill(v) for v in value)
    return value == FILL


def _call_key(tool: str, args: dict) -> str:
    return json.dumps([tool, args], sort_keys=True, separators=(",", ":"), default=str)


def evaluate_outcome(outcome: dict, result) -> tuple[bool, str]:
    """Test a step's result against its outcome; the reason is counts and names only."""
    name, expected = outcome["field"], outcome["value"]
    bare = name.strip("'\" ")  # a planner may write the empty string as '' or ""
    whole = bare in WHOLE_RESULT or (isinstance(result, list) and bool(LIST_INDEX.match(bare)))
    value = result if whole else (result.get(name) if isinstance(result, dict) else None)
    kind = outcome["kind"]
    if kind == "count_at_least":
        count = len(value) if isinstance(value, (list, tuple, dict)) else None
        if count is None:
            return False, f"{name!r} is not a list"
        return count >= int(expected), f"{count} in {name!r}, needed at least {expected}"
    if kind == "field_present":
        return value not in (None, "", [], {}), f"{name!r} is {'present' if value not in (None, '', [], {}) else 'missing'}"
    if kind == "status_equals":
        return str(value) == expected, f"{name!r} is {value!r}, needed {expected!r}"
    if kind == "record_created":
        return isinstance(value, str) and bool(value.strip()), f"{name!r} names {'a record' if value else 'no record'}"
    return False, f"unknown outcome kind {kind!r}"


class Executor:
    def __init__(self, plan: dict, call_tool: Callable[[str, dict], object], trace, *,
                 fill: Callable[[dict, dict, dict], dict] | None = None,
                 revise: Callable[[dict, Failure, int], object] | None = None,
                 retryable: tuple = (), revisions_used: int = 0):
        self.plan = copy.deepcopy(plan)
        self.call_tool, self.trace, self.fill, self.revise = call_tool, trace, fill, revise
        self.retryable, self.revisions_used = tuple(retryable), revisions_used
        self.results: dict = {}
        self.refused: list = []
        self.calls = 0
        self.made: dict = {}  # call key -> id of the step that made it

    def made_args(self, tool: str) -> list[dict]:
        """The arguments of the calls to `tool` already made, for a filler that must not repeat one."""
        return [json.loads(key)[1] for key in self.made if json.loads(key)[0] == tool]

    # -- the gate -----------------------------------------------------------------
    def next_step(self) -> dict | None:
        return next((s for s in self.plan["steps"] if s["status"] == "pending"), None)

    def gate(self, tool: str, args: dict) -> Gate:
        """May this call go ahead? It may only be the next pending step's call. A refusal is traced
        as `off_plan` and recorded; the call is not made. For B's loop, when the model proposes a call."""
        step = self.next_step()
        if step is None:
            verdict = Gate(False, "the plan has no step left to run")
        elif tool != step["tool"]:
            verdict = Gate(False, f"step {step['id']} calls {step['tool']}, not {tool}")
        elif not matches_plan(json.loads(step["args_json"]), args):
            verdict = Gate(False, f"the arguments are not step {step['id']}'s: they change what the plan fixed")
        elif problem := filled_booking_problem(step, args, self.plan, self.results):
            verdict = Gate(False, problem)
        elif (earlier := self.made.get(_call_key(tool, args))) is not None:
            verdict = Gate(False, f"step {earlier} already made this {tool} call; a repeat is not step {step['id']}'s")
        else:
            return Gate(True)
        self.trace.event("off_plan", tool=tool, step=step["id"] if step else None, reason=verdict.reason)
        self.refused.append({"tool": tool, "step": step["id"] if step else None, "reason": verdict.reason})
        return verdict

    # -- the run ------------------------------------------------------------------
    def run(self) -> ExecResult:
        while (step := self.next_step()) is not None:
            ended = self._run_step(step)
            if ended:
                return self._result(ended)
        return self._result(None)

    def _result(self, ended: str | None) -> ExecResult:
        done = all(s["status"] == "done" for s in self.plan["steps"])
        return ExecResult(done and ended is None, self.plan, self.results, ended, self.revisions_used,
                          self.calls, self.refused)

    def _halt(self, step: dict, reason: str, detail: str) -> str:
        step["status"] = "failed"
        self.trace.event("step_result", step=step["id"], status="failed", reason=detail)
        self.trace.end(reason, detail=f"step {step['id']}: {detail}")
        return reason

    def _run_step(self, step: dict) -> str | None:
        planned = json.loads(step["args_json"])
        if _has_fill(planned):
            if self.fill is None:
                return self._halt(step, FILL_FAILED, "the step has a $fill and no way to fill it")
            try:
                args = self.fill(copy.deepcopy(step), copy.deepcopy(planned), dict(self.results))
            except Exception as exc:  # the filler is a model call or code; either can fail
                if getattr(exc, "agent_bound", False):
                    raise  # a run limit ends the turn under its own reason, not as a failed fill
                return self._halt(step, FILL_FAILED, f"filling failed: {type(exc).__name__}")
            if isinstance(args, dict):
                self.trace.event("fill", step=step["id"],
                                 filled={k: args.get(k) for k, v in planned.items() if _has_fill(v)})
        else:
            args = planned
        if not self.gate(step["tool"], args).allowed:
            return self._halt(step, OFF_PLAN_CALL, self.refused[-1]["reason"])
        self.made[_call_key(step["tool"], args)] = step["id"]

        result, error = None, None
        for attempt in range(RETRIES + 1):
            try:
                result, error = self.call_tool(step["tool"], args), None
                break
            except self.retryable as exc:
                error = exc
            except Exception as exc:
                if getattr(exc, "agent_bound", False):
                    raise  # a run limit ends the turn under its own reason, not as a step error
                error = exc
                break
        self.calls += 1
        if error is not None:
            self.trace.tool_call(self.calls, {"name": step["tool"], "input": args}, f"Error: {error}",
                                 plan_step=step["id"])
            return self._halt(step, STEP_ERROR, f"{step['tool']} raised {type(error).__name__}")
        self.trace.tool_call(self.calls, {"name": step["tool"], "input": args}, result, plan_step=step["id"])
        self.results[step["id"]] = result

        passed, reason = evaluate_outcome(step["outcome"], result)
        if not passed:
            return self._halt(step, STEP_OUTCOME_FAILED, reason)
        step["status"] = "done"
        self.trace.event("step_result", step=step["id"], status="done", reason=reason)

        check = run_checkpoint(step, result, self.plan, self.trace)
        if check.passed:
            return None
        return self._revise(Failure(step["id"], step["checkpoint"], check.reason))

    def _revise(self, failure: Failure) -> str | None:
        if self.revise is None:
            self.trace.end(CHECKPOINT_FAILED, detail=failure.reason)
            return CHECKPOINT_FAILED
        while True:
            outcome = self.revise(copy.deepcopy(self.plan), failure, self.revisions_used)
            self.revisions_used = outcome.revisions_used
            if not outcome.ok:
                return outcome.ended  # obtain_revision wrote the end line
            self.plan = outcome.plan
            # Revalidation must also repair the failed semantic check. Recheck
            # every completed checkpoint before any remaining tool can run.
            failure = None
            for step in self.plan["steps"]:
                if step["status"] == "done" and step["checkpoint"] is not None:
                    check = run_checkpoint(step, self.results[step["id"]], self.plan, self.trace)
                    if not check.passed:
                        failure = Failure(step["id"], step["checkpoint"], check.reason)
                        break
            if failure is None:
                return None
