"""Turn-level limits shared by routing, planning, critique and the tool loop."""

import time


class BoundReached(RuntimeError):
    agent_bound = True

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


class Budget:
    def __init__(
        self, client, trace, max_calls=24, max_tools=48, max_tokens=80000, wall_s=120
    ):
        self.client = client
        self.trace = trace
        self.max_calls = max_calls
        self.max_tools = max_tools
        self.max_tokens = max_tokens
        self.wall_s = wall_s
        self.started = time.monotonic()
        self.start_tokens = client.total_tokens
        self.calls = 0
        self.tools = 0
        trace.event(
            "agent_bounds",
            model_calls=max_calls,
            tool_calls=max_tools,
            tokens=max_tokens,
            wall_s=wall_s,
            reason="Up to three travellers with lookups and drafts, repair room; below harness ceiling.",
        )

    def check(self):
        if time.monotonic() - self.started >= self.wall_s:
            raise BoundReached("agent_wall_limit")
        if self.client.total_tokens - self.start_tokens >= self.max_tokens:
            raise BoundReached("agent_token_limit")

    def tool(self):
        self.check()
        if self.tools >= self.max_tools:
            raise BoundReached("agent_tool_limit")
        self.tools += 1

    def create(self, **kwargs):
        self.check()
        if self.calls >= self.max_calls:
            raise BoundReached("agent_step_limit")
        self.calls += 1
        response = self.client.create(**kwargs)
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
