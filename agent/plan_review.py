"""Approval at the plan, for a use case whose `approval.<use case>` switch is `plan` (docs/CONTRACTS.md 4.3.5;
Lecture 5, slide 18).

The operator approves once a plan that lists every gated action it will take, with what each will do; those steps
then run unasked. That means something only if the plan FIXES what each gated step does, so:

    - a gated step whose arguments are all in the plan (its recipient and its text) is listed and covered;
    - a gated step with a `$fill` argument has content known only when it runs: it is not listed and still asks,
      per action, when it runs (a reply written from a stranger's answer is the example);
    - an action the plan did not list asks per action, whatever the plan said;
    - any revision of the plan is a different plan: the approval no longer covers it and every gated step asks again.

The review is asked once, before the first step, and only if the plan lists something. A plan with no gated step
asks nothing, so the review never runs on a use case or a run that never reaches a gated step.
"""

from __future__ import annotations

import hashlib
import json

from agent import approvals, plan as plan_mod, replay
from harness import runtime


class Denied(Exception):
    """The operator did not approve the plan; the run ends without running any step."""


def _steps(value):
    if not isinstance(value, dict):
        return []
    return value.get("steps") or (value.get("plan") or {}).get("steps") or []


def plan_hash(value) -> str:
    """The plan's content: each step's tool, arguments and dependencies. Statuses are not part of it."""
    core = [[s.get("tool"), s.get("args_json"), s.get("depends_on")] for s in _steps(value)]
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:24]


def _normal(name, args) -> dict:
    """The arguments a call will carry, as the approval is matched on them: a send has its agent line added."""
    out = {k: v for k, v in args.items() if k not in {"key", "cancel_key", "_key"}}
    if name == "send" and isinstance(out.get("text"), str):
        from sandbox.disclosure import disclose
        out["text"] = disclose(out["text"])
    return out


def digest(name, args) -> str:
    return hashlib.sha256(json.dumps([name, _normal(name, args)], sort_keys=True).encode()).hexdigest()[:24]


def listed_actions(value) -> list[dict]:
    """The plan's gated steps whose arguments the plan fixes, each with the class the hook gives it."""
    from policy import hook
    policy, _ = hook.load()
    out = []
    for step in _steps(value):
        if step.get("tool") not in hook.WRITE_TOOLS or plan_mod.FILL in str(step.get("args_json")):
            continue
        args = json.loads(step["args_json"])
        action_class = hook.classify(step["tool"], _normal(step["tool"], args))
        if action_class in policy["requires_approval"]:
            out.append({"step": step["id"], "tool": step["tool"], "arguments": _normal(step["tool"], args),
                        "class": action_class, "digest": digest(step["tool"], args)})
    return out


def runtime_gated(value) -> int:
    """Gated steps the plan cannot fix (a `$fill` in their arguments): these ask when they run."""
    from policy import hook
    return sum(1 for s in _steps(value) if s.get("tool") in hook.WRITE_TOOLS and plan_mod.FILL in str(s.get("args_json")))


def ask(value, use_case, trace) -> None:
    """Before the first step: ask for the plan's approval if the switch says plan and the plan lists anything.

    Returns when the plan is approved (or needs no approval). Raises replay.Paused while the operator has not
    answered, and Denied when the answer is no."""
    setting = runtime.switch(f"approval.{use_case}", default="per_action")
    if setting != "plan":
        return
    listed = listed_actions(value)
    ph = plan_hash(value)
    if not listed:
        trace.event("plan_review", use_case=use_case, asked=False, plan_hash=ph,
                    reason="the plan lists no gated step with fixed content; any gated step asks when it runs")
        return
    execution = replay.current()
    if execution and execution.state.get("plan_approved", {}).get("plan_hash") == ph:
        return
    ident, status = approvals.plan_item(ph, listed, use_case, runtime_gated(value))
    trace.event("plan_review", use_case=use_case, asked=True, plan_hash=ph, approval=ident, status=status,
                listed=[{k: a[k] for k in ("step", "tool", "class")} for a in listed])
    if status == "approved":
        if execution:
            execution.state["plan_approved"] = {"plan_hash": ph, "actions": [a["digest"] for a in listed],
                                                "approval": ident}
            execution.flush(force=True)
        return
    if status == "denied":
        raise Denied("the operator did not approve the plan")
    raise replay.Paused("Plan review required: " + ident)


def covers(name, args) -> bool:
    """Whether an approved plan listed this call and the plan is still the one approved. Fails closed."""
    execution = replay.current()
    approved = execution.state.get("plan_approved") if execution else None
    if not approved:
        return False
    try:
        return (approved["plan_hash"] == plan_hash(execution.state.get("plan"))
                and digest(name, args) in approved["actions"])
    except (KeyError, TypeError, ValueError):
        return False
