"""Use case 2's plan: the switch, the planned use cases and the planner's guidance. No tokens."""

import unittest

from agent import attach as A
from agent import planned, planner
from tests.test_planner import FakeClient, LIMIT, TOOLS, TraceWithModelCalls


class ExceptionPlanTest(unittest.TestCase):
    def test_the_switch_exists_and_the_baseline_leaves_it_off(self):
        from harness import switches
        configured = switches.settings(switches.load())
        self.assertFalse(A.plan_enabled("exception", configured.__getitem__))
        self.assertTrue(A.plan_enabled("exception", lambda name: "on"))

    def test_rebook_keeps_its_checkpoint_and_exception_needs_none(self):
        self.assertTrue(planned.USE_CASES["rebook"]["checkpoints"])
        self.assertFalse(planned.USE_CASES["exception"]["checkpoints"])
        self.assertEqual(planned.USE_CASES["rebook"]["guidance"], "")
        with self.assertRaises(KeyError):
            planned.USE_CASES["nothing"]

    def test_guidance_reaches_the_planner_only_when_given(self):
        for guidance, expected in (("", False), ("Plan it in this order.", True)):
            client = FakeClient([None])
            planner.make_proposer(client, TraceWithModelCalls(), "Handle it.", TOOLS, {"origin": ["JFK"]}, LIMIT,
                                  guidance=guidance)([])
            self.assertEqual("Plan it in this order." in client.calls[0]["messages"][0]["content"], expected)

    def test_the_guidance_names_the_tools_the_plan_writes_with(self):
        for tool in ("get_traveller", "create_trip", "draft_booking", "draft_message"):
            self.assertIn(tool, planned.USE_CASES["exception"]["guidance"])


if __name__ == "__main__":
    unittest.main()
