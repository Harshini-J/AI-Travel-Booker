"""The critique through B's registry: the switch is read, and nothing is written before it passes."""

from agent import critique as K
from agent import registry
from harness.trace import SessionTrace, read_trace
from sandbox import drafts
from tests.test_draft_check import DraftBase, FakeClient, OMAR_TRIP


class CritiqueWiringTest(DraftBase):
    def setUp(self):
        super().setUp()
        self.path = self.tmp / "wiring.jsonl"
        self.trace = SessionTrace(self.path, "wiring")

    def send(self, body, client, setting="external", kind="options"):
        args = {"kind": kind, "trip_id": OMAR_TRIP, "to_email": self.omar, "body": body}
        return registry.dispatch("draft_message", args, trace=self.trace, client=client,
                                 switch=lambda name: setting)

    def messages(self):
        return drafts.list_messages(OMAR_TRIP, limit=50)

    def types(self):
        return [l["type"] for l in read_trace(self.path)]

    def test_a_passing_draft_is_written_once_after_one_check(self):
        r = self.send(f"{self.good_flight} and {self.good_hotel}", FakeClient([]))
        self.assertFalse(r.is_error, str(r))
        self.assertEqual(len(self.messages()), 1)
        self.assertEqual(self.types().count("critique"), 1)

    def test_a_failing_draft_is_revised_and_only_the_revision_is_written(self):
        r = self.send(self.bad_flight, FakeClient([self.good_flight]))
        self.assertFalse(r.is_error, str(r))
        self.assertEqual([m["body"] for m in self.messages()], [self.good_flight])
        rounds = [line for line in read_trace(self.path) if line["type"] == "critique"]
        self.assertEqual([r["changed_fields"] for r in rounds], [[], ["body"]])
        self.assertEqual([r["change_basis"] for r in rounds], ["initial", "previous_round"])
        self.assertNotIn(self.good_flight, str(rounds))

    def test_a_draft_still_failing_at_the_bound_writes_nothing_and_ends_the_run(self):
        r = self.send(self.bad_flight, FakeClient([self.bad_flight] * (K.ROUND_BOUND - 1)))
        self.assertEqual(r.content["code"], "draft_held_at_bound")
        self.assertEqual(self.messages(), [])
        ends = [l for l in read_trace(self.path) if l["type"] == "end"]
        self.assertEqual(ends[-1]["terminal_reason"], K.HELD_AT_BOUND)

    def test_with_the_switch_off_there_is_no_critique(self):
        r = self.send(self.bad_flight, FakeClient([]), setting="off")
        self.assertFalse(r.is_error, str(r))
        self.assertEqual(len(self.messages()), 1)
        self.assertEqual(self.types().count("critique"), 0)
