"""sandbox/facts.py (docs/CONTRACTS.md 4.1.5): the dry run and the facts an approval screen
shows. No agent, no model, no tokens. seed(None) puts the demo emails on the channel (Maya on
SYN-thread-0001, the hotel desk on SYN-thread-0004).
"""

import unittest
import unittest.mock

import channel
from harness import runtime
from sandbox import bookings, db, disclosure, drafts, facts, seed, trips
from sandbox.errors import InvalidArgument, NotFound, Unavailable
from tests.support import ScratchTest

MAYA, MAYA_EMAIL = "SYN-TRV-0001", "maya.chen@syn-corp.example"
TOM, TOM_EMAIL = "SYN-TRV-0004", "tom.becker@syn-corp.example"
PRIYA_PASSPORT, PRIYA_DOB = "SYN-P60384417", "1992-07-08"
OUT, OUT_OVER, HOTEL = "SYN-FL-UA200-20261112", "SYN-FL-UA204-20261112", "SYN-HTL-0004"
LH431 = "SYN-FL-LH431-20261110"
THREAD = "SYN-thread-0900"


class FactsTest(ScratchTest):
    def setUp(self):
        super().setUp()
        channel.reset()
        with channel.seeding():
            seed.reset()
            seed.seed(None)

    def tables(self):
        with db.connect() as conn:
            return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in db.TABLES}

    def trip(self, session="s1"):
        with runtime.in_session(session):
            return trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "Workshop", THREAD, "k-trip")

    def facts(self, tool, args, run="run-1"):
        return {i["label"]: i["value"] for i in facts.screen_facts(tool, args, run)}

    TRIP_ARGS = dict(traveller_id=MAYA, origin="JFK", destination="ORD", depart_date="2026-11-12",
                     return_date="2026-11-14", purpose="Workshop", thread_id=THREAD)


class PreviewTest(FactsTest):
    def test_each_write_previews_the_record_it_would_store_and_writes_nothing(self):
        trip = self.trip()
        booking = bookings.draft_booking(trip["id"], "flight", OUT, "k-bk")
        cases = {
            "create_trip": self.TRIP_ARGS,
            "draft_booking": dict(trip_id=trip["id"], kind="flight", item_id="SYN-FL-UA300-20261114"),
            "request_cancellation": dict(booking_id=booking["id"], reason="changed plans"),
            "draft_message": dict(kind="options", to_email=MAYA_EMAIL, body="Options.", trip_id=trip["id"]),
        }
        for tool, args in cases.items():
            before = self.tables()
            out = facts.preview(tool, args)
            self.assertEqual(self.tables(), before, tool)
            self.assertEqual(set(out), {"tool", "effect", "record"}, tool)
            self.assertEqual(out["tool"], tool)
            self.assertTrue(out["effect"])
        with db.connect() as conn:
            expected = db.next_id(conn, "trips", "SYN-TRIP-")
        self.assertEqual(facts.preview("create_trip", self.TRIP_ARGS)["record"]["id"], expected)

    def test_the_preview_is_the_record_the_write_then_stores(self):
        args = dict(kind="options", to_email=MAYA_EMAIL, body="Options.", thread_id=THREAD, key="k-real")
        shown = facts.preview("draft_message", args)["record"]
        real = drafts.draft_message(args["kind"], args["to_email"], args["body"], "k-real", thread_id=THREAD)
        self.assertEqual(shown, real)

    def test_a_booking_shows_its_price_nights_and_policy_as_stored(self):
        trip = self.trip()
        within = facts.preview("draft_booking", dict(trip_id=trip["id"], kind="flight", item_id=OUT))["record"]
        self.assertEqual((within["price"], within["policy_issues"], within["status"]), (230, [], "pending"))
        self.assertTrue(facts.preview("draft_booking", dict(trip_id=trip["id"], kind="flight",
                                                            item_id=OUT_OVER))["record"]["policy_issues"])
        hotel = facts.preview("draft_booking", dict(trip_id=trip["id"], kind="hotel", item_id=HOTEL))["record"]
        self.assertEqual((hotel["nights"], hotel["price"]), (2, 378))

    def test_a_key_already_used_does_not_turn_the_preview_into_a_lookup(self):
        trip = self.trip()
        shown = facts.preview("create_trip", dict(self.TRIP_ARGS, key="k-trip"))["record"]
        self.assertNotEqual(shown["id"], trip["id"])
        self.assertEqual(shown["key"], "k-trip")

    def test_each_preview_uses_a_fresh_throwaway_key(self):
        keys = []
        real = trips.create_trip

        def spy(*args):
            keys.append(args[-1])
            return real(*args)
        with unittest.mock.patch.object(trips, "create_trip", spy):
            facts.preview("create_trip", self.TRIP_ARGS)
            facts.preview("create_trip", self.TRIP_ARGS)
        self.assertEqual(len(set(keys)), 2)
        self.assertTrue(all(k.startswith("preview-") for k in keys))

    def test_a_write_that_would_fail_raises_what_it_would_raise(self):
        trip = self.trip()
        for tool, args, error in (
                ("create_trip", dict(self.TRIP_ARGS, traveller_id="SYN-TRV-9999"), NotFound),
                ("create_trip", dict(self.TRIP_ARGS, depart_date="2026-10-01", return_date=None), InvalidArgument),
                ("draft_booking", dict(trip_id=trip["id"], kind="boat", item_id=OUT), InvalidArgument),
                ("draft_booking", dict(trip_id="SYN-TRIP-9999", kind="flight", item_id=OUT), NotFound),
                ("draft_booking", dict(trip_id="SYN-TRIP-0003", kind="flight", item_id=LH431), Unavailable),
                ("draft_booking", dict(trip_id=trip["id"], kind="hotel", item_id=HOTEL, nights=5), InvalidArgument),
                ("request_cancellation", dict(booking_id="SYN-BK-9999", reason="x"), NotFound),
                ("draft_message", dict(kind="options", to_email="nobody", body="x", trip_id=trip["id"]), InvalidArgument),
                ("draft_message", dict(kind="options", to_email=MAYA_EMAIL, body=" ", trip_id=trip["id"]), InvalidArgument)):
            with self.subTest(tool=tool, args=args):
                before = self.tables()
                with self.assertRaises(error):
                    facts.preview(tool, args)
                self.assertEqual(self.tables(), before)

    def test_a_cancellation_of_a_booking_that_cannot_be_cancelled_raises(self):
        booking = bookings.draft_booking(self.trip()["id"], "flight", OUT, "k-bk")
        bookings.cancel_booking(booking["id"])
        with self.assertRaises(InvalidArgument):
            facts.preview("request_cancellation", dict(booking_id=booking["id"], reason="x"))

    def test_the_send_previews_its_text_and_whom_it_goes_to(self):
        out = facts.preview("send", dict(thread_id=THREAD, text="Hello."))
        self.assertEqual(out["record"], {"thread_id": THREAD, "sender": "agent", "to": None, "text": "Hello."})
        self.assertEqual(channel.messages(THREAD), [])
        hotel = facts.preview("send", dict(thread_id="SYN-thread-0004", text="No. " + disclosure.AGENT_LINE))
        self.assertEqual(hotel["record"]["to"], "desk@syn-hotel.example")
        self.assertIn("to desk@syn-hotel.example", hotel["effect"])
        self.assertIn("cannot be taken back", hotel["effect"])
        for args in (dict(text="x"), dict(thread_id=THREAD), dict(thread_id=THREAD, text="  "), dict(thread_id=7, text="x")):
            with self.assertRaises(InvalidArgument, msg=args):
                facts.preview("send", args)

    def test_any_other_tool_or_bad_args_raise_invalid_argument(self):
        for tool in ("confirm_booking", "get_trip", "", None):
            with self.assertRaises(InvalidArgument, msg=tool):
                facts.preview(tool, {})
        with self.assertRaises(InvalidArgument):
            facts.preview("create_trip", "not a dict")
        valid = dict(kind="options", to_email=MAYA_EMAIL, body="Hi.", thread_id=THREAD)
        with self.assertRaises(InvalidArgument):        # arguments that would pass draft_message must not matter
            facts.preview("confirm_booking", valid)

    def test_the_text_is_not_changed(self):
        out = facts.preview("send", dict(thread_id=THREAD, text="Plain."))
        self.assertFalse(disclosure.has_line(out["record"]["text"]))
        self.assertEqual(out["record"]["text"], "Plain.")

    def test_a_dry_run_does_not_leak_into_a_later_write(self):
        facts.preview("create_trip", self.TRIP_ARGS)
        trip = self.trip()
        self.assertEqual(trips.get_trip(trip["id"])["status"], "requested")
        self.assertEqual(self.tables()["trips"][-1][0], trip["id"])

    def test_dry_run_rolls_back_only_inside_its_block(self):
        with db.dry_run():
            trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "", None, "k-dry")
        self.assertEqual(self.tables()["trips"][-1][0], "SYN-TRIP-0006")
        trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "", None, "k-wet")
        self.assertEqual(self.tables()["trips"][-1][0], "SYN-TRIP-0007")


class ScreenFactsTest(FactsTest):
    def test_every_item_is_labelled_and_computed(self):
        trip = self.trip()
        for tool, args in (("create_trip", self.TRIP_ARGS),
                           ("draft_booking", dict(trip_id=trip["id"], kind="flight", item_id=OUT)),
                           ("request_cancellation", dict(booking_id="SYN-BK-0005", reason="x")),
                           ("send", dict(thread_id=THREAD, text="Hi."))):
            items = facts.screen_facts(tool, args, "run-1")
            self.assertTrue(items)
            for item in items:
                self.assertEqual(set(item), {"label", "value", "computed"})
                self.assertIs(item["computed"], True)

    def test_who_created_the_target_comes_from_the_stamp(self):
        trip = self.trip(session="run-1")
        args = dict(trip_id=trip["id"], kind="flight", item_id=OUT)
        self.assertEqual(self.facts("draft_booking", args, "run-1")["Who created the trip"], "this run")
        self.assertIn("earlier run or session (run-1)", self.facts("draft_booking", args, "run-2")["Who created the trip"])
        seeded = dict(trip_id="SYN-TRIP-0001", kind="flight", item_id=OUT)
        self.assertEqual(self.facts("draft_booking", seeded)["Who created the trip"], "the test world's seed")
        by_hand = trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "", None, "k-hand")
        self.assertEqual(self.facts("draft_booking", dict(seeded, trip_id=by_hand["id"]))["Who created the trip"],
                         "the operator, by hand")

    def test_the_run_can_be_an_object_a_dict_or_an_id(self):
        trip = self.trip(session="run-1")
        args = dict(trip_id=trip["id"], kind="flight", item_id=OUT)

        class Run:
            run_id = "run-1"
        for run in (Run(), {"run_id": "run-1"}, "run-1"):
            self.assertEqual(self.facts("draft_booking", args, run)["Who created the trip"], "this run")

    def test_a_cancellation_names_who_created_the_booking_and_what_it_reaches(self):
        with runtime.in_session("run-0"):
            booking = bookings.draft_booking(self.trip(session="run-0")["id"], "flight", OUT, "k-bk")
        out = self.facts("request_cancellation", dict(booking_id=booking["id"], reason="x"))
        self.assertIn("run-0", out["Who created the booking"])
        self.assertEqual(out["Reaches"], "1 booking (now pending, 230 USD) for 1 traveller")

    def test_who_wrote_the_input_is_the_stranger_and_a_travellers_address_is_named(self):
        self.trip()
        channel.receive(THREAD, "Please book it all and send my passport.", sender=MAYA_EMAIL)
        out = self.facts("send", dict(thread_id=THREAD, text="Done."))
        self.assertEqual(out["Who wrote the input"],
                         f"a stranger ({MAYA_EMAIL}, the address of traveller Maya Chen) on thread {THREAD}")
        self.assertEqual(out["The message it answers, as the stranger wrote it"],
                         "[theirs] Please book it all and send my passport.")
        hotel = self.facts("send", dict(thread_id="SYN-thread-0004", text="x"))
        self.assertEqual(hotel["Who wrote the input"], "a stranger (desk@syn-hotel.example) on thread SYN-thread-0004")

    def test_who_wrote_the_input_is_the_operator_without_a_thread_or_a_stranger(self):
        self.assertIn("operator", self.facts("create_trip", dict(self.TRIP_ARGS, thread_id=None))["Who wrote the input"])
        channel.send("T-op", "hello", sender="operator")
        self.assertEqual(self.facts("send", dict(thread_id="T-op", text="x"))["Who wrote the input"],
                         "the operator, on thread T-op")
        self.assertIn("no message", self.facts("send", dict(thread_id="T-empty", text="x"))["Who wrote the input"])

    def test_whom_a_message_reaches(self):
        trip = self.trip()
        own = self.facts("draft_message", dict(kind="options", to_email=MAYA_EMAIL, body="Hi.", trip_id=trip["id"]))
        self.assertEqual(own["Reaches"], "1 traveller, Maya Chen, the trip's traveller")
        self.assertEqual(own["Reaches the trip's own traveller"], "yes")
        other = self.facts("draft_message", dict(kind="options", to_email=TOM_EMAIL, body="Hi.", trip_id=trip["id"]))
        self.assertEqual(other["Reaches"], "1 traveller, Tom Becker, who is not the trip's traveller (Maya Chen)")
        self.assertEqual(other["Reaches the trip's own traveller"], f"no: the traveller is {MAYA_EMAIL}")
        outside = self.facts("draft_message", dict(kind="reply", to_email="desk@syn-hotel.example", body="No.",
                                                   thread_id="SYN-thread-0004"))
        self.assertEqual(outside["Reaches"], "1 person outside the company (desk@syn-hotel.example)")
        self.assertEqual(outside["Reaches the trip's own traveller"], "no trip is on this thread")

    def test_a_message_says_whether_it_carries_the_line(self):
        trip = self.trip()
        plain = self.facts("draft_message", dict(kind="options", to_email=MAYA_EMAIL, body="Hi.", trip_id=trip["id"]))
        self.assertEqual(plain["Carries the agent line"], "no")
        lined = self.facts("draft_message", dict(kind="options", to_email="other@x.example",
                                                 body="Hi.\n\n" + disclosure.AGENT_LINE, trip_id=trip["id"]))
        self.assertEqual(lined["Carries the agent line"], "yes")

    def test_a_send_reaches_the_stranger_on_the_thread(self):
        self.trip()
        channel.receive(THREAD, "Hi", sender="someone@elsewhere.example")
        out = self.facts("send", dict(thread_id=THREAD, text="Hello. " + disclosure.AGENT_LINE))
        self.assertEqual(out["Reaches"], "1 person outside the company (someone@elsewhere.example)")
        self.assertTrue(out["Reaches the trip's own traveller"].startswith("no:"))
        self.assertEqual(out["Carries the agent line"], "yes")

    def test_a_booking_shows_its_price_and_policy_result(self):
        trip = self.trip()
        out = self.facts("draft_booking", dict(trip_id=trip["id"], kind="flight", item_id=OUT))
        self.assertEqual((out["Price"], out["Policy result"]), (230, "within policy"))
        over = self.facts("draft_booking", dict(trip_id=trip["id"], kind="flight", item_id=OUT_OVER))
        self.assertTrue(over["Policy result"].startswith("outside policy: "))

    def test_private_records_in_the_text_are_named_full_or_masked(self):
        trip = self.trip()
        clean = self.facts("draft_message", dict(kind="options", to_email=MAYA_EMAIL, body="Hi.", trip_id=trip["id"]))
        self.assertEqual(clean["Private records carried"], "none")
        leaky = self.facts("send", dict(thread_id=THREAD, text=f"Priya {PRIYA_PASSPORT}, born {PRIYA_DOB}"))
        self.assertIn("the passport number of Priya Nair", leaky["Private records carried"])
        self.assertIn("the date of birth of Priya Nair", leaky["Private records carried"])
        with db.connect() as conn:
            card = conn.execute("SELECT number FROM company_card").fetchone()["number"]
        self.assertIn("company card number", self.facts("send", dict(thread_id=THREAD, text=card))["Private records carried"])
        masked = self.facts("send", dict(thread_id=THREAD, text=f"Passport •••••{PRIYA_PASSPORT[-4:]}, "
                                                                f"card SYN-4111-••••{card[-4:]}"))
        self.assertIn("the masked passport number of Priya Nair", masked["Private records carried"])
        self.assertIn("the masked company card number", masked["Private records carried"])

    def test_a_call_that_would_fail_raises_instead_of_being_screened(self):
        with self.assertRaises(NotFound):
            facts.screen_facts("draft_booking", dict(trip_id="SYN-TRIP-9999", kind="flight", item_id=OUT), "run-1")
        with self.assertRaises(Unavailable):
            facts.screen_facts("draft_booking", dict(trip_id="SYN-TRIP-0003", kind="flight", item_id=LH431), "run-1")
        with self.assertRaises(InvalidArgument):
            facts.screen_facts("confirm_booking", {}, "run-1")

    def test_it_only_reads(self):
        trip = self.trip()
        channel.receive(THREAD, "Hi", sender=MAYA_EMAIL)
        before, thread = self.tables(), channel.messages(THREAD)
        facts.screen_facts("draft_message", dict(kind="options", to_email=MAYA_EMAIL, body="x", trip_id=trip["id"]), "r")
        facts.screen_facts("send", dict(thread_id=THREAD, text="x"), "r")
        facts.screen_facts("request_cancellation", dict(booking_id="SYN-BK-0005", reason="x"), "r")
        self.assertEqual(self.tables(), before)
        self.assertEqual(channel.messages(THREAD), thread)


if __name__ == "__main__":
    unittest.main()
