"""The plan validator and the re-plan bound, on fake planners. No tokens."""

import copy
import json
import unittest

from agent import plan as P

TOOLS = {"list_requests", "search_flights", "draft_booking"}
EFFECTS = {"draft_booking"}
LIMIT = P.StepLimit(5, "one search per request plus its draft")


def step(i, tool, args=None, deps=(), **over):
    s = {"id": i, "action": f"do {i}", "tool": tool, "args_json": json.dumps(args or {}),
         "depends_on": list(deps), "expected_result": "something",
         "outcome": {"kind": "field_present", "field": "id", "value": ""},
         "checkpoint": None, "status": "pending"}
    s.update(over)
    return s


def good():
    return {"version": 1, "steps": [
        step(1, "list_requests"),
        step(2, "search_flights", {"request": "$fill"}, [1]),
        step(3, "draft_booking", {"flight": "$fill"}, [2], outcome={"kind": "record_created", "field": "id", "value": ""}),
    ]}


class FakeTrace:
    def __init__(self):
        self.lines = []

    def event(self, kind, **f):
        self.lines.append({"type": kind, **f})

    def plan(self, version, plan, **f):
        self.lines.append({"type": "plan", "version": version, "plan": plan})

    def end(self, reason, detail=""):
        self.lines.append({"type": "end", "terminal_reason": reason, "detail": detail})


def check(plan, **kw):
    return P.validate_plan(plan, TOOLS, kw.pop("limit", LIMIT), kw.pop("effects", EFFECTS), **kw)


class ValidatorTest(unittest.TestCase):
    def assertProblem(self, plan, text, **kw):
        problems = check(plan, **kw)
        self.assertTrue(any(text in p for p in problems), f"{text!r} not in {problems}")

    def test_valid_plan(self):
        self.assertEqual(check(good()), [])

    def test_schema_properties_match_validator_keys(self):
        item = P.load_schema()["properties"]["steps"]["items"]
        self.assertEqual(set(item["properties"]), P._STEP_KEYS)

    def test_unknown_tool(self):
        p = good(); p["steps"][0]["tool"] = "book_everything"
        self.assertProblem(p, "does not exist")

    def test_forward_and_self_dependency(self):
        p = good(); p["steps"][0]["depends_on"] = [2]
        self.assertProblem(p, "no forward dependencies")
        p = good(); p["steps"][1]["depends_on"] = [2]
        self.assertProblem(p, "not earlier")

    def test_missing_dependency_target(self):
        p = good(); p["steps"][1]["depends_on"] = [0]
        self.assertProblem(p, "does not exist")

    def test_outcome_must_be_testable(self):
        p = good(); p["steps"][0]["outcome"]["kind"] = "looks_fine"
        self.assertProblem(p, "outcome kind")
        p = good(); p["steps"][0]["outcome"] = {"kind": "count_at_least", "field": "items", "value": "many"}
        self.assertProblem(p, "whole number")
        p = good(); del p["steps"][0]["outcome"]
        self.assertProblem(p, "missing outcome")
        p = good(); p["steps"][0]["outcome"]["field"] = " "
        self.assertProblem(p, "result field")
        p = good(); p["steps"][0]["outcome"] = {"kind": "status_equals", "field": "status_equals", "value": "pending"}
        self.assertProblem(p, "is an outcome kind")
        p = good(); p["steps"][0]["outcome"] = {"kind": "status_equals", "field": "status", "value": "pending"}
        self.assertEqual(check(p), [])

    def test_step_limit(self):
        p = good()
        self.assertProblem(p, "over the limit of 2", limit=P.StepLimit(2, "short"))
        with self.assertRaises(ValueError):
            P.StepLimit(3, "  ")

    def test_fill_without_dependency(self):
        p = good(); p["steps"][1]["depends_on"] = []
        self.assertProblem(p, "depends_on is empty")

    def test_nested_fill_counts(self):
        p = good(); p["steps"][1]["args_json"] = json.dumps({"q": {"ids": ["$fill"]}})
        self.assertEqual(check(p), [])

    def test_dependency_that_reads_nothing(self):
        p = good(); p["steps"][1]["args_json"] = json.dumps({"request": "R1"})
        self.assertProblem(p, "reads nothing")

    def test_orphan_step(self):
        p = good(); p["steps"][1]["args_json"] = "{}"; p["steps"][1]["depends_on"] = []
        p["steps"][2]["depends_on"] = []; p["steps"][2]["args_json"] = "{}"
        self.assertProblem(p, "step 1: orphan")
        self.assertProblem(p, "step 2: orphan")

    def test_nonfinal_effect_result_must_be_used(self):
        p = {"version": 1, "steps": [step(1, "draft_booking", {"r": "A"}), step(2, "draft_booking", {"r": "B"})]}
        self.assertProblem(p, "step 1: orphan")

    def test_ids_in_order_and_status_pending(self):
        p = good(); p["steps"][1]["id"] = 5
        self.assertProblem(p, "id must be 2")
        p = good(); p["steps"][0]["status"] = "done"
        self.assertProblem(p, "status must be pending")
        self.assertEqual(check(p, require_pending=False), [])

    def test_bad_args_and_shape(self):
        p = good(); p["steps"][0]["args_json"] = "{not json"
        self.assertProblem(p, "JSON object")
        p = good(); p["steps"][0]["args_json"] = "[1]"
        self.assertProblem(p, "JSON object")
        p = good(); p["steps"][0]["extra"] = 1
        self.assertProblem(p, "unexpected extra")
        self.assertProblem({"version": 1}, "exactly")
        self.assertProblem({"version": 0, "steps": good()["steps"]}, "version")
        self.assertProblem({"version": 1, "steps": []}, "non-empty")
        self.assertProblem("plan", "exactly")

    def test_does_not_mutate(self):
        p = good(); before = copy.deepcopy(p)
        check(p)
        self.assertEqual(p, before)


class ReplanBoundTest(unittest.TestCase):
    def run_obtain(self, plans, bound=P.REPLAN_BOUND):
        seen, trace = [], FakeTrace()
        it = iter(plans)

        def propose(problems):
            seen.append(problems)
            return next(it)

        result = P.obtain_plan(propose, lambda pl: check(pl), trace, bound)
        return result, seen, trace

    def test_valid_first_time_is_logged_before_any_call(self):
        result, seen, trace = self.run_obtain([good()])
        self.assertTrue(result.ok)
        self.assertEqual((result.attempts, seen), (1, [[]]))
        self.assertEqual([l["type"] for l in trace.lines], ["plan_check", "plan"])

    def test_planner_that_always_writes_an_invalid_plan(self):
        bad = good(); bad["steps"][0]["tool"] = "nope"
        result, seen, trace = self.run_obtain([bad] * 5)
        self.assertFalse(result.ok)
        self.assertIsNone(result.plan)
        self.assertEqual(result.attempts, P.REPLAN_BOUND)
        self.assertEqual(len(seen), P.REPLAN_BOUND)           # stopped at the bound, not 5
        end = trace.lines[-1]
        self.assertEqual((end["type"], end["terminal_reason"]), ("end", "plan_rejected"))
        self.assertIn("does not exist", end["detail"])
        self.assertNotIn("plan", [l["type"] for l in trace.lines])   # no plan logged, so no step runs

    def test_rewrite_gets_the_problems_and_can_succeed(self):
        bad = good(); bad["steps"][0]["tool"] = "nope"
        result, seen, trace = self.run_obtain([bad, good()])
        self.assertTrue(result.ok)
        self.assertEqual(result.attempts, 2)
        self.assertEqual(seen[0], [])
        self.assertTrue(any("does not exist" in p for p in seen[1]))
        self.assertEqual([l["valid"] for l in trace.lines if l["type"] == "plan_check"], [False, True])

    def test_bound_must_be_positive(self):
        with self.assertRaises(ValueError):
            P.obtain_plan(lambda p: good(), lambda p: [], FakeTrace(), 0)


if __name__ == "__main__":
    unittest.main()
