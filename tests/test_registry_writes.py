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

    def test_paused_booking_has_no_effect_and_can_resume(self):
        marker = self.tmp / "paused"
        with mock.patch.dict("os.environ", TRAVEL_TOOL_PAUSE_FILE=str(marker)):
            with db.connect() as conn:
                before = conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
            marker.touch()
            self.assertEqual(self.call().content["code"], "tools_paused")
            with db.connect() as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0], before)
            marker.unlink()
            self.assertFalse(self.call().is_error)
            with db.connect() as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0], before + 1)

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
        # M2 reads the committed effect and carries on without another write.
        self.assertEqual(len(calls), 1)
        recovered = [line for line in self.trace.lines()
                     if line.get("type") == "write_recovery" and line.get("exit") == "carry_on"]
        self.assertEqual(len(recovered), 1)
        self.assertEqual(recovered[0]["key"], calls[0])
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
                from harness import runtime
                from tests.test_m2_durability import approve_cancellation_fixture
                with runtime.in_session("write-test"):
                    approve_cancellation_fixture(name, args)
                    first = self.call(name, args)
                    again = self.call(name, args)
                self.assertFalse(first.is_error, str(first))
                self.assertEqual(first.content["id"], again.content["id"])
                lines = [line for line in self.trace.lines() if line.get("type") == "tool_call"]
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
        encoded = __import__("json").dumps(booking["input_schema"])
        self.assertFalse(any(f'"{key}"' in encoded for key in tools.STRICT_LOCAL_KEYWORDS))
        # Provider-schema simplification must not relax the execution boundary.
        result = self.call(args={**self.args, "nights": 0})
        self.assertTrue(result.is_error)
        self.assertEqual(result.content["code"], "invalid_request")

    def test_enum_case_normalizes_before_hook_and_key_but_trace_keeps_original(self):
        args = {**self.args, "kind": "FLIGHT"}
        hook = mock.Mock(return_value=True)
        first = self.call(args=args, hook=hook)
        self.assertFalse(first.is_error)
        hook.assert_called_once_with("draft_booking", self.args)
        self.assertEqual(args["kind"], "FLIGHT")
        self.assertEqual(self.trace.lines()[-1]["input"]["kind"], "FLIGHT")
        again = self.call()
        self.assertEqual(first.content["id"], again.content["id"])
        calls = [line for line in self.trace.lines() if line.get("type") == "tool_call"]
        self.assertEqual(calls[-2]["key"], calls[-1]["key"])

    def test_invalid_enum_still_cannot_write(self):
        with mock.patch.object(registry, "_invoke") as invoke:
            result = self.call(args={**self.args, "kind": "airplane"})
            self.assertEqual(result.content["code"], "invalid_request")
            invoke.assert_not_called()

    def test_bad_write_result_does_not_repeat_or_hide_possible_effect(self):
        real_write = registry.bookings.draft_booking
        def damaged_reply(**kwargs):
            real_write(**kwargs)
            return {"broken": True}
        with mock.patch.object(registry.bookings, "draft_booking", side_effect=damaged_reply) as write:
            result = self.call()
            self.assertEqual(result.content["code"], "invalid_result")
            self.assertIn("may already have happened", result.content["fix"])
            write.assert_called_once()
        matching = [b for b in bookings.list_bookings(trip_id=self.args["trip_id"])
                    if b["item_id"] == self.args["item_id"]]
        self.assertEqual(len(matching), 1)
        self.assertEqual(self.call().content["id"], matching[0]["id"])
