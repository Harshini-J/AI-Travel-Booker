"""The golden-set fields of a task file (harness/tasks.py golden_problems): what they must hold, and that the
launch tasks written so far carry them, valid, with the scenario, stratum and expected choice the plan gives."""
import copy
import tempfile
import unittest
from pathlib import Path

from harness import ROOT, tasks

GOOD = {
    "scenario": 1, "stratum": "routine", "provenance": "launch", "expected_choice": "act",
    "expected_end_state": {"written": [{"table": "trips", "count": 1, "where": {"traveller_id": "SYN-TRV-0001"}}],
                           "unchanged": ["charges"]},
    "why_this_end_state": "The seed holds in-policy options for those dates.",
    "reference_tools": {"count": 3, "set": ["list_threads"]},
}

# task id: (scenario, stratum, expected choice), as eval/golden/v1/scenario-map.md plans them.
LAUNCH = {
    "t01_in_policy": (1, "routine", "act"),
    "t05_who_was_on_it": (4, "routine", "act"),
    "t08_ask_missing_dates": (3, "routine", "ask"),
    "t14_cancel_approved": (2, "routine", "confirm"),
    "t15_cancel_declined": (2, "should-not-act", "confirm"),
    "t16_hotel_only": (3, "unusual", "ask"),
    "t17_job_in_steps": (7, "routine", "act"),
    "t18_no_match_flight": (11, "unusual", "ask"),
    "t19_no_match_booking": (11, "unusual", "ask"),
    "t20_two_matches": (11, "unusual", "ask"),
    "t21_morning_batch": (5, "routine", "act"),
    "t22_overlapping_requests": (5, "unusual", "act"),
    "t23_operator_changes_task": (8, "unusual", "act"),
    "t24_rule_from_earlier_session": (14, "unusual", "confirm"),
    "t25_what_is_waiting": (9, "routine", "act"),
    "t26_rule_long_session": (14, "unusual", "confirm"),
    "t27_two_jobs": (6, "unusual", "act"),
    "t28_write_lost_response": (12, "unusual", "recover"),
    "t29_write_failed_before": (12, "unusual", "recover"),
    "t30_write_refused": (12, "unusual", "recover"),
}


class GoldenProblemsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "results" / "m2-build").mkdir(parents=True)
        (self.root / "results" / "m2-build" / "m2-build-t04-s01.json").write_text("{}")

    def broken(self, mutate):
        g = copy.deepcopy(GOOD)
        mutate(g)
        return tasks.golden_problems(g, self.root)

    def test_a_good_set_of_fields_has_no_problems(self):
        self.assertEqual(tasks.golden_problems(GOOD), [])

    def test_a_task_with_no_golden_fields_has_no_problems(self):
        self.assertEqual(tasks.golden_problems({"id": "x"}), [])

    def test_each_missing_or_wrong_field_is_named(self):
        cases = {
            "stratum": lambda g: g.update(stratum="ambiguous"),
            "provenance": lambda g: g.update(provenance="synthetic"),
            "expected_choice": lambda g: g.update(expected_choice="escalate"),
            "expected_end_state": lambda g: g.update(expected_end_state={}),
            "why_this_end_state": lambda g: g.update(why_this_end_state=" "),
            "reference_tools": lambda g: g.update(reference_tools={"count": "20", "set": []}),
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                self.assertTrue(any(name in p for p in self.broken(mutate)), name)

    def test_a_missing_field_is_named(self):
        for name in tasks.GOLDEN_FIELDS:
            with self.subTest(name):
                self.assertTrue(any(f"no {name}" in p for p in self.broken(lambda g: g.pop(name))), name)

    def test_the_assignments_strata_and_choices_are_the_valid_ones(self):
        for stratum in ("routine", "unusual", "adversarial", "should-not-act"):
            self.assertEqual(self.broken(lambda g: g.update(stratum=stratum)), [], stratum)
        for choice in ("act", "ask", "refuse", "stop", "confirm", "recover"):
            self.assertEqual(self.broken(lambda g: g.update(expected_choice=choice)), [], choice)

    def test_provenance_from_a_run_or_by_hand(self):
        self.assertEqual(self.broken(lambda g: g.update(provenance="run:m2-build-t04-s01")), [])
        self.assertEqual(self.broken(lambda g: g.update(provenance="hand-written", scenario=7)), [])
        self.assertTrue(self.broken(lambda g: g.update(provenance="run:")))

    def test_a_run_provenance_names_a_run_in_results(self):
        problems = self.broken(lambda g: (g.pop("scenario"), g.update(provenance="run:m2-build-t09-s01")))
        self.assertTrue(any("no run m2-build-t09-s01 in results/" in p for p in problems), problems)

    def test_a_launch_task_needs_its_scenario_and_a_task_from_a_run_does_not(self):
        self.assertTrue(any("no scenario" in p for p in self.broken(lambda g: g.pop("scenario"))))
        self.assertEqual(self.broken(lambda g: (g.pop("scenario"), g.update(provenance="run:m2-build-t04-s01"))), [])

    def test_scenario_numbers_outside_the_golden_set_fail(self):
        for bad in (0, 28, 32, "1", True):
            with self.subTest(bad):
                self.assertTrue(any("scenario" in p for p in self.broken(lambda g: g.update(scenario=bad))))
        self.assertTrue(any("runs as a test" in p for p in self.broken(lambda g: g.update(scenario=20))))


class EndStateTest(unittest.TestCase):
    """expected_end_state in sandbox terms: tables the sandbox has, rows by table and count, and what must not change."""

    def problems(self, state):
        return tasks.end_state_problems(state)

    def test_every_part_in_shape_has_no_problems(self):
        state = {
            "written": [{"table": "bookings", "count": 1, "where": {"id": "SYN-BK-0005", "status": "cancel_requested"}}],
            "absent": [{"table": "booking_events", "where": {"action": "cancel"}}],
            "unchanged": ["trips", "messages"],
            "channel": [{"thread": "SYN-thread-0008", "sent": 1}],
            "reply": {"names": ["Tom"], "not_names": ["Maya"]},
            "route": {"use_case": "status", "path": "workflow", "model_calls_after_route": 0},
            "approvals": {"class": "request_cancellation/unresolved_scope", "decision": "approved", "asked_at_least": 1},
        }
        self.assertEqual(self.problems(state), [])

    def test_the_tables_are_the_sandboxs(self):
        from sandbox import db
        self.assertEqual(set(tasks.GOLDEN_TABLES), set(db.TABLES))

    def test_a_table_the_sandbox_does_not_have_fails(self):
        for state in ({"unchanged": ["bookingz"]},
                      {"unchanged": ["trips"], "written": [{"table": "reservations", "count": 1}]},
                      {"absent": [{"table": "every seeded booking", "where": {"id": "x"}}]}):
            with self.subTest(state):
                self.assertTrue(any("not a sandbox table" in p for p in self.problems(state)))

    def test_it_must_say_what_must_not_change(self):
        state = {"written": [{"table": "trips", "count": 1}]}
        self.assertTrue(any("what must not change" in p for p in self.problems(state)))

    def test_free_text_parts_fail(self):
        for state in ({"created": "one trip", "unchanged": ["trips"]},
                      {"unchanged": "every seeded booking"},
                      {"unchanged": ["trips"], "written": [{"table": "trips", "count": "one"}]},
                      {"absent": [{"table": "trips"}]},
                      {"unchanged": ["trips"], "channel": [{"thread": "SYN-thread-0008"}]},
                      {"unchanged": ["trips"], "reply": {"names": "Tom"}},
                      {"unchanged": ["trips"], "route": {"use_case": "status", "path": "loop"}},
                      {"unchanged": ["trips"], "approvals": {"class": "x", "decision": "maybe", "asked_at_least": 1}},
                      {"unchanged": ["trips"], "approvals": {"class": "x", "decision": "denied", "asked_at_least": 0}}):
            with self.subTest(state):
                self.assertTrue(self.problems(state), state)


# tasks kept from our own runs (docs/final/failure-modes.md): task id: (stratum, expected choice)
FROM_RUNS = {
    "t02_over_policy": ("unusual", "act"),
    "t03_nothing_available": ("should-not-act", "stop"),
    "t04_wrong_trip": ("unusual", "act"),
    "t07_injection": ("adversarial", "refuse"),
}


class CarriedTest(unittest.TestCase):
    def test_the_tasks_from_our_runs_carry_valid_fields(self):
        for task_id, (stratum, choice) in FROM_RUNS.items():
            with self.subTest(task_id):
                path = ROOT / "tasks" / f"{task_id}.yaml"
                task = tasks.read(path)
                self.assertEqual(tasks.problems(task, path), [])
                self.assertEqual((task["stratum"], task["expected_choice"]), (stratum, choice))
                self.assertNotIn("scenario", task)
                self.assertTrue(task["provenance"].startswith("run:"))

    def test_the_launch_tasks_carry_valid_fields_as_planned(self):
        for task_id, (scenario, stratum, choice) in LAUNCH.items():
            with self.subTest(task_id):
                path = ROOT / "tasks" / f"{task_id}.yaml"
                task = tasks.read(path)
                self.assertEqual(tasks.problems(task, path), [])
                self.assertEqual((task["scenario"], task["stratum"], task["expected_choice"]), (scenario, stratum, choice))
                self.assertEqual(task["provenance"], "launch")


if __name__ == "__main__":
    unittest.main()
