"""Turn-level limits shared by routing, planning, critique and the tool loop."""

import time


class BoundReached(RuntimeError):
    agent_bound = True

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


class Budget:
    def __init__(
        self, client, trace, max_calls=24, max_tools=48, max_tokens=80000, wall_s=120, prior=None
    ):
        self.client = client
        self.memory_records = []
        self.trace = trace
        self.max_calls = max_calls
        self.max_tools = max_tools
        self.max_tokens = max_tokens
        self.wall_s = wall_s
        from agent import replay
        execution = replay.current()
        prior = (execution.state["budget"] if execution else prior) or {}
        self.started = time.monotonic() - prior.get("elapsed_s", 0)
        self.start_tokens = client.total_tokens
        self.prior_tokens = prior.get("tokens", 0)
        self.calls = prior.get("calls", 0)
        self.tools = prior.get("tools", 0)
        trace.event(
            "agent_bounds",
            model_calls=max_calls,
            tool_calls=max_tools,
            tokens=max_tokens,
            wall_s=wall_s,
            reason="Up to three travellers with lookups and drafts, repair room; below harness ceiling.",
        )

    def snapshot(self):
        return {"calls": self.calls, "tools": self.tools,
                "tokens": self.prior_tokens + self.client.total_tokens - self.start_tokens,
                "elapsed_s": time.monotonic() - self.started}

    def check(self):
        if time.monotonic() - self.started >= self.wall_s:
            raise BoundReached("agent_wall_limit")
        if self.prior_tokens + self.client.total_tokens - self.start_tokens >= self.max_tokens:
            raise BoundReached("agent_token_limit")

    def _tool(self):
        self.check()
        if self.tools >= self.max_tools:
            raise BoundReached("agent_tool_limit")
        self.tools += 1
        self._save_budget()

    def _save_budget(self):
        from agent import replay
        execution = replay.current()
        if execution:
            execution.state["budget"] = self.snapshot()
            execution.flush()

    def as_purpose(self, purpose):
        return _Purposed(self, purpose)

    def tool(self):
        from agent import control, replay
        control.check()
        return replay.operation("tool_budget", {}, self._tool)

    def create(self, **kwargs):
        from agent import control, replay
        control.check()
        result = replay.model(kwargs, lambda: self._create(**kwargs))
        control.check()
        return result

    def _create(self, **kwargs):
        self.check()
        if self.calls >= self.max_calls:
            raise BoundReached("agent_step_limit")
        self.calls += 1
        self._save_budget()
        from agent import control
        additions = [m["text"] for m in control.messages() if m["status"] == "applied" and m["kind"] == "add"]
        if additions:
            import json
            kwargs = {**kwargs, "system": (kwargs.get("system") or "") +
                      "\nAdditional trusted operator instructions: " + json.dumps(additions)}
        from agent.context_bridge import assemble
        from sandbox import memory
        kwargs, used_ids = assemble(kwargs, self.memory_records, self.trace)
        if used_ids:
            memory.touch(used_ids)
        import math, json
        from harness import runtime
        offered = kwargs.get("tools") or []
        definition_tokens = math.ceil(len(json.dumps(offered, ensure_ascii=False)) / 4)
        self.trace.event("tool_surface", tools_offered=[t["name"] for t in offered],
                         count=len(offered), definition_token_estimate=definition_tokens,
                         context_budget=runtime.switch("context_budget", default=16000),
                         estimate_method="characters_divided_by_four")
        response = self.client.create(**kwargs)
        self._save_budget()
        try:
            self.check()
        except BoundReached as exc:
            # Callers never receive this response, so they cannot log it themselves.
            # Record it without executing any tool calls it proposes.
            self.trace.model_call(
                self.calls, response, purpose="budget_limit",
                discarded=True, terminal_reason=exc.reason,
            )
            raise
        return response


class _Purposed:
    """A view of a Budget whose model calls carry a purpose for context assembly."""

    def __init__(self, budget, purpose):
        self._budget = budget
        self._purpose = purpose

    def create(self, **kwargs):
        return self._budget.create(**{"purpose": self._purpose, **kwargs})

    def __getattr__(self, name):
        return getattr(self._budget, name)

