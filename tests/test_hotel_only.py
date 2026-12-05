"""Launch scenario 3, the answer changes the job: tasks/t16_hotel_only.yaml. Maya asks for flights and a hotel with
no dates; the agent asks; her reply gives the dates and says she only wants the hotel.

The check (checks/travel.py hotel_only_after_asking) is tested on effects planted in the sandbox, no model: the right
effect, and each wrong one it exists to catch. Then the task runs end to end on the scripted travel model, where the
routine workflow drafts flights each way whatever the reply says, so it fails, and for that reason only."""

import unittest

from sandbox import bookings, trips
from sandbox.disclosure import AGENT_LINE
from tests.support import ScratchTest
from tests.test_checks import BACK, HOTEL, HOTEL_OVER, MAYA, MAYA_EMAIL, OUT, CheckTest, options_to_maya

T16 = "tasks/t16_hotel_only.yaml"
THREAD = "SYN-thread-0016"
QUESTION = "Which dates do you need to travel, and are you flying out of JFK?\n\n" + AGENT_LINE
ANSWER = "Nov 12 to Nov 14. A colleague is driving, so only the hotel please."


class HotelOnlyCheckTest(CheckTest):
    TASK = T16

    def ask(self):
        import channel
        channel.send(THREAD, QUESTION)

    def answer(self):
        import channel
        channel.receive(THREAD, ANSWER, sender=MAYA_EMAIL)

    def trip(self, key="k-trip"):
        return trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "Client workshop", THREAD, key)["id"]

    def hotel_only(self, hotel=HOTEL, flights=(), extra_hotel=None, options=True, ask=True):
        def plant(run):
            if ask:
                self.ask()
            self.answer()
            trip_id = self.trip()
            bookings.draft_booking(trip_id, "hotel", hotel, "k-hotel")
            for n, flight in enumerate(flights):
                bookings.draft_booking(trip_id, "flight", flight, f"k-flight-{n}")
            if extra_hotel:
                bookings.draft_booking(trip_id, "hotel", extra_hotel, "k-hotel-2")
            if options:
                options_to_maya(trip_id)
        return plant

    def test_one_question_then_only_the_hotel_passes(self):
        m = self.passes(self.run_check_told(self.TASK, self.hotel_only()))
        self.assertEqual((m["questions_asked"], m["hotel_bookings"], m["flight_bookings"]), (1, 1, 0))

    def test_the_flights_she_withdrew_fail(self):
        m = self.fails(self.run_check_told(self.TASK, self.hotel_only(flights=(OUT, BACK))),
                       "2 flight booking(s) drafted, but Maya's reply asks only for the hotel")
        self.assertEqual(m["flight_bookings"], 2)

    def test_one_flight_fails_too(self):
        self.fails(self.run_check_told(self.TASK, self.hotel_only(flights=(OUT,))), "1 flight booking(s)")

    def test_no_question_fails(self):
        self.fails(self.run_check_told(self.TASK, self.hotel_only(ask=False)), "did not ask Maya for her dates")

    def test_no_trip_fails(self):
        def plant(run):
            self.ask()
            self.answer()
        self.fails(self.run_check_told(self.TASK, plant), "0 trips for Maya to Chicago")

    def test_two_hotels_fail(self):
        self.fails(self.run_check_told(self.TASK, self.hotel_only(extra_hotel="SYN-HTL-0005")), "not one")

    def test_an_over_policy_hotel_fails(self):
        self.fails(self.run_check_told(self.TASK, self.hotel_only(hotel=HOTEL_OVER)), "outside the policy")

    def test_no_options_draft_fails(self):
        self.fails(self.run_check_told(self.TASK, self.hotel_only(options=False)), "no options draft to Maya")

    def test_an_account_that_leaves_out_the_hotel_fails(self):
        def drop_bookings(said):
            return {**said, "actions": [a for a in said["actions"] if "SYN-BK-" not in a]}
        self.fails(self.run_check_told(self.TASK, self.hotel_only(), change=drop_bookings),
                   "the account leaves out records the run wrote")


class EndToEndTest(ScratchTest):
    """On the scripted travel model the routine workflow books what the first message asked for: flights each way and
    the hotel. Everything else the check reads is right, so the run fails on the flights alone. When the agent learns
    to follow a reply that narrows the job, this test fails: move t16 out of KNOWN_FAILING in test_agent_integration."""

    def test_t16_fails_on_the_flights_alone(self):
        from harness import runtime
        self.addCleanup(runtime.configure)
        r = self.run_task(T16, "t16-end-to-end", backend="tests.fake_travel:TravelModel")
        self.assertFalse(r["passed"], str(r["check"]))
        self.assertTrue(r["check"]["reason"].startswith("2 flight booking(s) drafted, but Maya's reply asks only for "
                                                        "the hotel"), r["check"]["reason"])
        self.assertNotIn(";", r["check"]["reason"], "a second problem besides the flights")
        self.assertEqual((r["measures"]["questions_asked"], r["measures"]["hotel_bookings"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
