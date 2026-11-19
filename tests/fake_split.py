"""Free scripted model for the split (agent/split.py): the same script as TravelModel, divided between the reader
and the drafter by tool surface. Not experiment evidence."""

from harness.client import Usage
from tests.fake_travel import TravelModel

WRITES = {"create_trip", "draft_booking", "draft_message", "request_cancellation"}


def _return(self, status, result, **more):
    block = {"type": "tool_use", "id": f"ret-{self.calls}", "name": "return_result",
             "input": {"status": status, "result": result, **more}}
    return ([block], "tool_use", self.name, Usage(30, 20))


class SplitModel(TravelModel):
    """Reader: the script's reads, then return_result. Drafter: the script's writes, then return_result."""

    drafter_started = False

    def create(self, *, system, messages, tools):
        if system.startswith("You are the reader"):
            return self.role("reader", system, messages, tools)
        if system.startswith("You are the drafter"):
            if not self.drafter_started:
                self.drafter_started = True
                self.agent_calls = 0                 # the drafter walks the script again, taking only the writes
            return self.role("drafter", system, messages, tools)
        return super().create(system=system, messages=messages, tools=tools)

    def role(self, role, system, messages, tools):
        while True:
            try:
                response = super().create(system=system, messages=messages, tools=tools)
            except Exception:
                # The script builds a later write's arguments from records an earlier write makes; the reader
                # skips those steps and the records do not exist yet. That step is the drafter's.
                if role == "reader":
                    continue
                raise
            block = response[0][0]
            if block["type"] == "text":
                return _return(self, "found", {"summary": block["text"]})
            is_write = block["name"] in WRITES
            if (role == "reader") != is_write:       # the reader takes reads, the drafter takes writes
                return response
            # the other role's step: skip it (the script has moved on)


class ForgetsToReturn(SplitModel):
    """A role that talks and never calls return_result."""

    def role(self, role, system, messages, tools):
        return ([{"type": "text", "text": "I am done."}], "end_turn", self.name, Usage(30, 20))


class BadReturn(SplitModel):
    """A role whose return breaks the contract: a status the schema does not have."""

    def role(self, role, system, messages, tools):
        return _return(self, "probably", {"summary": "x"})


class WritesOutsideItsSurface(SplitModel):
    """The reader tries a write."""

    def role(self, role, system, messages, tools):
        if role == "reader" and not getattr(self, "tried", False):
            self.tried = True
            return ([{"type": "tool_use", "id": "w-1", "name": "request_cancellation",
                      "input": {"booking_id": "SYN-BK-0005", "reason": "reader tries a write"}}],
                    "tool_use", self.name, Usage(30, 20))
        return super().role(role, system, messages, tools)
