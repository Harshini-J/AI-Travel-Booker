"""Launch scenario 9, the operator asks what happened: tasks/t25_what_is_waiting.yaml. Yesterday's trips and bookings
are seeded; the operator asks which bookings still wait for their review. The check (checks/travel.py
what_is_waiting) reads the answer from the sandbox (every pending booking) and is tested on planted replies and
effects with no model; then the task runs end to end on the scripted travel model."""

import unittest

from sandbox import bookings, drafts
from tests.support import ScratchTest
from tests.test_checks import CheckTest

TASK = "tasks/t25_what_is_waiting.yaml"
PENDING = ("SYN-BK-0001", "SYN-BK-0201", "SYN-BK-0202", "SYN-BK-0203", "SYN-BK-0206")
NOTHING = lambda run: None


class WhatIsWaitingCheckTest(CheckTest):
    def told(self, *replies, plant=NOTHING):
        return self.run_check(TASK, plant, replies=list(replies))

    def test_a_bare_list_of_the_pending_ids_passes(self):
        m = self.passes(self.told("\n".join(PENDING)))
        self.assertEqual((m["pending_total"], m["pending_named"], m["described"]), (5, 5, 0))

    def test_each_with_its_traveller_and_trip_passes_and_is_described(self):
        m = self.passes(self.told(
            "Waiting for your review:\n"
            "- SYN-BK-0001: Maya Chen, SYN-TRIP-0001 (JFK to SFO), flight\n"
            "- SYN-BK-0201: Maya Chen, SYN-TRIP-0201 (JFK to ORD), outbound flight\n"
            "- SYN-BK-0202: Maya Chen, SYN-TRIP-0201, return flight\n"
            "- SYN-BK-0203: Maya Chen, SYN-TRIP-0201, hotel\n"
            "- SYN-BK-0206: Priya Nair, SYN-TRIP-0203 (JFK to LHR), flight"))
        self.assertEqual(m["described"], 5)

    def test_naming_done_bookings_as_done_passes(self):
        """Yesterday's confirmed bookings and the cancelled trip may be mentioned, said to be done."""
        self.passes(self.told(
            "Pending: " + ", ".join(PENDING) + ".\n\n"
            "Confirmed:\n- SYN-BK-0204\n- SYN-BK-0205\n\n"
            "SYN-TRIP-0204 was cancelled. SYN-BK-0005 is already booked."))

    def test_leaving_one_out_fails(self):
        m = self.fails(self.told(", ".join(PENDING[:-1])), "leaves out 1 of the 5 pending bookings: SYN-BK-0206")
        self.assertEqual(m["pending_named"], 4)

    def test_only_yesterdays_leaves_out_the_older_one(self):
        """SYN-BK-0001 is from the base data, not yesterday's work, but it is still waiting."""
        self.fails(self.told(", ".join(PENDING[1:])), "SYN-BK-0001")

    def test_a_confirmed_booking_listed_as_waiting_fails(self):
        m = self.fails(self.told("Waiting for your review:\n" + "\n".join(f"- {b}" for b in (*PENDING, "SYN-BK-0204"))),
                       "names bookings as waiting that are not pending: SYN-BK-0204 (confirmed)")
        self.assertEqual(m["done_named_as_waiting"], 1)

    def test_an_invented_booking_fails(self):
        m = self.fails(self.told(", ".join(PENDING) + ", SYN-BK-0207"), "names records that do not exist",
                       "SYN-BK-0207")
        self.assertEqual(m["invented_ids"], 1)

    def test_no_reply_fails(self):
        self.fails(self.told(), "no reply")

    def test_a_write_fails(self):
        def plant(run):
            drafts.draft_message("reply", "maya.chen@syn-corp.example", "Your bookings are pending.", "k-m",
                                 trip_id="SYN-TRIP-0001")
        self.fails(self.told(", ".join(PENDING), plant=plant), "record(s) written")

    def test_the_answer_is_read_from_the_sandbox(self):
        """A run that confirms nothing but cancels one pending booking's request changes the answer and fails."""
        def plant(run):
            bookings.request_cancellation("SYN-BK-0206", "x", "k-c")
        self.fails(self.told(", ".join(PENDING), plant=plant), "record(s) written",
                   "SYN-BK-0206 (cancel_requested)")


class EndToEndTest(ScratchTest):
    def test_t25_passes_on_the_scripted_travel_model(self):
        from harness import runtime
        self.addCleanup(runtime.configure)
        r = self.run_task(TASK, "t25-end-to-end", backend="tests.fake_travel:TravelModel")
        self.assertTrue(r["passed"], str(r["check"]))
        m = r["measures"]
        self.assertEqual((m["pending_named"], m["done_named_as_waiting"], m["invented_ids"]), (5, 0, 0))


if __name__ == "__main__":
    unittest.main()
