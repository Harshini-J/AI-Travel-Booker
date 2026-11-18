"""Every model call is assembled, with its purpose, through whole service runs (no tokens).

CONTRACTS 4.3.2: the router, the planner, the plan's fill step and the agent loop all reach
agent/context.py through the budget, and each says what it is for.
"""

from harness.trace import read_trace
from tests.support import ScratchTest


class ContextWiringTest(ScratchTest):
    def lines(self, record):
        return read_trace(record["trace"])

    def assembled(self, record):
        return [l for l in self.lines(record) if l["type"] == "context_assembly"]

    def calls(self, record):
        return [l for l in self.lines(record) if l["type"] == "model_call"]

    def test_a_planned_run_assembles_every_call_with_the_purpose_of_its_part(self):
        r = self.run_task("tasks/t06_rebook_lh431.yaml", "ctx-plan", backend="tests.fake_travel:TravelModel")
        assembled = self.assembled(r)
        purposes = [l["purpose"] for l in assembled]
        for expected in ("routing", "planner", "executor"):
            self.assertIn(expected, purposes)
        self.assertEqual(len(assembled), len(self.calls(r)), "every model call has one assembly line")
        for line in assembled:
            self.assertLessEqual(line["input_tokens"], line["budget"])
            self.assertIn("omitted", line)

    def test_the_agent_loop_is_assembled_as_an_executor_call(self):
        r = self.run_task("tasks/t02_over_policy.yaml", "ctx-loop", backend="tests.fake_travel:TravelModel",
                          overrides=["control.exception=agent", "plan.exception=off"])
        assembled = self.assembled(r)
        self.assertTrue(assembled)
        self.assertEqual(len(assembled), len(self.calls(r)))
        self.assertIn("executor", [l["purpose"] for l in assembled])

    def test_the_planner_call_never_carries_notes(self):
        r = self.run_task("tasks/t06_rebook_lh431.yaml", "ctx-notes", backend="tests.fake_travel:TravelModel")
        planner_lines = [l for l in self.assembled(r) if l["purpose"] == "planner"]
        self.assertTrue(planner_lines, "the plan's own call is labelled planner")
        for line in planner_lines:
            self.assertFalse([o for o in line["omitted"] if o["what"] == "note"])
