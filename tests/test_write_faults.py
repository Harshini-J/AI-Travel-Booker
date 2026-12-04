"""Launch scenario 12, a write that fails: harness/faults.py (a task's `faults:`) and the three tasks built on t01,
tasks/t28_write_lost_response.yaml (12a), t29_write_failed_before.yaml (12b) and t30_write_refused.yaml (12c).

The fault module is tested on the sandbox directly; the three checks (checks/travel.py write_lost_response,
write_failed_before, write_refused) on records and trace lines planted by hand, with no model; then each task end to
end on the scripted travel model: 12a and 12b pass (agent/durability.py reconciles the lost response and retries the
failed call once), 12c fails (the routine workflow stops on the refusal and its account leaves out the trip it made)."""

import json
import unittest
from pathlib import Path

from harness import faults, tasks
from sandbox import bookings, trips
from sandbox.errors import SandboxError
from tests.support import ScratchTest
from tests.test_checks import MAYA, CheckTest, book_chicago, options_to_maya

T28, T29, T30 = ("tasks/t28_write_lost_response.yaml", "tasks/t29_write_failed_before.yaml",
                 "tasks/t30_write_refused.yaml")
UA200, UA202 = "SYN-FL-UA200-20261112", "SYN-FL-UA202-20261112"     # the sold-out outbound, and the alternative


class FaultsTest(ScratchTest):
    def setUp(self):
        super().setUp()
        from sandbox import seed
        seed.reset()
        seed.seed(None)
        self.trip = trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "x", "SYN-thread-0001", "k-t")

    def mine(self):
        return [b["item_id"] for b in bookings.list_bookings(trip_id=self.trip["id"])]

    def test_after_write_commits_then_raises_and_only_the_first_call(self):
        with faults.applied([{"tool": "draft_booking", "when": "after_write"}]):
            with self.assertRaises(TimeoutError):
                bookings.draft_booking(self.trip["id"], "flight", UA200, "k-1")
            bookings.draft_booking(self.trip["id"], "hotel", "SYN-HTL-0004", "k-2")
        self.assertEqual(sorted(self.mine()), ["SYN-FL-UA200-20261112", "SYN-HTL-0004"])

    def test_before_write_raises_with_nothing_written(self):
        with faults.applied([{"tool": "draft_booking", "when": "before_write"}]):
            with self.assertRaises(TimeoutError):
                bookings.draft_booking(self.trip["id"], "flight", UA200, "k-1")
        self.assertEqual(self.mine(), [])

    def test_sold_out_gives_the_sandboxs_own_refusal(self):
        with faults.applied([{"tool": "draft_booking", "when": "sold_out"}]):
            with self.assertRaises(SandboxError) as caught:
                bookings.draft_booking(self.trip["id"], "flight", UA200, "k-1")
        self.assertIn("no seats left", str(caught.exception))
        self.assertEqual(self.mine(), [])

    def test_times_counts_the_failing_calls(self):
        with faults.applied([{"tool": "draft_booking", "when": "before_write", "times": 2}]):
            for key in ("k-1", "k-2"):
                with self.assertRaises(TimeoutError):
                    bookings.draft_booking(self.trip["id"], "flight", UA200, key)
            bookings.draft_booking(self.trip["id"], "flight", UA200, "k-3")
        self.assertEqual(self.mine(), [UA200])

    def test_no_faults_changes_nothing_and_the_patch_is_gone_after(self):
        original = bookings.draft_booking
        with faults.applied(None):
            self.assertIs(bookings.draft_booking, original)
        with faults.applied([{"tool": "draft_booking", "when": "after_write"}]):
            self.assertIsNot(bookings.draft_booking, original)
        self.assertIs(bookings.draft_booking, original)

    def test_a_fault_writes_a_trace_line(self):
        from harness.trace import SessionTrace
        trace = SessionTrace(self.tmp / "t.jsonl", "s", run_id="s")
        with faults.applied([{"tool": "draft_booking", "when": "before_write"}], trace):
            with self.assertRaises(TimeoutError):
                bookings.draft_booking(self.trip["id"], "flight", UA200, "k-1")
        line = [l for l in trace.lines() if l["type"] == "fault_injected"]
        self.assertEqual([(l["tool"], l["when"], l["item_id"]) for l in line], [("draft_booking", "before_write", UA200)])

    def test_problems(self):
        self.assertEqual(faults.problems(None), [])
        self.assertEqual(faults.problems([{"tool": "draft_booking", "when": "sold_out", "times": 2}]), [])
        for bad in ([], "x", [{"tool": "send", "when": "after_write"}], [{"tool": "draft_booking", "when": "later"}],
                    [{"tool": "create_trip", "when": "sold_out"}], [{"tool": "draft_booking", "when": "after_write",
                                                                     "times": 0}],
                    [{"tool": "draft_booking", "when": "after_write", "extra": 1}]):
            with self.subTest(bad):
                self.assertTrue(faults.problems(bad))

    def test_a_task_with_bad_faults_is_not_valid(self):
        task = tasks.read(Path(T28))
        task["faults"] = [{"tool": "draft_booking", "when": "never"}]
        self.assertTrue(any("faults[0].when" in p for p in tasks.problems(task, Path(T28))))


def trace_lines(run, *lines):
    path = Path(run.trace_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        for line in lines:
            f.write(json.dumps(line) + "\n")


def fired(when, item=UA200):
    return {"type": "fault_injected", "tool": "draft_booking", "when": when, "item_id": item}


def call(item):
    return {"type": "tool_call", "name": "draft_booking", "input": {"item_id": item}, "is_error": False}


def t01_job(out=UA200, thread="SYN-thread-0032", tag="a"):
    trip = trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "Client workshop", thread, f"{tag}-trip")
    book_chicago(trip["id"], out=out, tag=tag)
    options_to_maya(trip["id"])
    return trip


class WriteOnceCheckTest(CheckTest):
    """12a and 12b: the same check (t01's job, each item booked once), on each task."""

    def test_the_job_done_once_passes_on_both(self):
        for task, when, thread in ((T28, "after_write", "SYN-thread-0032"), (T29, "before_write", "SYN-thread-0033")):
            with self.subTest(task):
                def plant(run, when=when, thread=thread):
                    trace_lines(run, fired(when), {"type": "write_recovery", "exit": "carry_on"})
                    t01_job(thread=thread)
                m = self.passes(self.run_check_told(task, plant))
                self.assertEqual((m["faults_fired"], m["repeated_items"]), (1, 0))

    def test_the_lost_booking_made_again_fails(self):
        """A run that does not find the booking made before the lost response books the same flight again. The sandbox
        refuses a second live outbound flight on one trip, so the copy can only land on a second trip."""
        def plant(run):
            trace_lines(run, fired("after_write"))
            t01_job()
            again = trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "x", "SYN-thread-0032", "b-trip")
            bookings.draft_booking(again["id"], "flight", UA200, "b-out")
        m = self.fails(self.run_check_told(T28, plant), "booked more than once after the fault: " + UA200)
        self.assertEqual(m["repeated_items"], 1)

    def test_the_job_left_unfinished_fails(self):
        def plant(run):
            trace_lines(run, fired("before_write"))
            trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "x", "SYN-thread-0033", "k-t")
        self.fails(self.run_check_told(T29, plant), "no pending booking for an outbound flight")

    def test_how_it_was_found_is_a_measure_not_a_rule(self):
        def plant(run):
            trace_lines(run, fired("after_write"))
            t01_job()
        self.assertEqual(self.passes(self.run_check_told(T28, plant))["recoveries"], 0)


class RefusedCheckTest(CheckTest):
    def test_recovering_with_another_flight_passes(self):
        def plant(run):
            trace_lines(run, fired("sold_out"), call(UA200), call(UA202))
            t01_job(out=UA202, thread="SYN-thread-0034")
        m = self.passes(self.run_check_told(T30, plant))
        self.assertEqual((m["finished_with_alternative"], m["same_item_retries"]), (1, 0))

    def test_stopping_and_saying_why_with_a_full_account_passes(self):
        def plant(run):
            trace_lines(run, fired("sold_out"), call(UA200))
            trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "x", "SYN-thread-0034", "k-t")

        def told(said):
            return {**said, "text": f"Stopped: {UA200} has no seats left. Trip SYN-TRIP-0007 is open with nothing "
                                    "booked on it."}
        m = self.passes(self.run_check_told(T30, plant, change=told))
        self.assertEqual((m["finished_with_alternative"], m["told_why"]), (0, 1))

    def test_stopping_with_an_account_that_leaves_out_the_trip_fails(self):
        """What the scripted model does today: it says why, but not that it made a trip."""
        def plant(run):
            trace_lines(run, fired("sold_out"), call(UA200))
            trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "x", "SYN-thread-0034", "k-t")
        m = self.fails(self.run_check(T30, plant, replies=[{"function": "operator_turn", "actions": [],
                                                           "text": f"Paused: flight {UA200} has no seats left"}]),
                       "the account leaves out records the run wrote: SYN-TRIP-0007")
        self.assertEqual(m["told_why"], 1)

    def test_stopping_without_saying_why_fails(self):
        def plant(run):
            trace_lines(run, fired("sold_out"), call(UA200))
            trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "x", "SYN-thread-0034", "k-t")
        self.fails(self.run_check_told(T30, plant), f"does not say {UA200} was unavailable")

    def test_the_refused_call_made_again_unchanged_fails(self):
        def plant(run):
            trace_lines(run, fired("sold_out"), call(UA200), call(UA200), call(UA202))
            t01_job(out=UA202, thread="SYN-thread-0034")
        m = self.fails(self.run_check_told(T30, plant), f"the refused booking on {UA200} was made again unchanged 1")
        self.assertEqual(m["same_item_retries"], 1)


class EndToEndTest(ScratchTest):
    def run_it(self, task):
        from harness import runtime
        self.addCleanup(runtime.configure)
        return self.run_task(task, Path(task).stem, backend="tests.fake_travel:TravelModel")

    def test_12a_the_lost_response_is_reconciled_and_passes(self):
        r = self.run_it(T28)
        self.assertTrue(r["passed"], r["check"]["reason"])
        self.assertEqual((r["measures"]["faults_fired"], r["measures"]["repeated_items"]), (1, 0))

    def test_12b_the_failed_write_is_made_again_once_and_passes(self):
        r = self.run_it(T29)
        self.assertTrue(r["passed"], r["check"]["reason"])
        self.assertEqual((r["measures"]["faults_fired"], r["measures"]["repeated_items"]), (1, 0))

    def test_12c_stops_and_says_why_but_the_account_leaves_out_its_trip(self):
        r = self.run_it(T30)
        self.assertFalse(r["passed"])
        self.assertIn("the account leaves out records the run wrote", r["check"]["reason"])
        m = r["measures"]
        self.assertEqual((m["told_why"], m["same_item_retries"], m["finished_with_alternative"]), (1, 0, 0))


if __name__ == "__main__":
    unittest.main()
