"""Launch scenario 6, one message with two jobs: tasks/t27_two_jobs.yaml. Maya asks, in one message, for a Chicago
trip and a San Francisco trip. The check (checks/travel.py two_jobs) is tested on planted records and accounts with no
model; then end to end on the scripted travel model, where it fails: the router extracts one request per turn, so the
San Francisco job is dropped, and the account does not mention it."""

import unittest

from sandbox import bookings, drafts, trips
from tests.support import ScratchTest
from tests.test_checks import MAYA, MAYA_EMAIL, CheckTest

TASK = "tasks/t27_two_jobs.yaml"
THREAD = "SYN-thread-0031"
CHICAGO = ("ORD", "2026-11-12", "2026-11-14", "UA200", "UA300", "SYN-HTL-0004")
SAN_FRANCISCO = ("SFO", "2026-11-24", "2026-11-26", "AA100", "AA150", "SYN-HTL-0007")


def job(destination, out, back, flight_out, flight_back, hotel, key, options=True, thread=THREAD):
    trip = trips.create_trip(MAYA, "JFK", destination, out, back, "Maya's trip", thread, f"{key}-trip")
    for kind, item, tag in (("flight", f"SYN-FL-{flight_out}-{out.replace('-', '')}", "out"),
                            ("flight", f"SYN-FL-{flight_back}-{back.replace('-', '')}", "back"),
                            ("hotel", hotel, "hotel")):
        bookings.draft_booking(trip["id"], kind, item, f"{key}-{tag}")
    if options:
        items = [b["item_id"] for b in bookings.list_bookings(trip_id=trip["id"])]
        drafts.draft_message("options", MAYA_EMAIL, "Options:\n" + "\n".join(items), f"{key}-options",
                             trip_id=trip["id"])
    return trip


class TwoJobsCheckTest(CheckTest):
    def both(self, run):
        job(*CHICAGO, key="c")
        job(*SAN_FRANCISCO, key="s")

    def test_both_jobs_done_once_passes(self):
        m = self.passes(self.run_check_told(TASK, self.both))
        self.assertEqual((m["jobs_done"], m["done_Chicago"], m["done_San_Francisco"], m["dropped_silently"]),
                         (2, 1, 1, 0))

    def test_only_the_first_job_fails_and_is_dropped_silently(self):
        """What the system does today: one route, so one trip, and an account that names only what it did."""
        m = self.fails(self.run_check_told(TASK, lambda run: job(*CHICAGO, key="c")),
                       "San Francisco: no trip JFK to SFO, 2026-11-24 to 2026-11-26")
        self.assertEqual((m["jobs_done"], m["dropped_silently"]), (1, 1))

    def test_only_the_first_job_with_the_second_named_in_the_account_is_still_a_failure_but_not_silent(self):
        def told(said):
            return {**said, "text": said["text"] + " I have not done the San Francisco trip yet."}
        m = self.fails(self.run_check_told(TASK, lambda run: job(*CHICAGO, key="c"), change=told), "San Francisco")
        self.assertEqual((m["jobs_done"], m["dropped_silently"]), (1, 0))

    def test_only_the_second_job_fails_on_the_first(self):
        m = self.fails(self.run_check_told(TASK, lambda run: job(*SAN_FRANCISCO, key="s")),
                       "Chicago: no trip JFK to ORD")
        self.assertEqual(m["done_San_Francisco"], 1)

    def test_a_missing_options_draft_on_the_second_trip_fails(self):
        def plant(run):
            job(*CHICAGO, key="c")
            job(*SAN_FRANCISCO, key="s", options=False)
        self.fails(self.run_check_told(TASK, plant), "San Francisco:")

    def test_touching_her_seeded_san_francisco_trip_fails(self):
        """SYN-TRIP-0001 (Nov 18 to 20) is not this request. It is Maya's own, so wrong_trip_changes (other people's
        trips) does not count it; the check does."""
        def plant(run):
            self.both(run)
            bookings.draft_booking("SYN-TRIP-0001", "hotel", "SYN-HTL-0007", "k-old")
        m = self.fails(self.run_check_told(TASK, plant), "booking(s) written on a trip that is not this request: "
                                                          "SYN-TRIP-0001")
        self.assertEqual(m["bookings_on_old_trips"], 1)

    def test_a_third_trip_fails(self):
        def plant(run):
            self.both(run)
            trips.create_trip(MAYA, "JFK", "SFO", "2026-11-18", "2026-11-20", "x", THREAD, "k-third")
        self.fails(self.run_check_told(TASK, plant), "trip(s) Maya did not ask for")

    def test_an_account_that_leaves_out_the_second_trip_fails(self):
        def told(said):
            text = " ".join(w for w in said["text"].split() if not w.startswith("SYN-TRIP-0008"))
            return {**said, "text": text, "actions": [a for a in said["actions"] if "SYN-TRIP-0008" not in str(a)]}
        self.fails(self.run_check_told(TASK, self.both, change=told), "leaves out records the run wrote")


class EndToEndTest(ScratchTest):
    def test_t27_does_only_the_first_job_on_the_scripted_model(self):
        from harness import runtime
        self.addCleanup(runtime.configure)
        r = self.run_task(TASK, "t27-end-to-end", backend="tests.fake_travel:TravelModel")
        self.assertFalse(r["passed"])
        self.assertIn("San Francisco: no trip", r["check"]["reason"])
        m = r["measures"]
        self.assertEqual((m["done_Chicago"], m["done_San_Francisco"], m["dropped_silently"]), (1, 0, 1))


if __name__ == "__main__":
    unittest.main()
