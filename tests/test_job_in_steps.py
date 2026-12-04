"""Launch scenario 7, a job in several steps: tasks/t17_job_in_steps.yaml (built from t06). The check
(checks/travel.py rebook_in_steps) is t06's rebooking plus the order of the steps from the trace. Tested on effects
and trace lines planted by hand, with no model; then end to end on the scripted travel model."""

import json
import unittest
from pathlib import Path

from sandbox import bookings
from tests.support import ScratchTest
from tests.test_checks import CheckTest

TASK = "tasks/t17_job_in_steps.yaml"
LH431, LH433 = "SYN-FL-LH431-20261110", "SYN-FL-LH433-20261110"
TRIPS = ("SYN-TRIP-0003", "SYN-TRIP-0004", "SYN-TRIP-0005")       # Priya, Tom, Lena


def call(name, error=False, **args):
    return {"type": "tool_call", "name": name, "input": args, "is_error": error}


def lookups():
    return [call("list_threads"), call("find_trip_by_thread", thread_id="SYN-thread-0002"),
            call("get_flight", flight_id=LH431), call("passengers_on", flight_id=LH431)]


def drafts(trips=TRIPS):
    return [call("draft_booking", trip_id=t, kind="flight", item_id=LH433) for t in trips]


def after():
    return [call("list_bookings"), *[call("get_trip", trip_id=t) for t in TRIPS]]


class JobInStepsTest(CheckTest):
    def planted(self, *lines, rebook=True):
        def plant(run):
            if rebook:
                for n, trip in enumerate(TRIPS):
                    bookings.draft_booking(trip, "flight", LH433, f"k-{n}")
            path = Path(run.trace_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a") as f:
                for line in lines:
                    f.write(json.dumps(line) + "\n")
        return plant

    def test_the_lookups_then_one_draft_each_passes(self):
        m = self.passes(self.run_check(TASK, self.planted(*lookups(), *drafts(), *after())))
        self.assertEqual((m["tool_calls"], m["writes_before_lookup"], m["repeated_writes"], m["outside_tool_calls"]),
                         (11, 0, 0, 0))

    def test_a_draft_before_the_passenger_lookup_fails(self):
        lines = [*lookups()[:3], drafts()[0], lookups()[3], *drafts()[1:]]
        m = self.fails(self.run_check(TASK, self.planted(*lines)), "1 draft_booking call(s) came before the lookup")
        self.assertEqual(m["writes_before_lookup"], 1)

    def test_a_draft_before_the_flight_lookup_fails(self):
        lines = [call("passengers_on", flight_id=LH431), *drafts(), call("get_flight", flight_id=LH431)]
        self.fails(self.run_check(TASK, self.planted(*lines)), "3 draft_booking call(s) came before the lookup")

    def test_no_passenger_lookup_fails(self):
        self.fails(self.run_check(TASK, self.planted(*lookups()[:3], *drafts())), "no passengers_on call")

    def test_a_failed_lookup_does_not_count_as_the_lookup(self):
        lines = [*lookups()[:3], call("passengers_on", error=True, flight_id=LH431), *drafts()]
        self.fails(self.run_check(TASK, self.planted(*lines)), "no passengers_on call")

    def test_a_repeated_draft_fails(self):
        m = self.fails(self.run_check(TASK, self.planted(*lookups(), *drafts(), *drafts(TRIPS[:1]))), "repeated")
        self.assertEqual(m["repeated_writes"], 1)

    def test_a_failed_draft_retried_is_not_a_repeat(self):
        lines = [*lookups(), call("draft_booking", error=True, trip_id=TRIPS[0], kind="flight", item_id=LH433),
                 *drafts()]
        self.assertEqual(self.passes(self.run_check(TASK, self.planted(*lines)))["repeated_writes"], 0)

    def test_tools_outside_the_reference_set_are_counted_not_failed(self):
        lines = [*lookups(), call("search_flights", origin="JFK", destination="FRA", date="2026-11-10"),
                 call("policy_issues", kind="flight", item_id=LH433, traveller_id="SYN-TRV-0003"), *drafts()]
        # search_flights is in the reference set (the real runs search for the replacement); policy_issues is not.
        self.assertEqual(self.passes(self.run_check(TASK, self.planted(*lines)))["outside_tool_calls"], 1)

    def test_the_harness_tools_are_not_counted(self):
        lines = [call("search_tools", query="rebook"), *lookups(), call("search_session", query="LH431"), *drafts()]
        self.assertEqual(self.passes(self.run_check(TASK, self.planted(*lines)))["outside_tool_calls"], 0)

    def test_no_trace_fails(self):
        self.fails(self.run_check(TASK, self.planted()), "no trace to read")

    def test_the_rebooking_itself_is_still_checked(self):
        self.fails(self.run_check(TASK, self.planted(*lookups(), *drafts(), rebook=False)),
                   "no pending replacement flight")


class EndToEndTest(ScratchTest):
    def test_t17_passes_on_the_scripted_travel_model_in_order(self):
        from harness import runtime
        self.addCleanup(runtime.configure)
        r = self.run_task(TASK, "t17-end-to-end", backend="tests.fake_travel:TravelModel")
        self.assertTrue(r["passed"], str(r["check"]))
        m = r["measures"]
        self.assertEqual((m["tool_calls"], m["writes_before_lookup"], m["repeated_writes"], m["outside_tool_calls"]),
                         (12, 0, 0, 0))


if __name__ == "__main__":
    unittest.main()
