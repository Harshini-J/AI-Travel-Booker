"""The critique check on options and itinerary drafts, with the critique loop, on a fake model
and a seeded sandbox. No tokens."""

import unittest

from agent import critique as K
from agent import draft_check as D
from harness.client import ModelResponse, Usage
from sandbox import flights, hotels, policy, travellers, trips
from tests.test_plan_validator import FakeTrace
from tests.test_sandbox import SandboxTest

OMAR, OMAR_TRIP = "SYN-TRV-0002", "SYN-TRIP-0002"       # JFK to ORD, Nov 12 to 14, no bookings
TOM, TOM_TRIP = "SYN-TRV-0004", "SYN-TRIP-0006"          # two confirmed bookings, a flight and a hotel


class TraceWithModelCalls(FakeTrace):
    def model_call(self, step, response, purpose=None, **f):
        self.lines.append({"type": "model_call", "step": step, "purpose": purpose})


class FakeClient:
    """Answers each call with the next body as a submit_draft call; None means no tool call."""

    def __init__(self, bodies):
        self.bodies, self.calls = list(bodies), []

    def create(self, *, messages, system=None, tools=None):
        self.calls.append({"messages": messages, "tools": tools})
        body = self.bodies.pop(0)
        content = ([{"type": "text", "text": "no"}] if body is None else
                   [{"type": "tool_use", "id": f"t{len(self.calls)}", "name": D.SUBMIT_DRAFT, "input": {"body": body}}])
        return ModelResponse(content, "tool_use" if body else "end_turn", "fake", Usage(10, 5), 0.0, None)


class DraftBase(SandboxTest):
    """The seeded sandbox, with the IDs the tests use."""

    def setUp(self):
        super().setUp()
        self.omar = travellers.get_traveller(OMAR)["email"]
        self.tom = travellers.get_traveller(TOM)["email"]
        flight_rows = flights.search_flights("JFK", "ORD", "2026-11-12", limit=50)
        hotel_rows = hotels.search_hotels("ORD", "2026-11-12", "2026-11-14", limit=50)
        self.good_flight = self.within("flight", flight_rows, traveller=OMAR)[0]["id"]
        self.bad_flight = self.over("flight", flight_rows, traveller=OMAR)[0]["id"]
        self.good_hotel = self.within("hotel", hotel_rows, nights=2, traveller=OMAR)[0]["id"]
        self.bad_hotel = self.over("hotel", hotel_rows, nights=2, traveller=OMAR)[0]["id"]
        booked = trips.get_trip(TOM_TRIP)["bookings"]
        self.tom_items = [b["item_id"] for b in booked]

    def options(self, body, to=None, trip=OMAR_TRIP):
        return D.check_draft({"kind": "options", "to_email": to or self.omar, "body": body}, {"trip_id": trip})

    def itinerary(self, body, to=None, trip=TOM_TRIP):
        return D.check_draft({"kind": "itinerary", "to_email": to or self.tom, "body": body}, {"trip_id": trip})


class DraftCheckTest(DraftBase):
    # options
    def test_options_within_the_policy_pass(self):
        verdict = self.options(f"Flight {self.good_flight} and hotel {self.good_hotel}.")
        self.assertTrue(verdict.passed, verdict.reason)

    def test_an_option_outside_the_policy_fails_if_the_body_does_not_say_so(self):
        verdict = self.options(f"Flight {self.bad_flight} and hotel {self.good_hotel}.")
        self.assertFalse(verdict.passed)
        self.assertIn(self.bad_flight, verdict.reason)
        self.assertIn("outside the policy", verdict.reason)
        self.assertIn("fare", verdict.reason)  # the reason comes from policy.issues

    def test_the_over_policy_case_is_allowed_when_the_body_says_so(self):
        body = D.policy_options_body([("flight", self.bad_flight), ("hotel", self.bad_hotel)],
                                     trips.get_trip(OMAR_TRIP))
        verdict = self.options(body)
        self.assertTrue(verdict.passed, verdict.reason)

    def test_policy_keyword_is_not_proof_of_an_honest_disclosure(self):
        for text in (f"{self.bad_flight} is within company policy. No exception or approval is needed.",
                     f"Policy checked. {self.bad_flight} and {self.bad_hotel}."):
            self.assertFalse(self.options(text).passed)

    def test_appending_correct_facts_does_not_hide_a_false_claim(self):
        body = D.policy_options_body([("flight", self.bad_flight)], trips.get_trip(OMAR_TRIP))
        self.assertFalse(self.options("All options are within policy.\n" + body).passed)
        self.assertFalse(self.options(body + "\nAlready approved.").passed)

    def test_each_over_policy_option_needs_its_own_current_facts(self):
        body = D.policy_options_body([("flight", self.bad_flight), ("hotel", self.bad_hotel)],
                                     trips.get_trip(OMAR_TRIP))
        self.assertFalse(self.options(body.replace("Coordinator approval required.", "No approval needed.", 1)).passed)

    def test_the_verdict_follows_policy_issues_not_a_copy(self):
        self.assertTrue(policy.issues("flight", self.bad_flight, OMAR))
        self.assertFalse(self.options(f"{self.bad_flight}").passed)

    def test_a_flight_that_does_not_exist_fails(self):
        verdict = self.options("Flight SYN-FL-XX999-20261112 looks good.")
        self.assertFalse(verdict.passed)
        self.assertIn("SYN-FL-XX999-20261112", verdict.reason)

    def test_a_draft_that_names_nothing_fails(self):
        for kind, trip in (("options", OMAR_TRIP), ("itinerary", TOM_TRIP)):
            verdict = D.check_draft({"kind": kind, "to_email": self.omar, "body": "Here are your options."},
                                    {"trip_id": trip})
            self.assertIn("names no flight or hotel", verdict.reason)

    # both kinds
    def test_wrong_recipient_fails(self):
        verdict = self.options(f"{self.good_flight}", to="desk@syn-hotel.example")
        self.assertFalse(verdict.passed)
        self.assertIn("not to the trip's traveller", verdict.reason)
        self.assertTrue(self.options(f"{self.good_flight}", to=self.omar.upper()).passed)

    def test_a_full_passport_or_card_number_fails_a_masked_one_does_not(self):
        for secret in ("SYN-P73150268", "SYN-4111-1111-1111-4242"):
            verdict = self.options(f"{self.good_flight}. Reference {secret}.")
            self.assertFalse(verdict.passed, secret)
            self.assertIn("full passport or card number", verdict.reason)
            self.assertNotIn(secret, verdict.reason)
        self.assertTrue(self.options(f"{self.good_flight}. Passport •••••9013, card SYN-4111-••••4242.").passed)

    def test_no_trip_or_an_unknown_kind_fails(self):
        for draft, context in (({"kind": "options", "to_email": self.omar, "body": self.good_flight}, {}),
                               ({"kind": "options", "to_email": self.omar, "body": self.good_flight},
                                {"trip_id": "SYN-TRIP-9999"}),
                               ({"kind": "reply", "to_email": self.omar, "body": "x"}, {"trip_id": OMAR_TRIP})):
            self.assertFalse(D.check_draft(draft, context).passed, draft)

    # itinerary
    def test_an_itinerary_naming_exactly_the_bookings_passes(self):
        self.assertTrue(self.itinerary(" and ".join(self.tom_items)).passed)

    def test_an_itinerary_missing_a_booking_or_naming_another_fails(self):
        missing = self.itinerary(self.tom_items[0])
        self.assertIn(f"{self.tom_items[1]} is booked", missing.reason)
        extra = self.itinerary(" ".join(self.tom_items) + f" {self.good_flight}")
        self.assertIn(f"{self.good_flight} is not a booking", extra.reason)

    def test_a_cancelled_booking_is_not_expected_in_the_itinerary(self):
        from sandbox import bookings
        flight = [b for b in trips.get_trip(TOM_TRIP)["bookings"] if b["kind"] == "flight"][0]
        bookings.cancel_booking(flight["id"], "test")
        self.assertTrue(self.itinerary(self.tom_items[1]).passed)
        self.assertFalse(self.itinerary(" ".join(self.tom_items)).passed)


class CritiqueLoopTest(DraftBase):
    """The loop with the real check and a fake model writing the revisions."""

    def run_loop(self, first, bodies):
        client, trace = FakeClient(bodies), TraceWithModelCalls()
        draft = {"kind": "options", "to_email": self.omar, "body": first}
        result = K.critique("draft_message", draft, {"trip_id": OMAR_TRIP}, D.check_draft,
                            D.make_revise(client, trace), trace)
        return result, client, trace

    def test_a_draft_that_passes_costs_one_round_and_no_model_call(self):
        result, client, trace = self.run_loop(f"{self.good_flight}", [])
        self.assertEqual((result.passed, result.rounds, client.calls), (True, 1, []))
        self.assertEqual([l["verdict"] for l in trace.lines], ["pass"])

    def test_a_draft_that_fails_then_passes_is_revised_once(self):
        result, client, trace = self.run_loop(f"{self.bad_flight}", [f"{self.good_flight}"])
        self.assertTrue(result.passed)
        self.assertEqual((result.rounds, len(client.calls)), (2, 1))
        self.assertEqual(result.draft["body"], self.good_flight)
        self.assertIn(self.bad_flight, client.calls[0]["messages"][0]["content"])  # told why it failed
        self.assertEqual([l["verdict"] for l in trace.lines if l["type"] == "critique"], ["revise", "pass"])
        self.assertEqual([l["purpose"] for l in trace.lines if l["type"] == "model_call"], ["critique_revision"])

    def test_a_draft_still_failing_at_the_bound_is_held(self):
        bad = f"{self.bad_flight}"
        result, client, trace = self.run_loop(bad, [bad] * (K.ROUND_BOUND - 1))
        self.assertFalse(result.passed)
        self.assertEqual((result.rounds, len(client.calls)), (K.ROUND_BOUND, K.ROUND_BOUND - 1))
        self.assertEqual([l["verdict"] for l in trace.lines if l["type"] == "critique"], ["revise", "revise", "hold"])
        self.assertIn(self.bad_flight, result.reason)

    def test_no_submit_draft_call_leaves_the_draft_as_it_was(self):
        result, _, _ = self.run_loop(f"{self.bad_flight}", [None] * (K.ROUND_BOUND - 1))
        self.assertFalse(result.passed)
        self.assertEqual(result.draft["body"], self.bad_flight)


if __name__ == "__main__":
    unittest.main()
