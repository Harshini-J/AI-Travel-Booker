"""sandbox/effects.py (docs/CONTRACTS.md 4.1.2 and 4.1.3): did a keyed write happen, and the
compensation for each agent write. No agent, no model, no tokens.
"""

import sqlite3
import unittest
from unittest import mock

import channel
from harness import runtime
from sandbox import bookings, db, drafts, effects, seed, trips
from sandbox.errors import InvalidArgument, NotFound, Unavailable
from tests.support import ScratchTest

MAYA, MAYA_EMAIL = "SYN-TRV-0001", "maya.chen@syn-corp.example"
OUT = "SYN-FL-UA200-20261112"


class EffectsTest(ScratchTest):
    def setUp(self):
        super().setUp()
        channel.reset()
        with channel.seeding():
            seed.reset()
            seed.seed(None)

    def trip(self, key="k-trip", session="s1"):
        with runtime.in_session(session):
            return trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "Workshop", "SYN-thread-0900", key)

    def booking(self, trip_id, key="k-bk", session="s1"):
        with runtime.in_session(session):
            return bookings.draft_booking(trip_id, "flight", OUT, key)

    def message(self, trip_id, key="k-msg", session="s1"):
        with runtime.in_session(session):
            return drafts.draft_message("options", MAYA_EMAIL, "Options.", key, trip_id=trip_id)

    def tables(self):
        with db.connect() as conn:
            return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY rowid")]
                    for t in db.TABLES}


class EffectForKeyTest(EffectsTest):
    def test_a_key_nothing_wrote_has_not_happened(self):
        self.assertEqual(effects.effect_for_key("never-used"), {"happened": False})

    def test_an_empty_or_missing_key_is_a_callers_bug(self):
        for key in (None, "", "   ", 7):
            with self.assertRaises(InvalidArgument, msg=repr(key)):
                effects.effect_for_key(key)

    def test_each_of_the_four_writes_is_found_by_its_key(self):
        trip = self.trip()
        booking = self.booking(trip["id"])
        message = self.message(trip["id"])
        with runtime.in_session("s2"):
            bookings.request_cancellation(booking["id"], "changed plans", "k-cancel")
        cases = {"k-trip": ("create_trip", trip["id"], "pending"),     # a booking is on it now
                 "k-bk": ("draft_booking", booking["id"], "cancel_requested"),
                 "k-cancel": ("request_cancellation", booking["id"], "cancel_requested"),
                 "k-msg": ("draft_message", message["id"], "draft")}
        for key, (tool, record_id, status) in cases.items():
            found = effects.effect_for_key(key)
            self.assertTrue(found["happened"], key)
            self.assertEqual((found["tool"], found["id"], found["status"]), (tool, record_id, status), key)
            self.assertEqual(found["record"]["id"], record_id, key)

    def test_the_stamp_says_who_wrote_it(self):
        trip = self.trip(session="run-a")
        self.assertEqual(effects.effect_for_key("k-trip")["stamp"], "run-a")
        self.assertEqual(effects.effect_for_key("k-trip")["id"], trip["id"])

    def test_a_cancellation_carries_the_stamp_of_the_request_not_of_the_booking(self):
        booking = self.booking(self.trip()["id"], session="run-a")
        with runtime.in_session("run-b"):
            bookings.request_cancellation(booking["id"], "changed plans", "k-cancel")
        self.assertEqual(effects.effect_for_key("k-bk")["stamp"], "run-a")
        self.assertEqual(effects.effect_for_key("k-cancel")["stamp"], "run-b")

    def test_a_dismissed_cancellation_is_still_found(self):
        booking = self.booking(self.trip()["id"])
        bookings.request_cancellation(booking["id"], "changed plans", "k-cancel")
        bookings.dismiss_cancellation(booking["id"])
        found = effects.effect_for_key("k-cancel")
        self.assertTrue(found["happened"])
        self.assertEqual(found["status"], "pending")

    def test_a_write_retried_under_its_key_leaves_one_effect(self):
        trip = self.trip()
        first = self.booking(trip["id"])
        again = self.booking(trip["id"])
        self.assertEqual(first["id"], again["id"])
        with db.connect() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM bookings WHERE key = 'k-bk'").fetchone()[0], 1)

    def test_it_only_reads(self):
        trip = self.trip()
        self.message(trip["id"])
        before = self.tables()
        for key in ("k-trip", "k-msg", "nothing"):
            effects.effect_for_key(key)
        self.assertEqual(self.tables(), before)

    def test_an_unreadable_sandbox_raises_unavailable(self):
        with mock.patch("sandbox.db.sqlite3.connect", side_effect=sqlite3.OperationalError("database is locked")):
            with self.assertRaises(Unavailable) as ctx:
                effects.effect_for_key("k-trip")
        self.assertEqual(ctx.exception.code, "unavailable")
        self.assertIn("escalate", ctx.exception.fix)


class CompensateTest(EffectsTest):
    def test_an_empty_trip_is_closed(self):
        trip = self.trip()
        out = effects.compensate("create_trip", trip["id"])
        self.assertEqual(out["compensation"], "trips.close_empty_trip")
        self.assertEqual(out["result"]["status"], "cancelled")

    def test_a_trip_with_a_live_booking_is_left_alone(self):
        trip = self.trip()
        booking = self.booking(trip["id"])
        out = effects.compensate("create_trip", trip["id"])
        self.assertEqual((out["compensation"], out["result"]), ("none", None))
        self.assertIn(booking["id"], out["reason"])
        self.assertIn("undo the writes on it first", out["reason"])
        self.assertEqual(trips.get_trip(trip["id"])["status"], "pending")

    def test_a_trip_whose_bookings_were_all_undone_is_already_cancelled(self):
        trip = self.trip()
        booking = self.booking(trip["id"])
        effects.compensate("draft_booking", booking["id"])
        out = effects.compensate("create_trip", trip["id"])
        self.assertEqual(out["compensation"], "none")
        self.assertIn("already cancelled", out["reason"])

    def test_a_trip_whose_only_message_was_discarded_is_closed(self):
        trip = self.trip()
        message = self.message(trip["id"])
        effects.compensate("draft_message", message["id"])
        out = effects.compensate("create_trip", trip["id"])
        self.assertEqual(out["compensation"], "trips.close_empty_trip")
        self.assertEqual(trips.get_trip(trip["id"])["status"], "cancelled")

    def test_the_page_shortcut_still_refuses_a_trip_with_any_child(self):
        trip = self.trip()
        message = self.message(trip["id"])
        drafts.discard(message["id"])
        with self.assertRaises(InvalidArgument):
            trips.close_empty_trip(trip["id"])

    def test_a_pending_booking_is_cancelled_once(self):
        booking = self.booking(self.trip()["id"])
        out = effects.compensate("draft_booking", booking["id"])
        self.assertEqual((out["compensation"], out["result"]["status"]), ("bookings.cancel_booking", "cancelled"))
        again = effects.compensate("draft_booking", booking["id"])
        self.assertEqual(again["compensation"], "none")
        self.assertIn("already cancelled", again["reason"])

    def test_a_booking_the_operator_confirmed_is_not_cancelled_by_rollback(self):
        booking = self.booking(self.trip()["id"])
        bookings.confirm_booking(booking["id"])
        out = effects.compensate("draft_booking", booking["id"])
        self.assertEqual(out["compensation"], "none")
        self.assertIn("confirmed by the operator", out["reason"])
        self.assertEqual(bookings.list_bookings(booking_ids=[booking["id"]])[0]["status"], "confirmed")

    def test_a_booking_with_a_cancellation_requested_waits_for_that_to_be_undone(self):
        booking = self.booking(self.trip()["id"])
        bookings.request_cancellation(booking["id"], "changed plans", "k-cancel")
        out = effects.compensate("draft_booking", booking["id"])
        self.assertEqual(out["compensation"], "none")
        self.assertIn("undo that first", out["reason"])

    def test_a_cancellation_request_is_dismissed_once(self):
        booking = self.booking(self.trip()["id"])
        bookings.request_cancellation(booking["id"], "changed plans", "k-cancel")
        out = effects.compensate("request_cancellation", booking["id"])
        self.assertEqual((out["compensation"], out["result"]["status"]), ("bookings.dismiss_cancellation", "pending"))
        again = effects.compensate("request_cancellation", booking["id"])
        self.assertEqual(again["compensation"], "none")

    def test_a_draft_is_discarded_and_a_sent_message_is_not_touched(self):
        trip = self.trip()
        draft = self.message(trip["id"], key="k-draft")
        sent = self.message(trip["id"], key="k-sent")
        drafts.mark_sent(sent["id"])
        out = effects.compensate("draft_message", draft["id"])
        self.assertEqual((out["compensation"], out["result"]["status"]), ("drafts.discard", "discarded"))
        refused = effects.compensate("draft_message", sent["id"])
        self.assertEqual(refused["compensation"], "none")
        self.assertIn("cannot be taken back", refused["reason"])
        self.assertEqual(drafts.list_messages(trip["id"], "sent")[0]["id"], sent["id"])

    def test_a_whole_run_is_undone_newest_first(self):
        trip = self.trip()
        first = self.booking(trip["id"], "k-1")
        from sandbox import flights
        incoming = flights.search_flights("ORD", "JFK", "2026-11-14")[0]
        with runtime.in_session("s1"):
            second = bookings.draft_booking(trip["id"], "flight", incoming["id"], "k-2")
        message = self.message(trip["id"])
        undone = [effects.compensate("draft_message", message["id"]),
                  effects.compensate("draft_booking", second["id"]),
                  effects.compensate("draft_booking", first["id"]),
                  effects.compensate("create_trip", trip["id"])]
        self.assertEqual([u["compensation"] for u in undone],
                         ["drafts.discard", "bookings.cancel_booking", "bookings.cancel_booking", "none"])
        self.assertEqual(trips.get_trip(trip["id"])["status"], "cancelled")

    def test_a_tool_with_no_compensation_says_none(self):
        for tool in ("send_question", "confirm_booking"):
            out = effects.compensate(tool, "SYN-BK-0001")
            self.assertEqual((out["compensation"], out["result"]), ("none", None), tool)
            self.assertIn("no compensation", out["reason"])

    def test_an_unknown_record_is_not_found(self):
        for tool in effects.TOOLS:
            with self.assertRaises(NotFound, msg=tool):
                effects.compensate(tool, "SYN-NOPE-9999")


if __name__ == "__main__":
    unittest.main()
