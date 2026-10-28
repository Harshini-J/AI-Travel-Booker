"""The executor on fake tools and a fake reviser. No tokens, no sandbox."""

import json
import unittest

from agent import executor as E
from agent import reviser as R
from agent.reviser import Failure
from tests.test_plan_validator import FakeTrace, step
from tests.test_reviser import validate


class RecordingTrace(FakeTrace):
    """FakeTrace plus the lines the executor writes."""

    def tool_call(self, n, call, result, plan_step=None, **f):
        self.lines.append({"type": "tool_call", "step": n, "name": call["name"], "input": call["input"],
                           "output": result, "plan_step": plan_step})

    def kinds(self):
        return [l["type"] for l in self.lines]


def plan3():
    """Step 1 lists, step 2 searches for what 1 found, step 3 drafts from 2."""
    return {"version": 1, "steps": [
        step(1, "list_requests", {"flight": "SYN-FL-LH431-20261110"},
             outcome={"kind": "count_at_least", "field": "passengers", "value": "1"}),
        step(2, "search_flights", {"request": "$fill"}, [1],
             outcome={"kind": "count_at_least", "field": "flights", "value": "1"}),
        step(3, "draft_booking", {"flight": "$fill"}, [2],
             outcome={"kind": "record_created", "field": "id", "value": ""}),
    ]}


class Tools:
    """Fake registry: each tool returns a canned result, and calls are kept."""

    def __init__(self, **results):
        self.results, self.calls = results, []

    def __call__(self, name, args):
        self.calls.append((name, args))
        out = self.results[name]
        if isinstance(out, Exception):
            raise out
        return out(args) if callable(out) else out


GOOD = dict(list_requests={"passengers": ["P1"]}, search_flights={"flights": ["F1"]},
            draft_booking={"id": "SYN-BK-9"})


def fill_with(values):
    """A filler that puts `values[step id]` into the step's "$fill" slots."""
    def fill(step_, args, results):
        return {k: (values[step_["id"]] if v == "$fill" else v) for k, v in args.items()}
    return fill


class RunTest(unittest.TestCase):
    def execute(self, plan=None, tools=None, trace=None, **kw):
        tools, trace = tools or Tools(**GOOD), trace or RecordingTrace()
        kw.setdefault("fill", fill_with({2: "P1", 3: "F1"}))
        ex = E.Executor(plan or plan3(), tools, trace, **kw)
        return ex, ex.run(), tools, trace

    def test_a_valid_plan_runs_in_order(self):
        ex, result, tools, trace = self.execute()
        self.assertTrue(result.ok)
        self.assertEqual([c[0] for c in tools.calls], ["list_requests", "search_flights", "draft_booking"])
        self.assertEqual(tools.calls[1][1], {"request": "P1"})
        self.assertEqual([s["status"] for s in result.plan["steps"]], ["done"] * 3)
        self.assertEqual(result.calls, 3)
        self.assertEqual([l["plan_step"] for l in trace.lines if l["type"] == "tool_call"], [1, 2, 3])
        self.assertNotIn("end", trace.kinds())  # the caller ends a finished run, not the executor

    def test_the_trace_records_what_was_filled_in(self):
        _, _, _, trace = self.execute()
        fills = [l for l in trace.lines if l["type"] == "fill"]
        self.assertEqual([(l["step"], l["filled"]) for l in fills], [(2, {"request": "P1"}), (3, {"flight": "F1"})])
        self.assertLess(trace.kinds().index("fill"), trace.kinds().index("tool_call", 1))  # before the call it fills

    def test_the_callers_plan_is_not_changed(self):
        plan = plan3()
        self.execute(plan)
        self.assertTrue(all(s["status"] == "pending" for s in plan["steps"]))

    def test_a_step_whose_outcome_fails_halts_the_run(self):
        tools = Tools(**{**GOOD, "search_flights": {"flights": []}})
        _, result, tools, trace = self.execute(tools=tools)
        self.assertFalse(result.ok)
        self.assertEqual(result.ended, E.STEP_OUTCOME_FAILED)
        self.assertEqual(trace.lines[-1]["terminal_reason"], E.STEP_OUTCOME_FAILED)
        self.assertEqual([s["status"] for s in result.plan["steps"]], ["done", "failed", "pending"])
        self.assertEqual(len(tools.calls), 2)  # step 3 never ran

    def test_outcome_kinds(self):
        for outcome, result, expected in (
                ({"kind": "field_present", "field": "id", "value": ""}, {"id": "x"}, True),
                ({"kind": "field_present", "field": "id", "value": ""}, {}, False),
                ({"kind": "status_equals", "field": "status", "value": "pending"}, {"status": "pending"}, True),
                ({"kind": "status_equals", "field": "status", "value": "pending"}, {"status": "confirmed"}, False),
                ({"kind": "record_created", "field": "id", "value": ""}, {"id": "SYN-BK-1"}, True),
                ({"kind": "record_created", "field": "id", "value": ""}, {"id": ""}, False),
                ({"kind": "count_at_least", "field": "$", "value": "2"}, ["a", "b"], True),
                ({"kind": "count_at_least", "field": "$", "value": "2"}, ["a"], False)):
            self.assertEqual(E.evaluate_outcome(outcome, result)[0], expected, (outcome, result))

    def test_a_tool_error_halts_with_a_named_reason(self):
        tools = Tools(**{**GOOD, "search_flights": ValueError("boom")})
        _, result, _, trace = self.execute(tools=tools)
        self.assertEqual(result.ended, E.STEP_ERROR)
        self.assertEqual(result.plan["steps"][1]["status"], "failed")
        self.assertIn("ValueError", trace.lines[-1]["detail"])
        self.assertNotIn("boom", trace.lines[-1]["detail"])

    def test_a_retryable_error_is_retried_once(self):
        state = {"n": 0}

        def flaky(args):
            state["n"] += 1
            if state["n"] == 1:
                raise TimeoutError("slow")
            return {"flights": ["F1"]}

        _, result, tools, _ = self.execute(tools=Tools(**{**GOOD, "search_flights": flaky}),
                                           retryable=(TimeoutError,))
        self.assertTrue(result.ok)
        self.assertEqual([c[0] for c in tools.calls].count("search_flights"), 2)

    def test_an_error_that_is_not_retryable_is_not_retried(self):
        tools = Tools(**{**GOOD, "search_flights": TimeoutError("slow")})
        _, result, tools, _ = self.execute(tools=tools)
        self.assertEqual(result.ended, E.STEP_ERROR)
        self.assertEqual([c[0] for c in tools.calls].count("search_flights"), 1)

    def test_a_fill_with_no_filler_halts(self):
        _, result, tools, _ = self.execute(fill=None)
        self.assertEqual(result.ended, E.FILL_FAILED)
        self.assertEqual(len(tools.calls), 1)

    def test_an_index_field_on_a_list_result_means_the_list(self):
        for field in ("[0]", "[]", "$[0]", "", "''", '""'):
            self.assertEqual(E.evaluate_outcome({"kind": "field_present", "field": field, "value": ""}, ["F1"]),
                             (True, f"{field!r} is present"))
            self.assertTrue(E.evaluate_outcome({"kind": "count_at_least", "field": field, "value": "1"}, ["F1"])[0])
        self.assertFalse(E.evaluate_outcome({"kind": "field_present", "field": "[0]", "value": ""}, [])[0])
        self.assertFalse(E.evaluate_outcome({"kind": "field_present", "field": "[0]", "value": ""}, {"a": 1})[0])

    def test_a_step_that_repeats_an_earlier_steps_call_is_refused_and_not_made(self):
        two_drafts = {"version": 1, "steps": [
            step(1, "list_requests", {"flight": "SYN-FL-LH431-20261110"},
                 outcome={"kind": "count_at_least", "field": "passengers", "value": "1"}),
            step(2, "draft_booking", {"flight": "$fill"}, [1], outcome={"kind": "record_created", "field": "id", "value": ""}),
            step(3, "draft_booking", {"flight": "$fill"}, [1], outcome={"kind": "record_created", "field": "id", "value": ""}),
        ]}
        ex, result, tools, trace = self.execute(plan=two_drafts, fill=fill_with({2: "F1", 3: "F1"}))
        self.assertEqual(result.ended, E.OFF_PLAN_CALL)
        self.assertEqual([c[0] for c in tools.calls], ["list_requests", "draft_booking"])
        self.assertIn("step 2 already made", result.off_plan[-1]["reason"])
        self.assertIn("off_plan", trace.kinds())

    def test_two_drafts_for_different_records_are_both_made(self):
        two_drafts = {"version": 1, "steps": [
            step(1, "list_requests", {"flight": "SYN-FL-LH431-20261110"},
                 outcome={"kind": "count_at_least", "field": "passengers", "value": "1"}),
            step(2, "draft_booking", {"flight": "$fill"}, [1], outcome={"kind": "record_created", "field": "id", "value": ""}),
            step(3, "draft_booking", {"flight": "$fill"}, [1], outcome={"kind": "record_created", "field": "id", "value": ""}),
        ]}
        _, result, tools, _ = self.execute(plan=two_drafts, fill=fill_with({2: "F1", 3: "F2"}))
        self.assertTrue(result.ok)
        self.assertEqual(len([c for c in tools.calls if c[0] == "draft_booking"]), 2)

    def test_made_args_lists_the_calls_already_made_to_a_tool(self):
        ex = E.Executor(plan3(), Tools(**GOOD), RecordingTrace(), fill=fill_with({2: "REQ", 3: "F1"}))
        ex.run()
        self.assertEqual(ex.made_args("draft_booking"), [{"flight": "F1"}])
        self.assertEqual(ex.made_args("nothing"), [])

    def test_a_run_bound_in_a_tool_propagates_and_is_not_a_step_error(self):
        class Bound(RuntimeError):
            agent_bound = True

        tools = Tools(**{**GOOD, "search_flights": Bound("agent_tool_limit")})
        with self.assertRaises(Bound):
            self.execute(tools=tools)

    def test_a_run_bound_in_the_filler_propagates_and_is_not_a_fill_failure(self):
        class Bound(RuntimeError):
            agent_bound = True

        def limited(*a):
            raise Bound("agent_token_limit")
        with self.assertRaises(Bound):
            self.execute(fill=limited)

    def test_a_filler_that_raises_halts(self):
        def broken(*a):
            raise RuntimeError("model down")
        _, result, _, _ = self.execute(fill=broken)
        self.assertEqual(result.ended, E.FILL_FAILED)


class GateTest(unittest.TestCase):
    def setUp(self):
        self.trace = RecordingTrace()
        self.ex = E.Executor(plan3(), Tools(**GOOD), self.trace)

    def test_the_planned_call_goes_ahead(self):
        self.assertTrue(self.ex.gate("list_requests", {"flight": "SYN-FL-LH431-20261110"}).allowed)
        self.assertEqual(self.trace.lines, [])

    def test_off_plan_calls_are_refused_and_traced(self):
        for tool, args in (("draft_booking", {"flight": "x"}),                 # a later step's tool
                           ("get_policy", {}),                                  # a tool nowhere in the plan
                           ("list_requests", {"flight": "SYN-FL-OTHER"}),      # the right tool, changed args
                           ("list_requests", {"flight": "SYN-FL-LH431-20261110", "extra": 1})):
            verdict = self.ex.gate(tool, args)
            self.assertFalse(verdict.allowed, (tool, args))
        self.assertEqual(self.trace.kinds(), ["off_plan"] * 4)
        self.assertEqual(len(self.ex.refused), 4)
        self.assertEqual(self.trace.lines[1]["tool"], "get_policy")

    def test_a_fill_slot_takes_any_value_but_the_rest_is_fixed(self):
        self.ex.plan["steps"][0]["status"] = "done"
        self.assertTrue(self.ex.gate("search_flights", {"request": "anything"}).allowed)
        self.assertFalse(self.ex.gate("search_flights", {"request": None}).allowed)
        self.assertFalse(self.ex.gate("search_flights", {"other": "x"}).allowed)

    def test_no_call_is_allowed_once_the_plan_is_done(self):
        for s in self.ex.plan["steps"]:
            s["status"] = "done"
        self.assertFalse(self.ex.gate("list_requests", {}).allowed)

    def test_a_filler_that_goes_off_the_plan_halts_the_run(self):
        def wander(step_, args, results):
            return {"request": "P1", "also": "SYN-TRV-0001"}   # an argument the plan never had
        ex = E.Executor(plan3(), Tools(**GOOD), self.trace, fill=wander)
        result = ex.run()
        self.assertEqual(result.ended, E.OFF_PLAN_CALL)
        self.assertEqual(len(result.off_plan), 1)
        self.assertEqual([c for c in ex.call_tool.calls if c[0] != "list_requests"], [])  # never made


class CheckpointTest(unittest.TestCase):
    """A plan whose first step lists passengers and whose checkpoint counts the draft steps."""

    def plan(self):
        p = {"version": 1, "steps": [
            step(1, "list_requests", checkpoint="passenger_count",
                 outcome={"kind": "count_at_least", "field": "passengers", "value": "1"}),
            step(2, "search_flights", {"request": "$fill"}, [1],
                 outcome={"kind": "count_at_least", "field": "flights", "value": "1"}),
            step(3, "draft_booking", {"flight": "$fill"}, [2],
                 outcome={"kind": "record_created", "field": "id", "value": ""}),
        ]}
        return p

    def tools(self, passengers):
        return Tools(list_requests={"passengers": passengers}, search_flights={"flights": ["F1"]},
                     draft_booking={"id": "SYN-BK-9"})

    def test_a_passing_checkpoint_lets_the_plan_run_on(self):
        trace = RecordingTrace()
        ex = E.Executor(self.plan(), self.tools(["P1"]), trace, fill=fill_with({2: "P1", 3: "F1"}))
        result = ex.run()
        self.assertTrue(result.ok)
        self.assertEqual([l["passed"] for l in trace.lines if l["type"] == "checkpoint"], [True])

    def test_a_failed_checkpoint_gives_a_revised_plan_which_then_runs(self):
        trace = RecordingTrace()
        seen = {}

        def revise(plan, failure, used):
            seen.update(plan=plan, failure=failure, used=used)
            kept = dict(plan["steps"][0], checkpoint="passenger_count")
            search = lambda i: step(i, "search_flights", {"request": "$fill"}, [1],
                                    outcome={"kind": "count_at_least", "field": "flights", "value": "1"})
            draft = lambda i: step(i, "draft_booking", {"flight": "$fill"}, [i - 1],
                                   outcome={"kind": "record_created", "field": "id", "value": ""})
            new = {"version": 2, "steps": [kept, search(2), draft(3), search(4), draft(5)]}
            return R.RevisionResult(True, new, 1, [], used + 1)

        ex = E.Executor(self.plan(), self.tools(["P1", "P2"]), trace, revise=revise,
                        fill=lambda s, a, r: {k: (f"P{s['id']}" if v == "$fill" else v) for k, v in a.items()})
        result = ex.run()
        self.assertEqual(seen["failure"].checkpoint, "passenger_count")
        self.assertEqual(seen["plan"]["steps"][0]["status"], "done")  # the step that ran stays done
        self.assertEqual((result.plan["version"], result.revisions_used, result.ok), (2, 1, True))
        self.assertEqual([s["tool"] for s in result.plan["steps"]],
                         ["list_requests"] + ["search_flights", "draft_booking"] * 2)
        self.assertEqual(result.calls, 5)  # step 1 was not run again

    def test_a_failed_checkpoint_with_no_reviser_ends_the_run(self):
        result = E.Executor(self.plan(), self.tools(["P1", "P2"]), RecordingTrace(),
                            fill=fill_with({2: "P1", 3: "F1"})).run()
        self.assertEqual(result.ended, E.CHECKPOINT_FAILED)
        self.assertFalse(result.ok)

    def test_a_revision_that_cannot_be_made_ends_the_run_with_its_reason(self):
        trace = RecordingTrace()
        propose = lambda plan, failure, problems: {}
        revise = lambda plan, failure, used: R.obtain_revision(plan, failure, propose, validate, trace, used)
        result = E.Executor(self.plan(), self.tools(["P1", "P2"]), trace, revise=revise).run()
        self.assertEqual(result.ended, "plan_rejected")
        self.assertEqual(trace.lines[-1]["terminal_reason"], "plan_rejected")

    def test_the_revision_bound_is_per_run(self):
        trace = RecordingTrace()
        revise = lambda plan, failure, used: R.obtain_revision(plan, failure, lambda *a: {}, validate, trace, used)
        result = E.Executor(self.plan(), self.tools(["P1", "P2"]), trace, revise=revise,
                            revisions_used=R.REVISION_BOUND).run()
        self.assertEqual(result.ended, R.REVISION_BOUND_REACHED)


if __name__ == "__main__":
    unittest.main()
