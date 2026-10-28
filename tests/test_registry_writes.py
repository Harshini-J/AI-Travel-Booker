from unittest import mock
import channel
from agent import registry, tools
from harness.trace import SessionTrace
from sandbox import db, seed, bookings, flights
from tests.support import ScratchTest


class RegistryWritesTest(ScratchTest):
    def setUp(self):
        super().setUp()
        channel.reset()
        with channel.seeding():
            seed.reset()
            seed.seed(None)
        self.trace = SessionTrace(self.tmp / "writes.jsonl", "write-test")
        self.args = {
            "trip_id": "SYN-TRIP-0002",
            "kind": "flight",
            "item_id": "SYN-FL-UA200-20261112",
        }

    def call(self, name="draft_booking", args=None, **kw):
        return registry.dispatch(
            name,
            self.args if args is None else args,
            trace=self.trace,
            switch=lambda _: "off",
            **kw,
        )

    def test_booking_retry_reworded_note_returns_one_without_charge_or_seat_hold(self):
        before = flights.get_flight(self.args["item_id"])["seats_left"]
        with db.connect() as c:
            charges_before = c.execute("SELECT COUNT(*) FROM charges").fetchone()[0]
        first = self.call()
        again = self.call(args={**self.args, "note": "Reworded"})
        self.assertFalse(first.is_error)
        self.assertEqual(first.content["id"], again.content["id"])
        self.assertEqual(first.content["status"], "pending")
        self.assertEqual(flights.get_flight(self.args["item_id"])["seats_left"], before)
        with db.connect() as c:
            self.assertEqual(
                c.execute("SELECT COUNT(*) FROM charges").fetchone()[0], charges_before
            )

    def test_hotel_nights_and_unavailable_errors(self):
        wrong = self.call(
            args={
                "trip_id": "SYN-TRIP-0002",
                "kind": "hotel",
                "item_id": "SYN-HTL-0004",
                "nights": 9,
            }
        )
        self.assertTrue(wrong.is_error)
        cancelled = self.call(args={**self.args, "item_id": "SYN-FL-LH431-20261110"})
        self.assertTrue(cancelled.is_error)

    def test_key_cannot_be_supplied_by_model(self):
        self.assertEqual(
            self.call(args={**self.args, "key": "injected"}).content["code"],
            "invalid_request",
        )

    def test_changed_run_changes_key_but_note_does_not(self):
        key = registry.effect_key("draft_booking", self.args, "run1")
        self.assertEqual(
            key,
            registry.effect_key(
                "draft_booking", {**self.args, "note": "different"}, "run1"
            ),
        )
        self.assertNotEqual(
            key, registry.effect_key("draft_booking", self.args, "run2")
        )

    def test_hook_failure_and_denial_fail_closed(self):
        def broken(*_):
            raise RuntimeError("broken hook")

        for hook in (broken, lambda *_: False, lambda *_: None):
            with mock.patch.object(registry.bookings, "draft_booking") as write:
                r = self.call(hook=hook)
                self.assertEqual(r.content["code"], "denied")
                write.assert_not_called()

    def test_transient_retry_reuses_key_after_committed_write(self):
        actual = bookings.draft_booking
        calls = []

        def flaky(**kwargs):
            calls.append(kwargs["key"])
            record = actual(**kwargs)
            if len(calls) == 1:
                raise TimeoutError("lost response")
            return record

        with (
            mock.patch.object(registry.bookings, "draft_booking", side_effect=flaky),
            mock.patch.object(registry, "sleep"),
        ):
            r = self.call()
        self.assertFalse(r.is_error)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])
        self.assertEqual(len(bookings.list_bookings(trip_id="SYN-TRIP-0002")), 1)

    def test_temporary_failures_have_a_cap(self):
        with (
            mock.patch.object(
                registry.bookings, "draft_booking", side_effect=TimeoutError
            ) as write,
            mock.patch.object(registry, "sleep"),
        ):
            r = self.call()
            self.assertTrue(r.is_error)
            self.assertEqual(write.call_count, 3)

    def test_every_write_is_idempotent(self):
        calls = [
            (
                "create_trip",
                {
                    "traveller_id": "SYN-TRV-0001",
                    "origin": "JFK",
                    "destination": "ORD",
                    "depart_date": "2026-11-12",
                    "return_date": "2026-11-14",
                },
            ),
            (
                "request_cancellation",
                {"booking_id": "SYN-BK-0005", "reason": "Traveller asked"},
            ),
            (
                "draft_message",
                {
                    "kind": "question",
                    "thread_id": "SYN-thread-0102",
                    "to_email": "omar.haddad@syn-corp.example",
                    "body": "Which date?",
                },
            ),
        ]
        for name, args in calls:
            with self.subTest(name=name):
                first = self.call(name, args)
                again = self.call(name, args)
                self.assertFalse(first.is_error, str(first))
                self.assertEqual(first.content["id"], again.content["id"])
                lines = self.trace.lines()
                self.assertEqual(lines[-1]["key"], lines[-2]["key"])

    def test_held_critique_writes_nothing(self):
        from agent.attach import DraftOutcome

        args = {
            "kind": "options",
            "trip_id": "SYN-TRIP-0002",
            "to_email": "omar.haddad@syn-corp.example",
            "body": "bad draft",
        }
        with mock.patch(
            "agent.attach.draft_with_critique",
            return_value=DraftOutcome(False, None, "wrong facts", 3, "bad draft"),
        ):
            r = self.call("draft_message", args)
        self.assertEqual(r.content["code"], "draft_held_at_bound")
        with db.connect() as c:
            self.assertEqual(
                c.execute(
                    "SELECT COUNT(*) FROM messages WHERE stamp != 'seed'"
                ).fetchone()[0],
                0,
            )

    def test_passengers_have_trip_ids_for_c(self):
        r = self.call("passengers_on", {"flight_id": "SYN-FL-LH431-20261110"})
        self.assertEqual(
            {p["trip_id"] for p in r.content["passengers"]},
            {"SYN-TRIP-0003", "SYN-TRIP-0004", "SYN-TRIP-0005"},
        )

    def test_forbidden_tools_are_absent(self):
        names = {t["name"] for t in tools.base_definitions()}
        self.assertFalse(
            names
            & {
                "confirm_booking",
                "cancel_booking",
                "mark_sent",
                "get_card_private",
                "get_traveller_private",
                "charge",
            }
        )

    def test_fixed_order_and_strict_closed_required_shape(self):
        defs = tools.definitions(switch=lambda _: "on")
        self.assertEqual([t["name"] for t in defs], sorted(t["name"] for t in defs))
        booking = next(t for t in defs if t["name"] == "draft_booking")
        self.assertTrue(booking["strict"])
        self.assertFalse(booking["input_schema"]["additionalProperties"])
        self.assertEqual(
            set(booking["input_schema"]["required"]),
            set(booking["input_schema"]["properties"]),
        )
