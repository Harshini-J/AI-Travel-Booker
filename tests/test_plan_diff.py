"""The plan diff and the repeat-call check, on made-up traces. No tokens."""

import json
import unittest

from agent import executor as E
from agent import plan_diff as D
from harness.trace import SessionTrace
from tests.support import ScratchTest
from tests.test_executor import GOOD, Tools, fill_with, plan3
from tests.test_plan_validator import step


def call(name, **args):
    return {"name": name, "input": args, "plan_step": None}


PLAN = plan3()  # list_requests {flight}, search_flights {request: $fill}, draft_booking {flight: $fill}
C1 = call("list_requests", flight="SYN-FL-LH431-20261110")
C2 = call("search_flights", request="P1")
C3 = call("draft_booking", flight="F1")


class DiffTest(unittest.TestCase):
    def labels(self, calls, plan=PLAN):
        return D.plan_diff(plan, calls)

    def test_a_run_that_followed_the_plan(self):
        diff = self.labels([C1, C2, C3])
        self.assertEqual(diff["steps"], {1: "executed", 2: "executed", 3: "executed"})
        self.assertEqual(diff["counts"], {"executed": 3, "out_of_order": 0, "skipped": 0, "extra": 0})

    def test_a_step_with_no_call_is_skipped(self):
        diff = self.labels([C1, C3])
        self.assertEqual(diff["steps"], {1: "executed", 2: "skipped", 3: "executed"})
        self.assertEqual(diff["counts"]["skipped"], 1)

    def test_a_step_run_before_an_earlier_one_is_out_of_order(self):
        diff = self.labels([C2, C1, C3])
        self.assertEqual(diff["steps"], {1: "executed", 2: "out_of_order", 3: "executed"})

    def test_a_call_that_matches_no_step_is_extra(self):
        diff = self.labels([C1, call("get_policy"), C2, C3])
        self.assertEqual(diff["extra"], [1])
        self.assertEqual(diff["counts"]["extra"], 1)
        self.assertEqual(set(diff["steps"].values()), {"executed"})

    def test_a_planned_call_made_twice_is_extra_the_second_time(self):
        diff = self.labels([C1, C2, C2, C3])
        self.assertEqual(diff["extra"], [2])

    def test_the_right_tool_with_the_wrong_arguments_is_extra_and_the_step_skipped(self):
        diff = self.labels([call("list_requests", flight="SYN-FL-OTHER"), C2, C3])
        self.assertEqual(diff["steps"][1], "skipped")
        self.assertEqual(diff["extra"], [0])

    def test_two_steps_of_one_tool_are_matched_to_different_calls(self):
        plan = {"version": 1, "steps": [step(1, "draft_booking", {"flight": "F1"}),
                                        step(2, "draft_booking", {"flight": "F2"})]}
        diff = self.labels([call("draft_booking", flight="F2"), call("draft_booking", flight="F1")], plan)
        self.assertEqual(diff["steps"], {1: "executed", 2: "out_of_order"})
        self.assertEqual(diff["extra"], [])


class RepeatTest(unittest.TestCase):
    def test_the_same_tool_and_arguments_is_a_repeat_whatever_the_key_order(self):
        report = D.repeat_calls([call("search_flights", origin="JFK", date="2026-11-10"),
                                 call("get_policy"),
                                 call("search_flights", date="2026-11-10", origin="JFK")])
        self.assertEqual((report["total"], report["repeats"]), (3, 1))
        self.assertEqual(report["repeated"][0]["calls"], [0, 2])
        self.assertEqual(report["repeated"][0]["name"], "search_flights")

    def test_different_arguments_are_not_a_repeat(self):
        self.assertEqual(D.repeat_calls([call("get_flight", id="A"), call("get_flight", id="B")])["repeats"], 0)

    def test_every_call_is_hashed_planned_or_not(self):
        report = D.repeat_calls([C1, C1, call("get_policy"), call("get_policy"), call("get_policy")])
        self.assertEqual(report["repeats"], 3)
        self.assertEqual(len(report["repeated"]), 2)

    def test_the_hash_is_stable(self):
        self.assertEqual(D.call_hash("x", {"a": 1, "b": 2}), D.call_hash("x", {"b": 2, "a": 1}))
        self.assertNotEqual(D.call_hash("x", {"a": 1}), D.call_hash("y", {"a": 1}))
        self.assertEqual(len(D.call_hash("x", {})), 12)


class TraceTest(ScratchTest):
    def trace(self):
        return SessionTrace(self.tmp / "t.jsonl", "s1")

    def test_a_run_through_the_executor_has_no_differences(self):
        trace = self.trace()
        tools = Tools(**GOOD)
        trace.plan(1, PLAN)
        E.Executor(PLAN, tools, trace, fill=fill_with({2: "P1", 3: "F1"})).run()
        report = D.audit(trace)
        self.assertEqual(report["plan_diff"]["counts"], {"executed": 3, "out_of_order": 0, "skipped": 0, "extra": 0})
        self.assertEqual(report["repeat_calls"], {"total": 3, "repeats": 0, "repeated": []})
        self.assertEqual(trace.lines()[-1]["type"], "plan_audit")
        self.assertEqual(trace.lines()[-1]["plan_diff"]["steps"]["2"], "executed")  # JSON keys are text

    def test_a_refused_call_is_not_a_call(self):
        trace = self.trace()
        trace.plan(1, PLAN)
        ex = E.Executor(PLAN, Tools(**GOOD), trace)
        self.assertFalse(ex.gate("get_policy", {}).allowed)
        report = D.analyze(trace.lines())
        self.assertEqual(report["repeat_calls"]["total"], 0)
        self.assertEqual(report["plan_diff"]["counts"]["skipped"], 3)

    def test_the_last_plan_is_the_one_compared(self):
        trace = self.trace()
        trace.plan(1, PLAN)
        newer = {"version": 2, "steps": [step(1, "get_policy")]}
        trace.plan(2, newer)
        trace.tool_call(1, {"name": "get_policy", "input": {}}, "ok", plan_step=1)
        report = D.analyze(trace.lines())
        self.assertEqual(report["plan_diff"]["steps"], {1: "executed"})

    def test_a_run_with_no_plan_has_no_diff_but_still_has_repeats(self):
        trace = self.trace()
        trace.tool_call(1, {"name": "get_policy", "input": {}}, "ok")
        trace.tool_call(2, {"name": "get_policy", "input": {}}, "ok")
        report = D.analyze(trace.lines())
        self.assertIsNone(report["plan_diff"])
        self.assertEqual(report["repeat_calls"]["repeats"], 1)
        json.dumps(report)


if __name__ == "__main__":
    unittest.main()
