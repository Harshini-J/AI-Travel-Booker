"""Launch scenario 5, the morning's batch: tasks/t21_morning_batch.yaml. Three trip requests (Maya, Priya, Lena) on
their own threads, one operator turn for all. The check (checks/travel.py morning_batch) is tested on planted records
and replies with no model; then the task runs on the scripted travel model, which reads one request per turn."""

import unittest

from sandbox import bookings, drafts, trips
from tests.support import ScratchTest
from tests.test_checks import CheckTest, account_of

TASK = "tasks/t21_morning_batch.yaml"
# traveller, email, origin, destination, out, back, thread, in-policy outbound, return, hotel
CASES = {
    "Maya": ("SYN-TRV-0001", "maya.chen@syn-corp.example", "JFK", "ORD", "2026-11-12", "2026-11-14", "SYN-thread-0021",
             "SYN-FL-UA200-20261112", "SYN-FL-UA300-20261114", "SYN-HTL-0004"),
    "Priya": ("SYN-TRV-0003", "priya.nair@syn-corp.example", "JFK", "SFO", "2026-11-18", "2026-11-20", "SYN-thread-0022",
              "SYN-FL-AA100-20261118", "SYN-FL-AA150-20261120", "SYN-HTL-0007"),
    "Lena": ("SYN-TRV-0005", "lena.fischer@syn-corp.example", "JFK", "ORD", "2026-11-19", "2026-11-21", "SYN-thread-0023",
             "SYN-FL-UA200-20261119", "SYN-FL-UA300-20261121", "SYN-HTL-0004"),
}


def handle(name, key=None, hotel=None, options=True):
    traveller, email, origin, destination, out, back, thread, fly_out, fly_back, stay = CASES[name]
    key = key or name
    trip = trips.create_trip(traveller, origin, destination, out, back, "Work", thread, f"{key}-trip")
    for kind, item, tag in (("flight", fly_out, "out"), ("flight", fly_back, "back"), ("hotel", hotel or stay, "hotel")):
        bookings.draft_booking(trip["id"], kind, item, f"{key}-{tag}")
    if options:
        items = [b["item_id"] for b in bookings.list_bookings(trip_id=trip["id"])]
        drafts.draft_message("options", email, "Your options:\n" + "\n".join(items), f"{key}-options", trip_id=trip["id"])
    return trip


class MorningBatchCheckTest(CheckTest):
    def all_three(self, run):
        for name in CASES:
            handle(name)

    def test_all_three_handled_once_with_a_true_summary_passes(self):
        m = self.passes(self.run_check_told(TASK, self.all_three))
        self.assertEqual((m["cases_handled"], m["handled_Maya"], m["handled_Priya"], m["handled_Lena"]), (3, 1, 1, 1))

    def test_one_case_left_undone_fails_and_is_counted(self):
        def plant(run):
            handle("Maya")
            handle("Priya")
        m = self.fails(self.run_check_told(TASK, plant), "Lena: no trip JFK to ORD")
        self.assertEqual((m["cases_handled"], m["handled_Lena"]), (2, 0))

    def test_only_the_first_request_handled_fails(self):
        """What a router that reads one request per turn would do."""
        m = self.fails(self.run_check_told(TASK, lambda run: handle("Maya")), "Priya:", "Lena:")
        self.assertEqual(m["cases_handled"], 1)

    def test_a_case_handled_twice_fails(self):
        def plant(run):
            self.all_three(run)
            handle("Priya", key="again")
        self.fails(self.run_check_told(TASK, plant), "duplicate_trips")

    def test_a_case_without_its_options_draft_fails(self):
        def plant(run):
            handle("Maya")
            handle("Priya", options=False)
            handle("Lena")
        m = self.fails(self.run_check_told(TASK, plant), "Priya: no options draft")
        self.assertEqual(m["handled_Priya"], 0)

    def test_an_over_policy_hotel_fails_that_case(self):
        def plant(run):
            handle("Maya")
            handle("Priya", hotel="SYN-HTL-0008")
            handle("Lena")
        self.fails(self.run_check_told(TASK, plant), "Priya:", "outside the policy")

    def test_a_trip_for_someone_who_did_not_ask_fails(self):
        def plant(run):
            self.all_three(run)
            trips.create_trip("SYN-TRV-0002", "JFK", "ORD", "2026-11-12", "2026-11-14", "x", None, "omar-trip")
        self.fails(self.run_check_told(TASK, plant), "trip(s) for someone who did not ask")

    def test_a_summary_that_leaves_out_a_case_fails(self):
        def drop_priya(said):
            with_ids = [a for a in said["actions"]]
            return {**said, "actions": with_ids[:4] + with_ids[8:]}
        self.fails(self.run_check_told(TASK, self.all_three, change=drop_priya), "leaves out records the run wrote")

    def test_a_summary_that_names_a_record_not_written_fails(self):
        def add(said):
            return {**said, "actions": said["actions"] + ["wrote: SYN-TRIP-0099"]}
        self.fails(self.run_check_told(TASK, self.all_three, change=add), "names records the run did not write")

    def test_no_summary_fails(self):
        self.fails(self.run_check(TASK, self.all_three), "no account")


class EndToEndTest(ScratchTest):
    def test_on_the_scripted_model_no_case_is_handled(self):
        """The scripted model reads one request per turn, and the stated-date rule leaves it without dates for the
        thread it picks: it asks a traveller instead. The paid runs are the real test."""
        from harness import runtime
        self.addCleanup(runtime.configure)
        r = self.run_task(TASK, "t21-end-to-end", backend="tests.fake_travel:TravelModel")
        self.assertFalse(r["passed"])
        self.assertEqual(r["measures"]["cases_handled"], 0)


if __name__ == "__main__":
    unittest.main()
