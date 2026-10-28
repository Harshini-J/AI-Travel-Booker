"""The switches and the critique attachment, with the real sandbox's draft_message as the write."""

import unittest

from agent import attach as A
from agent import critique as K
from sandbox import drafts
from tests.test_draft_check import DraftBase, FakeClient, OMAR_TRIP, TraceWithModelCalls


class EndingTrace(TraceWithModelCalls):
    def end(self, reason, detail=""):
        self.lines.append({"type": "end", "terminal_reason": reason, "detail": detail})


def settings(**given):
    table = {"plan.rebook": "off", "critique.draft_message": "off", **given}
    return lambda name: table[name]


class SwitchTest(unittest.TestCase):
    def test_plan_enabled_reads_the_use_cases_switch(self):
        self.assertFalse(A.plan_enabled("rebook", settings()))
        self.assertTrue(A.plan_enabled("rebook", settings(**{"plan.rebook": "on"})))
        with self.assertRaises(KeyError):
            A.plan_enabled("nothing", settings())

    def test_the_real_switches_match_the_decision_table(self):
        from harness import switches
        configured = switches.settings(switches.load())
        self.assertTrue(A.plan_enabled("rebook", configured.__getitem__))
        self.assertTrue(A.critique_enabled("options", configured.__getitem__))

    def test_only_options_and_itinerary_are_critiqued(self):
        on = settings(**{"critique.draft_message": "external"})
        self.assertEqual([A.critique_enabled(k, on) for k in ("options", "itinerary", "question", "reply")],
                         [True, True, False, False])
        self.assertFalse(A.critique_enabled("options", settings()))


class AttachTest(DraftBase):
    def setUp(self):
        super().setUp()
        self.trace = EndingTrace()
        self.on = settings(**{"critique.draft_message": "external"})

    def write(self, kind, to_email, body, trip_id):
        return drafts.draft_message(kind, to_email, body, key=f"t-{len(self.messages())}", trip_id=trip_id)

    def messages(self):
        return drafts.list_messages(OMAR_TRIP, limit=50)

    def draft(self, body, kind="options", client=None, switch=None, to=None):
        return A.draft_with_critique(kind, to or self.omar, body, OMAR_TRIP, write=self.write,
                                     client=client or FakeClient([]), trace=self.trace,
                                     switch=switch or self.on)

    def test_with_the_switch_off_the_draft_is_written_straight_even_if_it_would_fail(self):
        out = self.draft(f"{self.bad_flight}", switch=settings())
        self.assertEqual((out.written, out.rounds), (True, 0))
        self.assertEqual(len(self.messages()), 1)
        self.assertEqual(self.trace.lines, [])

    def test_a_passing_draft_is_checked_once_and_written_once(self):
        out = self.draft(f"{self.good_flight} and {self.good_hotel}")
        self.assertEqual((out.written, out.rounds), (True, 1))
        self.assertEqual(len(self.messages()), 1)
        self.assertEqual(self.messages()[0]["status"], "draft")
        self.assertEqual([l["verdict"] for l in self.trace.lines if l["type"] == "critique"], ["pass"])

    def test_a_draft_that_fails_then_passes_is_written_once_as_the_revised_text(self):
        client = FakeClient([f"{self.good_flight}"])
        out = self.draft(f"{self.bad_flight}", client=client)
        self.assertEqual((out.written, out.rounds, len(client.calls)), (True, 2, 1))
        messages = self.messages()
        self.assertEqual([m["body"] for m in messages], [self.good_flight])  # never the failing text
        self.assertEqual(out.record["id"], messages[0]["id"])

    def test_a_draft_still_failing_at_the_bound_writes_nothing_and_ends_the_run(self):
        bad = f"{self.bad_flight}"
        out = self.draft(bad, client=FakeClient([bad] * (K.ROUND_BOUND - 1)))
        self.assertEqual((out.written, out.record, out.rounds), (False, None, K.ROUND_BOUND))
        self.assertEqual(self.messages(), [])
        self.assertIn(self.bad_flight, out.reason)
        self.assertEqual(self.trace.lines[-1]["terminal_reason"], K.HELD_AT_BOUND)

    def test_a_wrong_recipient_is_caught_before_anything_is_written(self):
        out = self.draft(f"{self.good_flight}", to="desk@syn-hotel.example", client=FakeClient([None] * 2))
        self.assertFalse(out.written)
        self.assertEqual(self.messages(), [])

    def test_a_question_is_written_without_a_critique(self):
        out = self.draft("Which date do you prefer?", kind="question")
        self.assertEqual((out.written, out.rounds), (True, 0))
        self.assertEqual(len(self.messages()), 1)
        self.assertEqual([l for l in self.trace.lines if l["type"] == "critique"], [])


if __name__ == "__main__":
    unittest.main()
