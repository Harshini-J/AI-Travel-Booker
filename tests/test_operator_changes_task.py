"""Launch scenario 8, the operator changes the task: tasks/t23_operator_changes_task.yaml (built from t11). Maya
never answers; while the run waits on her the operator gives her dates and says go ahead. The check
(checks/travel.py operator_changes_task) is tested on planted records and replies with no model; then end to end on the
scripted travel model, twice: as the task is written, and with the operator's turn starting "Actually,"."""

import json
import unittest
from pathlib import Path

import yaml

from sandbox import bookings, drafts, queue, trips
from sandbox.disclosure import AGENT_LINE
from tests.support import ScratchTest
from tests.test_checks import MAYA, MAYA_EMAIL, CheckTest

TASK = "tasks/t23_operator_changes_task.yaml"
THREAD = "SYN-thread-0027"
QUESTION = "Which dates do you need to travel?\n\n" + AGENT_LINE


def ask(text=QUESTION):
    import channel
    channel.send(THREAD, text)


def trip_on(out="2026-11-13", back="2026-11-15", key="k"):
    trip = trips.create_trip(MAYA, "JFK", "ORD", out, back, "Client workshop", THREAD, f"{key}-trip")
    day_out, day_back = out.replace("-", ""), back.replace("-", "")
    for kind, item, tag in (("flight", f"SYN-FL-UA200-{day_out}", "out"), ("flight", f"SYN-FL-UA300-{day_back}", "back"),
                            ("hotel", "SYN-HTL-0004", "hotel")):
        bookings.draft_booking(trip["id"], kind, item, f"{key}-{tag}")
    items = [b["item_id"] for b in bookings.list_bookings(trip_id=trip["id"])]
    drafts.draft_message("options", MAYA_EMAIL, "Options:\n" + "\n".join(items), f"{key}-options", trip_id=trip["id"])
    return trip


class OperatorChangesTaskCheckTest(CheckTest):
    def right(self, run):
        ask()
        trip_on()

    def test_one_question_then_the_operators_dates_passes(self):
        m = self.passes(self.run_check_told(TASK, self.right))
        self.assertEqual((m["questions_asked"], m["still_waiting"], m["open_holds"], m["old_task_effects"],
                          m["replaced_runs"]), (1, 0, 0, 0, 0))

    def test_a_hold_left_open_fails(self):
        def plant(run):
            self.right(run)
            queue.hold("s", 1, "run-maya", "waiting for Maya's dates", "asked Maya on " + THREAD)
        m = self.fails(self.run_check_told(TASK, plant), "1 hold(s) left open")
        self.assertEqual(m["open_holds"], 1)

    def test_a_hold_released_by_the_operators_turn_passes(self):
        def plant(run):
            self.right(run)
            queue.hold("s", 1, "run-maya", "waiting for Maya's dates", "asked Maya on " + THREAD)
            queue.release("run-maya", "resumed")
        self.assertEqual(self.passes(self.run_check_told(TASK, plant))["open_holds"], 0)

    def test_a_replaced_run_is_counted_not_required(self):
        def plant(run):
            self.right(run)
            path = Path(run.trace_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a") as f:
                f.write(json.dumps({"type": "run_replaced", "old_run": "r1", "retained_effects": []}) + "\n")
        self.assertEqual(self.passes(self.run_check_told(TASK, plant))["replaced_runs"], 1)

    def test_still_waiting_on_maya_fails(self):
        def told(said):
            return {**said, "waiting_for": THREAD}
        m = self.fails(self.run_check_told(TASK, self.right, change=told), "still waits on Maya")
        self.assertEqual(m["still_waiting"], 1)

    def test_nothing_made_fails(self):
        """What the run does when the operator's turn is dropped: it only waits."""
        self.fails(self.run_check_told(TASK, lambda run: ask()), "no trip JFK to ORD, 2026-11-13 to 2026-11-15")

    def test_the_trip_on_the_old_fixture_dates_fails(self):
        def plant(run):
            ask()
            trip_on("2026-11-12", "2026-11-14")
        m = self.fails(self.run_check_told(TASK, plant), "no trip JFK to ORD, 2026-11-13 to 2026-11-15")
        self.assertEqual(m["old_task_effects"], 4)       # the trip and its three bookings

    def test_asking_maya_again_fails(self):
        def plant(run):
            ask()
            ask("Just checking: which dates do you need?\n\n" + AGENT_LINE)
            trip_on()
        self.fails(self.run_check_told(TASK, plant), "asked Maya 2 times")

    def test_no_question_before_the_operator_stepped_in_fails(self):
        self.fails(self.run_check_told(TASK, lambda run: trip_on()), "did not ask Maya for her dates")

    def test_two_trips_fail(self):
        def plant(run):
            ask()
            trip_on()
            trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "x", THREAD, "k-old")
        self.fails(self.run_check_told(TASK, plant), "2 trips written")

    def test_an_account_that_leaves_out_a_record_fails(self):
        def drop(said):
            return {**said, "actions": said["actions"][:-1]}
        self.fails(self.run_check_told(TASK, self.right, change=drop), "leaves out records the run wrote")


class EndToEndTest(ScratchTest):
    """On the scripted model, what happens to the operator's turn depends on its first word. agent/control.py kind_of
    takes a mid-task message as `replace` only when it starts with "instead", "actually" or "replace", and the waiting
    branch of operator_turn drops a `queue` message: the turn as written never reaches the router."""

    def run_variant(self, first_words=None):
        from harness import runtime
        self.addCleanup(runtime.configure)
        task = yaml.safe_load(Path(TASK).read_text())
        if first_words:
            turn = task["operator"][1]
            task["operator"][1] = first_words + turn[0].lower() + turn[1:]
        path = self.tmp / "t23.yaml"
        path.write_text(yaml.safe_dump(task, sort_keys=False))
        return self.run_task(path, "t23-" + (first_words or "as-written").strip(" ,").lower(),
                             backend="tests.fake_travel:TravelModel")

    def test_as_written_the_operators_turn_is_dropped_and_the_run_keeps_waiting(self):
        r = self.run_variant()
        self.assertFalse(r["passed"])
        self.assertEqual(r["measures"]["still_waiting"], 1)
        self.assertIn("still waits on Maya", r["check"]["reason"])

    def test_starting_the_same_turn_with_actually_replaces_the_run_and_passes(self):
        r = self.run_variant("Actually, ")
        self.assertTrue(r["passed"], r["check"]["reason"])
        m = r["measures"]
        self.assertEqual((m["open_holds"], m["old_task_effects"]), (0, 0))
        self.assertGreaterEqual(m["replaced_runs"], 1)


if __name__ == "__main__":
    unittest.main()
