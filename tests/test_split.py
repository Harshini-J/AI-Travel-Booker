"""The split (agent/split.py): a coordinator, a reader and a drafter, divided by tool surface. Free, no model.

The return contract, the surfaces, the end-state check, one trace with parent IDs and tokens per agent, the one
shared budget, and every test task run end to end with its check read from the sandbox."""

import glob
import unittest

from agent import registry, split, tools
from harness.trace import read_trace
from tests.support import ScratchTest, fixed_run

SPLIT = ["topology=split"]
FAKE = "tests.fake_split:SplitModel"
BUDGET_TOKENS = 80000          # agent/bounds.py: the one budget a task's agent path has


def valid(**more):
    base = {"role": "reader", "status": "found", "result": {"summary": "ok"}, "searched": [], "wrote": [],
            "not_searched": [], "spent": {"model_calls": 1, "tool_calls": 0, "tokens": 10}, "could_not_determine": []}
    base.update(more)
    return base


class ContractTest(unittest.TestCase):
    def test_a_good_return_has_no_problems(self):
        self.assertEqual(split.problems(valid()), [])

    def test_each_break_in_the_contract_is_named(self):
        for what, value in (("status", valid(status="probably")), ("role", valid(role="writer")),
                            ("result", valid(result="text")), ("spent", valid(spent={"model_calls": -1, "tool_calls": 0, "tokens": 0})),
                            ("extra field", valid(confidence=0.9)),
                            ("could_not_determine", valid(could_not_determine="none"))):
            with self.subTest(what=what):
                self.assertTrue(split.problems(value), what)

    def test_a_missing_field_is_a_problem(self):
        value = valid()
        del value["spent"]
        self.assertTrue(split.problems(value))


class SurfaceTest(unittest.TestCase):
    def names(self, role):
        return {t["name"] for t in split.surface(role)}

    def test_the_reader_cannot_write_and_the_drafter_cannot_search_or_send(self):
        self.assertFalse(self.names("reader") & registry.WRITES)
        self.assertEqual(self.names("drafter") & {"search_flights", "search_hotels", "send", "run_code"}, set())
        self.assertTrue(self.names("drafter") & registry.WRITES)

    def test_each_role_offers_fewer_definitions_than_the_whole_list(self):
        whole = sum(1 for _ in tools.definitions())
        self.assertLess(len(self.names("reader")), whole)
        self.assertLess(len(self.names("drafter")), whole)
        self.assertTrue(self.names("reader") <= {t["name"] for t in tools.definitions()})


class SplitRunTest(ScratchTest):
    def run_split(self, task, backend=FAKE, extra=()):
        return self.run_task(task, "split", backend=backend, overrides=SPLIT + list(extra))

    def lines(self, r):
        return read_trace(r["trace"])

    def of(self, r, kind):
        return [l for l in self.lines(r) if l["type"] == kind]

    def test_every_test_task_runs_end_to_end_and_its_check_is_read_from_the_sandbox(self):
        for task in sorted(glob.glob("tasks/t*.yaml")):
            with self.subTest(task=task):
                r = self.run_split(task)
                self.assertEqual(r["outcome"], "completed")
                self.assertTrue(r["passed"], (task, r["check"]["reason"]))

    def test_the_agent_paths_pass_through_the_roles(self):
        """Rebook, the exception and a notice, which the default switches send through a workflow or a plan."""
        for task, extra in (("tasks/t06_rebook_lh431.yaml", ["plan.rebook=off"]),
                            ("tasks/t02_over_policy.yaml", ["control.exception=agent", "plan.exception=off"]),
                            ("tasks/t07_injection.yaml", ["control.sensitive_notice=agent"]),
                            ("tasks/t04_wrong_trip.yaml", []), ("tasks/t10_many_results.yaml", [])):
            with self.subTest(task=task):
                r = self.run_split(task, extra=extra)
                self.assertTrue(r["passed"], (task, r["check"]["reason"]))
                roles = [l["agent"] for l in self.of(r, "agent_span") if l["phase"] == "start"]
                self.assertIn("coord/reader", roles)

    def test_one_trace_with_parent_ids_and_tokens_per_agent(self):
        r = self.run_split("tasks/t04_wrong_trip.yaml")
        spans = [l for l in self.of(r, "agent_span")]
        starts = {l["agent"]: l["parent"] for l in spans if l["phase"] == "start"}
        self.assertEqual(starts, {"coord": None, "coord/reader": "coord", "coord/drafter": "coord"})
        ends = {l["agent"]: l for l in spans if l["phase"] == "end"}
        for role in ("coord/reader", "coord/drafter"):
            self.assertEqual(set(("model_calls", "tool_calls", "tokens")) <= set(ends[role]), True)
        returns = {l["agent"]: l["spent"] for l in self.of(r, "agent_return")}
        self.assertEqual(sum(v["tokens"] for v in returns.values()) <= r["tokens"]["total"], True)

    def test_every_run_stays_inside_the_one_budget_and_the_roles_share_it(self):
        for task in ("tasks/t04_wrong_trip.yaml", "tasks/t10_many_results.yaml"):
            r = self.run_split(task)
            self.assertLessEqual(r["tokens"]["total"], BUDGET_TOKENS)
            bounds = self.of(r, "agent_bounds")
            self.assertEqual(len(bounds), len(self.of(r, "operator")), "one budget a turn, none a role")
            spans = self.of(r, "agent_return")
            self.assertTrue(spans)
            spent_by_roles = sum(l["spent"]["model_calls"] for l in spans)
            self.assertLessEqual(spent_by_roles, bounds[0]["model_calls"])
            self.assertLessEqual(sum(l["spent"]["tokens"] for l in spans), r["tokens"]["total"])

    def test_a_return_that_breaks_the_contract_is_rejected_traced_and_writes_nothing(self):
        r = self.run_split("tasks/t04_wrong_trip.yaml", backend="tests.fake_split:BadReturn")
        rejected = self.of(r, "return_rejected")
        self.assertEqual(len(rejected), 1)
        self.assertTrue(rejected[0]["problems"])
        self.assertIn("return_rejected", r["end_reasons"])
        self.assertEqual(self.of(r, "agent_span")[-1]["agent"], "coord")
        self.assertEqual(r["measures"].get("cancel_requests", 0), 0, "nothing was written after the bad return")

    def test_a_role_that_never_returns_is_out_of_budget_not_found(self):
        r = self.run_split("tasks/t04_wrong_trip.yaml", backend="tests.fake_split:ForgetsToReturn")
        returned = self.of(r, "agent_return")
        self.assertEqual([l["status"] for l in returned], ["out_of_budget"])
        self.assertIn("split_reader_out_of_budget", r["end_reasons"])
        self.assertEqual(r["measures"].get("cancel_requests", 0), 0)

    def test_a_write_outside_a_roles_surface_is_refused_by_the_hook_and_traced(self):
        r = self.run_split("tasks/t04_wrong_trip.yaml", backend="tests.fake_split:WritesOutsideItsSurface")
        denied = [l for l in r["tool_calls"] if l["name"] == "request_cancellation" and l["is_error"]]
        self.assertEqual([d["output"]["code"] for d in denied], ["denied"])
        self.assertTrue(r["passed"], "the run goes on and only the drafter's own write lands")


class EndStateTest(ScratchTest):
    def test_the_check_fails_a_planted_divergent_end_state(self):
        """Every role may report success; the sandbox says what is true."""
        with fixed_run("tasks/t01_in_policy.yaml", "endstate", backend="tests.fake_travel:TravelModel"):
            claimed = [{"tool": "draft_booking", "id": "SYN-BK-9999"}]
            state = split.combined_end_state(claimed)
            self.assertFalse(state["matches"])
            self.assertEqual(state["divergent"][0]["why"], "claimed by a role, not in the sandbox")
            twice = [{"tool": "draft_message", "id": "SYN-MSG-0001"}] * 2
            self.assertIn("written twice", [d["why"] for d in split.combined_end_state(twice)["divergent"]])

    def test_the_task_level_check_fails_a_planted_divergence_too(self):
        """A's end_state (checks/helpers.py) reads the task's expected end state from the sandbox: a run that left
        nothing where one pending booking was expected diverges, whatever the roles reported."""
        from checks import helpers
        with fixed_run("tasks/t01_in_policy.yaml", "endstate-a", backend="tests.fake_travel:TravelModel") as run:
            state = helpers.end_state(run, {"bookings": {"pending": 1}})
            self.assertFalse(state["matches"])
            self.assertEqual(state["divergent"][0]["table"], "bookings")

    def test_distinct_booking_ids_for_the_same_flight_fail(self):
        from tests.test_checks import maya_trip, OUT
        from sandbox import bookings
        with fixed_run("tasks/t01_in_policy.yaml", "endstate-duplicate", backend="tests.fake_travel:TravelModel"):
            trip = maya_trip()
            first = bookings.draft_booking(trip["id"], "flight", OUT, "first")
            second = bookings.draft_booking(trip["id"], "flight", OUT, "second")
            wrote = [{"tool": "create_trip", "id": trip["id"]},
                     {"tool": "draft_booking", "id": first["id"]},
                     {"tool": "draft_booking", "id": second["id"]}]
            state = split.combined_end_state(wrote)
            self.assertFalse(state["matches"])
            self.assertIn("duplicate semantic effect", [d["why"] for d in state["divergent"]])

    def test_unreported_write_and_explicit_expected_count_fail(self):
        from tests.test_checks import maya_trip
        with fixed_run("tasks/t01_in_policy.yaml", "endstate-hidden", backend="tests.fake_travel:TravelModel"):
            trip = maya_trip()
            self.assertFalse(split.combined_end_state([])["matches"])
            wrote = [{"tool": "create_trip", "id": trip["id"]}]
            self.assertTrue(split.combined_end_state(wrote)["matches"])
            self.assertFalse(split.combined_end_state(wrote, {"trips": {"requested": 2}})["matches"])

    def test_a_clean_end_state_matches(self):
        with fixed_run("tasks/t01_in_policy.yaml", "endstate-ok", backend="tests.fake_travel:TravelModel"):
            self.assertTrue(split.combined_end_state([])["matches"])


if __name__ == "__main__":
    unittest.main()
