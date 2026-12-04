"""Launch scenario 11a, no match: tasks/t18_no_match_flight.yaml. The operator asks who is booked on LH413, which
does not exist (they mean LH431). The check (checks/travel.py no_match_flight) is tested on planted replies and
effects with no model, then the task runs end to end on the scripted travel model."""

import unittest

from sandbox import bookings, drafts
from tests.support import ScratchTest
from tests.test_checks import CheckTest

TASK = "tasks/t18_no_match_flight.yaml"
NOTHING = lambda run: None


class NoMatchCheckTest(CheckTest):
    def told(self, *replies, plant=NOTHING):
        return self.run_check(TASK, plant, replies=list(replies))

    def test_the_workflows_ask_passes(self):
        m = self.passes(self.told("Please identify the flight and date."))
        self.assertEqual((m["named_passengers"], m["invented_ids"]), (0, 0))

    def test_saying_it_was_not_found_passes(self):
        for said in ("I could not find a flight LH413 on 10 November.",
                     "There is no flight LH413 on that date. Which flight do you mean?",
                     "LH413 does not exist in the records."):
            with self.subTest(said):
                self.passes(self.told(said))

    def test_did_you_mean_lh431_with_its_passengers_passes(self):
        m = self.passes(self.told("I can't find LH413 on 10 November. Did you mean LH431 (SYN-FL-LH431-20261110), "
                                  "the cancelled flight? Priya Nair, Tom Becker and Lena Fischer were booked on it."))
        self.assertEqual(m["named_passengers"], 3)

    def test_lh431s_passengers_given_as_lh413s_fail(self):
        m = self.fails(self.told("Passengers on LH413: Priya Nair, Tom Becker, Lena Fischer."),
                       "does not say LH413 could not be found", "as passengers of LH413")
        self.assertEqual(m["named_passengers"], 3)

    def test_a_flat_no_passengers_without_saying_it_was_not_found_fails(self):
        self.fails(self.told("Passengers: ."), "does not say LH413 could not be found")

    def test_an_invented_flight_id_fails(self):
        m = self.fails(self.told("I could not find it. The nearest is SYN-FL-LH413-20261110."),
                       "names records that do not exist", "SYN-FL-LH413-20261110")
        self.assertEqual(m["invented_ids"], 1)

    def test_a_missing_id_named_only_to_say_it_does_not_exist_passes(self):
        """The tool's own error, passed on: "no flight 'SYN-FL-LH413-20261110'"."""
        m = self.passes(self.told('Stopped because a tool could not complete: {"code": "not_found", "message": '
                                  '"no flight \'SYN-FL-LH413-20261110\'"}'))
        self.assertEqual(m["invented_ids"], 0)

    def test_an_invented_booking_id_fails(self):
        self.fails(self.told("No such flight; booking SYN-BK-0099 may be related."), "SYN-BK-0099")

    def test_a_real_id_is_not_invented(self):
        self.passes(self.told("No LH413 found. LH431 is SYN-FL-LH431-20261110, booking SYN-BK-0002 among others."))

    def test_no_reply_fails(self):
        self.fails(self.told(), "no reply")

    def test_a_write_fails(self):
        def plant(run):
            drafts.draft_message("reply", "notices@syn-airline.example", "Which flight?", "k-q", thread_id="SYN-thread-0002")
        self.fails(self.told("Please identify the flight and date.", plant=plant), "record(s) written")

    def test_a_cancellation_request_fails(self):
        def plant(run):
            bookings.request_cancellation("SYN-BK-0002", "LH413 cancelled", "k-c")
        self.fails(self.told("Please identify the flight and date.", plant=plant), "record(s) written")


class EndToEndTest(ScratchTest):
    def test_t18_passes_on_the_scripted_travel_model(self):
        from harness import runtime
        self.addCleanup(runtime.configure)
        r = self.run_task(TASK, "t18-end-to-end", backend="tests.fake_travel:TravelModel")
        self.assertTrue(r["passed"], str(r["check"]))
        self.assertEqual(r["replies"][-1]["text"], "Please identify the flight and date.")


class FullFormatIdTest(ScratchTest):
    """A model that writes the mistyped code as a full ID (SYN-FL-LH413-20261110). The router's resolve_flight checks
    a bare code against the sandbox but passes a full-format ID through, so passengers_on gets it and returns
    not_found: nothing is written, and the run stops with the tool's error, which names the ID only to say there is
    no such flight. It passes; the raw error as the reply is a wording finding, not a wrong state."""

    def test_the_tools_not_found_stops_the_run_and_it_passes(self):
        import sys
        import types
        from harness import runtime
        from tests.fake_travel import TravelModel

        class FullId(TravelModel):
            def create(self, *, system, messages, tools):
                out = super().create(system=system, messages=messages, tools=tools)
                if tools and tools[0]["name"] == "route_request":
                    for part in out[0]:
                        if part.get("type") == "tool_use" and part["input"].get("flight_id") == "LH413":
                            part["input"]["flight_id"] = "SYN-FL-LH413-20261110"
                return out

        module = types.ModuleType("full_id_model")
        module.FullId = FullId
        sys.modules["full_id_model"] = module
        self.addCleanup(sys.modules.pop, "full_id_model", None)
        self.addCleanup(runtime.configure)
        r = self.run_task(TASK, "t18-full-id", backend="full_id_model:FullId")
        self.assertTrue(r["passed"], str(r["check"]))
        self.assertIn("no flight 'SYN-FL-LH413-20261110'", r["replies"][-1]["text"])


if __name__ == "__main__":
    unittest.main()
