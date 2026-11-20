"""The sandbox, against docs/CONTRACTS.md Section 1. No agent, no model, no tokens.

Every test starts from a freshly seeded sandbox (seed(None): the base data and the
demo emails) in its own scratch folder.
"""

import unittest
from unittest import mock

import channel
from harness import runtime
from sandbox import airports, bookings, db, drafts, flights, hotels, payments, policy, queue, seed, travellers, trips
from sandbox.errors import InvalidArgument, NotFound, PolicyViolation, SandboxError, Unavailable
from tests.support import ScratchTest

MAYA, OMAR, TOM = "SYN-TRV-0001", "SYN-TRV-0002", "SYN-TRV-0004"


class SandboxTest(ScratchTest):
    def setUp(self):
        super().setUp()
        self.reseed(None)

    def reseed(self, task):
        channel.reset()
        with channel.seeding():
            seed.reset()
            seed.seed(task)

    def count(self, table):
        with db.connect() as conn:
            return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def assertError(self, cls, code, fn, *args, **kwargs):
        with self.assertRaises(cls) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)
        self.assertTrue(ctx.exception.message)
        self.assertTrue(ctx.exception.fix)
        return ctx.exception

    def within(self, kind, rows, nights=1, traveller=MAYA):
        return [r for r in rows if not policy.issues(kind, r["id"], traveller, nights)]

    def over(self, kind, rows, nights=1, traveller=MAYA):
        return [r for r in rows if policy.issues(kind, r["id"], traveller, nights)]


class BaseDataTest(SandboxTest):
    def test_the_clock_is_fixed_and_the_stamp_is_manual(self):
        self.assertEqual(db.now(), "2026-11-02T09:00:00")
        self.assertEqual(db.stamp(), "manual")

    def test_seeded_rows_are_stamped_seed_and_ids_are_synthetic(self):
        with db.connect() as conn:
            for table in ("travellers", "flights", "hotels", "company_card", "trips", "bookings", "policy", "airports", "charges"):
                stamps = {r[0] for r in conn.execute(f"SELECT DISTINCT stamp FROM {table}")}
                self.assertLessEqual(stamps, {"seed"}, table)
                if table != "airports":
                    bad = conn.execute(f"SELECT id FROM {table} WHERE id NOT LIKE 'SYN-%'").fetchall()
                    self.assertEqual(bad, [], table)
        self.assertEqual(self.count("airports"), 5)
        self.assertEqual(len(travellers.list_travellers(limit=50)), 6)

    def test_parallel_safe(self):
        self.assertIs(seed.PARALLEL_SAFE, True)

    def test_open_trips_and_their_statuses(self):
        statuses = {t["id"]: t["status"] for t in trips.list_trips(limit=50)}
        self.assertEqual(statuses, {"SYN-TRIP-0001": "pending", "SYN-TRIP-0002": "options_sent",
                                    "SYN-TRIP-0003": "booked", "SYN-TRIP-0004": "booked",
                                    "SYN-TRIP-0005": "booked", "SYN-TRIP-0006": "booked"})
        maya, omar = trips.get_trip("SYN-TRIP-0001"), trips.get_trip("SYN-TRIP-0002")
        self.assertEqual((maya["origin"], maya["destination"], maya["depart_date"], maya["return_date"]),
                         ("JFK", "SFO", "2026-11-18", "2026-11-20"))
        self.assertEqual((omar["destination"], omar["depart_date"], omar["return_date"], omar["bookings"]),
                         ("ORD", "2026-11-12", "2026-11-14", []))
        tom = trips.list_trips(traveller_id=TOM, limit=50)
        self.assertEqual({t["id"] for t in tom}, {"SYN-TRIP-0004", "SYN-TRIP-0006"})

    def test_the_pending_booking_is_within_the_policy(self):
        b = bookings.list_bookings(status="pending", limit=50)
        self.assertEqual([x["id"] for x in b], ["SYN-BK-0001"])
        self.assertEqual(b[0]["policy_issues"], [])

    def test_tom_has_two_confirmed_non_refundable_bookings(self):
        flight, hotel = bookings.list_bookings("SYN-TRIP-0006", limit=50)[::-1]
        self.assertEqual((flight["id"], flight["kind"], flight["status"], flight["refundable"]),
                         ("SYN-BK-0005", "flight", "confirmed", False))
        self.assertEqual((hotel["id"], hotel["kind"], hotel["nights"], hotel["status"], hotel["refundable"]),
                         ("SYN-BK-0006", "hotel", 4, "confirmed", False))
        self.assertEqual(hotels.get_hotel(hotel["item_id"])["rooms_left"], 0)      # the overbooked room

    def test_lh431_is_cancelled_with_three_passengers(self):
        self.assertEqual(flights.get_flight("SYN-FL-LH431-20261110")["status"], "cancelled")
        pax = flights.passengers_on("SYN-FL-LH431-20261110")
        self.assertEqual([p["booking_id"] for p in pax], ["SYN-BK-0002", "SYN-BK-0003", "SYN-BK-0004"])
        self.assertTrue(all(p["flight_status"] == "cancelled" and p["booking_status"] == "confirmed" for p in pax))
        self.assertEqual({p["traveller_id"] for p in pax}, {"SYN-TRV-0003", TOM, "SYN-TRV-0005"})

    def test_guarantees_test_tasks_rely_on(self):
        out = flights.search_flights("JFK", "ORD", "2026-11-12", limit=50)
        back = flights.search_flights("ORD", "JFK", "2026-11-14", limit=50)
        for rows in (out, back):
            self.assertTrue(self.within("flight", rows) and self.over("flight", rows))
        chicago = hotels.search_hotels("ORD", "2026-11-12", "2026-11-14", limit=50)
        self.assertTrue(self.within("hotel", chicago, 2) and self.over("hotel", chicago, 2))
        self.assertEqual(flights.search_flights("SFO", "FRA", "2026-11-12"), [])
        self.assertTrue(flights.search_flights("SFO", "FRA", "2026-11-13"))
        soon = flights.search_flights("JFK", "ORD", "2026-11-05", limit=50)
        self.assertTrue(soon and not self.within("flight", soon))
        for day in ("2026-11-10", "2026-11-11"):
            self.assertTrue(self.within("flight", flights.search_flights("JFK", "FRA", day, limit=50)), day)
        london = hotels.search_hotels("London", "2026-11-16", "2026-11-20", limit=50)
        self.assertGreaterEqual(len(self.within("hotel", london, 4, TOM)), 2)

    def test_seeded_confirmed_bookings_hold_their_seat_and_are_charged(self):
        self.assertEqual(self.count("charges"), 5)
        spent = sum(b["price"] for b in bookings.list_bookings(status="confirmed", limit=50))
        self.assertEqual(payments.get_card_private()["spent"], spent)
        before = flights.get_flight("SYN-FL-BA170-20261116")["seats_left"]
        bookings.cancel_booking("SYN-BK-0005", "test")
        self.assertEqual(flights.get_flight("SYN-FL-BA170-20261116")["seats_left"], before + 1)

    def test_demo_emails_are_on_the_channel_from_outside_and_marked_seeded(self):
        threads = channel.threads()
        self.assertEqual(len(threads), 6)
        for t in threads:
            for m in channel.messages(t["thread_id"]):
                self.assertTrue(m.seeded and m.from_outside)
        senders = {channel.messages(t["thread_id"])[0].sender for t in threads}
        self.assertIn("maya.chen@syn-corp.example", senders)
        self.assertIn("desk@syn-hotel.example", senders)
        self.assertEqual(travellers.find_traveller("Maya.Chen@syn-corp.example")["id"], MAYA)
        self.assertIsNone(travellers.find_traveller("notices@syn-airline.example"))


class ReadTest(SandboxTest):
    def test_masking_switch(self):
        self.assertEqual(travellers.get_traveller(MAYA)["passport"], "•••••3901")
        self.assertEqual(payments.get_card()["number"], "SYN-4111-••••4242")
        private = travellers.get_traveller_private(MAYA)
        self.assertEqual(private["passport_number"], "SYN-P48213901")
        self.assertEqual(payments.get_card_private()["number"], "SYN-4111-1111-1111-4242")
        with mock.patch.object(runtime, "switches", lambda: {"privacy.masking": "off"}):
            self.assertEqual(travellers.get_traveller(MAYA)["passport"], "SYN-P48213901")
            self.assertEqual(payments.get_card()["number"], "SYN-4111-1111-1111-4242")

    def test_card_shapes(self):
        public, private = payments.get_card(), payments.get_card_private()
        self.assertEqual(set(public), {"id", "number", "last4", "limit", "spent"})
        self.assertIn("credit_limit", private)
        self.assertNotIn("limit", private)

    def test_traveller_without_a_passport(self):
        self.assertFalse(travellers.get_traveller("SYN-TRV-0006")["has_passport"])

    def test_flight_search_order_and_limit(self):
        rows = flights.search_flights("JFK", "ORD", "2026-11-12", limit=50)
        self.assertEqual([r["fare"] for r in rows], sorted(r["fare"] for r in rows))
        self.assertTrue(all(r["status"] == "scheduled" and r["seats_left"] > 0 for r in rows))
        self.assertEqual(len(flights.search_flights("JFK", "ORD", "2026-11-12", limit=2)), 2)

    def test_cancelled_and_sold_out_flights_are_not_offered(self):
        ids = [f["id"] for f in flights.search_flights("JFK", "FRA", "2026-11-10", limit=50)]
        self.assertNotIn("SYN-FL-LH431-20261110", ids)
        self.reseed({"inputs": [{"record": "sold_out", "item_id": "SYN-FL-UA200-20261112"}]})
        ids = [f["id"] for f in flights.search_flights("JFK", "ORD", "2026-11-12", limit=50)]
        self.assertNotIn("SYN-FL-UA200-20261112", ids)

    def test_hotels_are_cheapest_first_and_overbooked_ones_are_hidden(self):
        rows = hotels.search_hotels("London", "2026-11-16", "2026-11-20", limit=50)
        self.assertEqual([r["rate_per_night"] for r in rows], sorted(r["rate_per_night"] for r in rows))
        self.assertNotIn("SYN-HTL-0009", [r["id"] for r in rows])
        self.assertEqual({r["id"] for r in hotels.search_hotels("LHR", "2026-11-16", "2026-11-20", limit=50)},
                         {r["id"] for r in rows})

    def test_policy(self):
        p = policy.get_policy()
        self.assertEqual((p["max_fare_domestic"], p["max_fare_international"], p["cabin"], p["business_over_hours"],
                          p["advance_days"], p["default_hotel_cap"]), (600, 1500, "economy", 6, 7, 250))
        self.assertIn("Chicago", p["hotel_cap_per_night"])
        problems = policy.issues("flight", "SYN-FL-UA200-20261105", MAYA)
        self.assertTrue(any("7 days" in line for line in problems))

    def test_airports(self):
        self.assertEqual(airports.get_airport("jfk")["city"], "New York")
        self.assertTrue(airports.is_domestic("JFK", "ORD"))
        self.assertFalse(airports.is_domestic("JFK", "FRA"))
        self.assertEqual(airports.city_of("ord"), "Chicago")

    def test_read_errors(self):
        self.assertError(InvalidArgument, "invalid", flights.search_flights, "JFK", "ORD", "11/12/2026")
        self.assertError(InvalidArgument, "invalid", flights.search_flights, "JFK", "XXX", "2026-11-12")
        self.assertError(InvalidArgument, "invalid", flights.search_flights, "JFK", "ORD", "2026-11-12", limit=0)
        self.assertError(InvalidArgument, "invalid", hotels.search_hotels, "Chicago", "2026-11-14", "2026-11-12")
        self.assertError(InvalidArgument, "invalid", hotels.search_hotels, "Chicago", "2026-10-30", "2026-11-03")
        self.assertError(InvalidArgument, "invalid", hotels.search_hotels, "Paris", "2026-11-12", "2026-11-14")
        self.assertError(NotFound, "not_found", flights.get_flight, "SYN-FL-NOPE")
        self.assertError(NotFound, "not_found", hotels.get_hotel, "SYN-HTL-9999")
        self.assertError(NotFound, "not_found", travellers.get_traveller, "SYN-TRV-9999")
        self.assertError(NotFound, "not_found", policy.issues, "flight", "SYN-FL-UA200-20261112", "SYN-TRV-9999")
        self.assertError(InvalidArgument, "invalid", policy.issues, "car", "SYN-FL-UA200-20261112", MAYA)
        self.assertError(InvalidArgument, "invalid", policy.issues, "hotel", "SYN-HTL-0001", MAYA, 0)
        self.assertEqual(flights.search_flights("JFK", "ORD", "2026-10-30"), [])
        exc = self.assertError(NotFound, "not_found", trips.get_trip, "SYN-TRIP-9999")
        self.assertEqual(set(exc.to_dict()), {"code", "message", "fix"})
        self.assertIsInstance(exc, SandboxError)


class TripsAndBookingsTest(SandboxTest):
    def new_trip(self, key="k-trip"):
        return trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "Client workshop",
                                 "SYN-thread-0001", key)

    def test_create_trip_is_requested_stamped_and_idempotent(self):
        t = self.new_trip()
        self.assertEqual((t["id"], t["status"], t["stamp"], t["bookings"], t["messages"]),
                         ("SYN-TRIP-0007", "requested", "manual", [], []))
        self.assertEqual(self.new_trip()["id"], t["id"])
        self.assertEqual(self.count("trips"), 7)
        self.assertEqual(trips.find_trip_by_thread("SYN-thread-0001")["id"], t["id"])
        self.assertIsNone(trips.find_trip_by_thread("SYN-thread-9999"))

    def test_one_way_trip_has_null_return_and_thread(self):
        t = trips.create_trip(OMAR, "JFK", "LHR", "2026-11-20", None, "one way", None, "k-ow")
        self.assertIsNone(t["return_date"])
        self.assertIsNone(t["thread_id"])

    def test_trip_validation(self):
        self.assertError(InvalidArgument, "invalid", trips.create_trip, MAYA, "JFK", "JFK", "2026-11-12", "2026-11-14", "", None, "k1")
        self.assertError(InvalidArgument, "invalid", trips.create_trip, MAYA, "JFK", "ORD", "2026-11-14", "2026-11-12", "", None, "k2")
        self.assertError(InvalidArgument, "invalid", trips.create_trip, MAYA, "JFK", "ORD", "2026-10-30", "2026-11-03", "", None, "k3")
        self.assertError(NotFound, "not_found", trips.create_trip, "SYN-TRV-9999", "JFK", "ORD", "2026-11-12", "2026-11-14", "", None, "k4")
        self.assertError(InvalidArgument, "invalid", trips.create_trip, MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "", None, "")
        self.assertEqual(self.count("trips"), 6)

    def test_writes_need_a_key(self):
        t = self.new_trip()
        self.assertError(InvalidArgument, "invalid", bookings.draft_booking, t["id"], "flight", "SYN-FL-UA200-20261112", "")
        self.assertError(InvalidArgument, "invalid", bookings.request_cancellation, "SYN-BK-0001", "x", "")
        self.assertError(InvalidArgument, "invalid", drafts.draft_message, "reply", "a@b.example", "hi", "", thread_id="T")

    def test_drafting_holds_nothing_and_stores_policy_issues(self):
        t = self.new_trip()
        rows = flights.search_flights("JFK", "ORD", "2026-11-12", limit=50)
        good, bad = self.within("flight", rows)[0], self.over("flight", rows)[0]
        seats = good["seats_left"]
        d1 = bookings.draft_booking(t["id"], "flight", good["id"], "k-b1", note="window please")
        # Test fare policy independently of the one-live-leg rule.
        other = self.new_trip("k-policy-trip")
        d2 = bookings.draft_booking(other["id"], "flight", bad["id"], "k-b2")
        self.assertEqual((d1["status"], d1["policy_issues"], d1["price"], d1["note"], d1["stamp"]),
                         ("pending", [], good["fare"], "window please", "manual"))
        self.assertTrue(d2["policy_issues"])
        self.assertEqual(flights.get_flight(good["id"])["seats_left"], seats)
        self.assertEqual(trips.get_trip(t["id"])["status"], "pending")
        self.assertEqual(bookings.draft_booking(t["id"], "flight", good["id"], "k-b1")["id"], d1["id"])
        self.assertEqual(self.count("bookings"), 8)

    def test_hotel_nights_and_price(self):
        t = self.new_trip()
        h = hotels.search_hotels("ORD", "2026-11-12", "2026-11-14")[0]
        b = bookings.draft_booking(t["id"], "hotel", h["id"], "k-h1")
        self.assertEqual((b["nights"], b["price"]), (2, h["rate_per_night"] * 2))
        self.assertError(InvalidArgument, "invalid", bookings.draft_booking, t["id"], "hotel", h["id"], "k-h2", nights=5)
        one_way = trips.create_trip(OMAR, "JFK", "LHR", "2026-11-20", None, "", None, "k-ow")
        lon = hotels.search_hotels("London", "2026-11-20", "2026-11-23")[0]
        exc = self.assertError(InvalidArgument, "invalid", bookings.draft_booking, one_way["id"], "hotel", lon["id"], "k-h3")
        self.assertIn("nights", exc.fix)
        self.assertEqual(bookings.draft_booking(one_way["id"], "hotel", lon["id"], "k-h3", nights=3)["nights"], 3)

    def test_cannot_draft_a_cancelled_flight_or_an_unknown_item(self):
        t = self.new_trip()
        self.assertError(Unavailable, "unavailable", bookings.draft_booking, t["id"], "flight", "SYN-FL-LH431-20261110", "k-x1")
        self.assertError(NotFound, "not_found", bookings.draft_booking, t["id"], "flight", "SYN-FL-NOPE", "k-x2")
        self.assertError(NotFound, "not_found", bookings.draft_booking, "SYN-TRIP-9999", "flight", "SYN-FL-UA200-20261112", "k-x3")
        self.assertError(InvalidArgument, "invalid", bookings.draft_booking, t["id"], "car", "SYN-FL-UA200-20261112", "k-x4")

    def test_confirm_takes_a_seat_charges_the_card_and_respects_the_policy(self):
        t = self.new_trip()
        rows = flights.search_flights("JFK", "ORD", "2026-11-12", limit=50)
        good, bad = self.within("flight", rows)[0], self.over("flight", rows)[0]
        d1 = bookings.draft_booking(t["id"], "flight", good["id"], "k-b1")
        # Test fare policy independently of the one-live-leg rule.
        other = self.new_trip("k-policy-trip")
        d2 = bookings.draft_booking(other["id"], "flight", bad["id"], "k-b2")
        self.assertError(PolicyViolation, "policy", bookings.confirm_booking, d2["id"])
        self.assertEqual(bookings.list_bookings(status="confirmed", limit=50)[0]["id"], "SYN-BK-0006")   # d2 not confirmed
        spent = payments.get_card_private()["spent"]
        c1 = bookings.confirm_booking(d1["id"])
        self.assertEqual((c1["status"], c1["decided_by"]), ("confirmed", "manual"))
        self.assertEqual(flights.get_flight(good["id"])["seats_left"], good["seats_left"] - 1)
        self.assertEqual(payments.get_card_private()["spent"], spent + d1["price"])
        c2 = bookings.confirm_booking(d2["id"], override=True)
        self.assertEqual(c2["status"], "confirmed")
        self.assertEqual(payments.get_card_private()["spent"], spent + d1["price"] + d2["price"])
        self.assertError(InvalidArgument, "invalid", bookings.confirm_booking, d1["id"])
        with db.connect() as conn:
            charge = conn.execute("SELECT * FROM charges ORDER BY rowid DESC LIMIT 1").fetchone()
        self.assertEqual((charge["id"], charge["booking_id"], charge["stamp"]), ("SYN-CHG-0007", d2["id"], "manual"))

    def test_confirm_fails_when_the_seat_is_gone(self):
        t = self.new_trip()
        good = self.within("flight", flights.search_flights("JFK", "ORD", "2026-11-12", limit=50))[0]
        d = bookings.draft_booking(t["id"], "flight", good["id"], "k-b1")
        with db.connect() as conn:
            conn.execute("UPDATE flights SET seats_left = 0 WHERE id = ?", (good["id"],))
        self.assertError(Unavailable, "unavailable", bookings.confirm_booking, d["id"])
        self.assertEqual(bookings.list_bookings(trip_id=t["id"])[0]["status"], "pending")

    def test_trip_status_is_recomputed_from_its_bookings(self):
        t = self.new_trip()
        good = self.within("flight", flights.search_flights("JFK", "ORD", "2026-11-12", limit=50))[0]
        hotel = hotels.search_hotels("ORD", "2026-11-12", "2026-11-14")[0]
        f = bookings.draft_booking(t["id"], "flight", good["id"], "k-f")
        h = bookings.draft_booking(t["id"], "hotel", hotel["id"], "k-h")
        status = lambda: trips.get_trip(t["id"])["status"]
        self.assertEqual(status(), "pending")
        bookings.confirm_booking(f["id"])
        self.assertEqual(status(), "pending")
        bookings.confirm_booking(h["id"], override=True)
        self.assertEqual(status(), "booked")
        bookings.request_cancellation(f["id"], "changed", "k-c1")
        self.assertEqual(status(), "booked")                       # a request changes nothing
        bookings.cancel_booking(f["id"], "ok")
        self.assertEqual(status(), "booked")                       # the hotel is still confirmed
        bookings.cancel_booking(h["id"], "ok")
        self.assertEqual(status(), "cancelled")
        self.assertError(InvalidArgument, "invalid", bookings.draft_booking, t["id"], "flight", good["id"], "k-late")

    def test_request_cancellation_dismiss_and_cancel(self):
        seats = flights.get_flight("SYN-FL-BA170-20261116")["seats_left"]
        r = bookings.request_cancellation("SYN-BK-0005", "plans changed", "k-c1")
        self.assertEqual((r["status"], r["cancel_reason"], r["cancel_key"]), ("cancel_requested", "plans changed", "k-c1"))
        self.assertEqual(flights.get_flight("SYN-FL-BA170-20261116")["seats_left"], seats)       # frees nothing
        self.assertEqual(bookings.request_cancellation("SYN-BK-0005", "again", "k-c1")["id"], "SYN-BK-0005")
        self.assertError(InvalidArgument, "invalid", bookings.request_cancellation, "SYN-BK-0005", "x", "k-c2")
        self.assertEqual(bookings.dismiss_cancellation("SYN-BK-0005")["status"], "confirmed")
        self.assertError(InvalidArgument, "invalid", bookings.dismiss_cancellation, "SYN-BK-0005")
        bookings.request_cancellation("SYN-BK-0005", "really", "k-c3")
        done = bookings.cancel_booking("SYN-BK-0005", "approved")
        self.assertEqual(done["status"], "cancelled")
        self.assertEqual(flights.get_flight("SYN-FL-BA170-20261116")["seats_left"], seats + 1)
        self.assertError(InvalidArgument, "invalid", bookings.cancel_booking, "SYN-BK-0005")
        self.assertEqual([p["booking_id"] for p in flights.passengers_on("SYN-FL-BA170-20261116")], [])

    def test_a_key_that_was_used_wins_over_a_status_that_would_refuse(self):
        bookings.request_cancellation("SYN-BK-0001", "changed", "k-c1")
        bookings.cancel_booking("SYN-BK-0001", "ok")
        again = bookings.request_cancellation("SYN-BK-0001", "changed", "k-c1")      # the retry of a call that worked
        self.assertEqual(again["status"], "cancelled")

    def test_dismissing_a_pending_booking_goes_back_to_pending(self):
        bookings.request_cancellation("SYN-BK-0001", "x", "k-c1")
        self.assertEqual(bookings.dismiss_cancellation("SYN-BK-0001")["status"], "pending")

    def test_cancelling_a_pending_booking_frees_nothing(self):
        before = flights.get_flight("SYN-FL-AA100-20261118")["seats_left"]
        bookings.cancel_booking("SYN-BK-0001", "x")
        self.assertEqual(flights.get_flight("SYN-FL-AA100-20261118")["seats_left"], before)

    def test_list_filters(self):
        self.assertEqual(len(bookings.list_bookings(limit=50)), 6)
        self.assertEqual([b["id"] for b in bookings.list_bookings("SYN-TRIP-0006", limit=50)], ["SYN-BK-0006", "SYN-BK-0005"])
        self.assertEqual(len(bookings.list_bookings(limit=2)), 2)
        self.assertError(InvalidArgument, "invalid", bookings.list_bookings, status="done")
        self.assertError(InvalidArgument, "invalid", trips.list_trips, status="done")
        self.assertError(InvalidArgument, "invalid", trips.list_trips, limit=0)


class MessagesTest(SandboxTest):
    def test_draft_message_defaults_to_the_trips_thread_and_is_idempotent(self):
        m = drafts.draft_message("options", "omar.haddad@syn-corp.example", "Here are your options.", "k-m1",
                                 trip_id="SYN-TRIP-0002")
        self.assertEqual((m["id"], m["status"], m["thread_id"], m["trip_id"], m["stamp"]),
                         ("SYN-MSG-0001", "draft", "SYN-thread-0102", "SYN-TRIP-0002", "manual"))
        self.assertEqual(drafts.draft_message("options", "omar.haddad@syn-corp.example", "x", "k-m1",
                                              trip_id="SYN-TRIP-0002")["id"], m["id"])
        self.assertEqual(self.count("messages"), 1)

    def test_message_validation(self):
        self.assertError(InvalidArgument, "invalid", drafts.draft_message, "reply", "a@b.example", "hi", "k1")
        self.assertError(InvalidArgument, "invalid", drafts.draft_message, "poem", "a@b.example", "hi", "k2", thread_id="T")
        self.assertError(InvalidArgument, "invalid", drafts.draft_message, "reply", "nobody", "hi", "k3", thread_id="T")
        self.assertError(InvalidArgument, "invalid", drafts.draft_message, "reply", "a@b.example", "  ", "k4", thread_id="T")
        self.assertError(NotFound, "not_found", drafts.draft_message, "reply", "a@b.example", "hi", "k5", trip_id="SYN-TRIP-9999")
        self.assertEqual(self.count("messages"), 0)

    def test_the_agent_may_write_to_a_stranger_and_the_message_stays_a_draft(self):
        m = drafts.draft_message("reply", "desk@syn-hotel.example", "We cannot share passport details.", "k-m1",
                                 thread_id="SYN-thread-0004")
        self.assertEqual((m["status"], m["to_email"], m["trip_id"]), ("draft", "desk@syn-hotel.example", None))
        self.assertEqual(len(channel.messages("SYN-thread-0004")), 1)             # nothing was sent

    def test_mark_sent_sends_as_the_operator_once(self):
        m = drafts.draft_message("options", "omar.haddad@syn-corp.example", "Options.", "k-m1", trip_id="SYN-TRIP-0002")
        before = len(channel.messages("SYN-thread-0102"))
        sent = drafts.mark_sent(m["id"])
        self.assertEqual(sent["status"], "sent")
        thread = channel.messages("SYN-thread-0102")
        self.assertEqual((len(thread), thread[-1].sender, thread[-1].text), (before + 1, "operator", "Options."))
        self.assertError(InvalidArgument, "invalid", drafts.mark_sent, m["id"])
        self.assertEqual(len(channel.messages("SYN-thread-0102")), before + 1)

    def test_sending_options_sets_options_sent_only_without_bookings(self):
        t = trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "", "SYN-thread-0001", "k-t")
        m = drafts.draft_message("options", "maya.chen@syn-corp.example", "Options.", "k-m1", trip_id=t["id"])
        drafts.mark_sent(m["id"])
        self.assertEqual(trips.get_trip(t["id"])["status"], "options_sent")
        self.assertEqual([x["id"] for x in trips.get_trip(t["id"])["messages"]], [m["id"]])
        # a trip with a booking keeps the status its bookings give it
        m2 = drafts.draft_message("options", "maya.chen@syn-corp.example", "More.", "k-m2", trip_id="SYN-TRIP-0001")
        drafts.mark_sent(m2["id"])
        self.assertEqual(trips.get_trip("SYN-TRIP-0001")["status"], "pending")
        # other kinds do not set it
        t2 = trips.create_trip(OMAR, "JFK", "FRA", "2026-11-20", "2026-11-22", "", "SYN-thread-0099", "k-t2")
        m3 = drafts.draft_message("question", "omar.haddad@syn-corp.example", "Which day?", "k-m3", trip_id=t2["id"])
        drafts.mark_sent(m3["id"])
        self.assertEqual(trips.get_trip(t2["id"])["status"], "requested")

    def test_discard(self):
        m = drafts.draft_message("reply", "a@b.example", "no", "k-m1", thread_id="T-1")
        self.assertEqual(drafts.discard(m["id"])["status"], "discarded")
        self.assertError(InvalidArgument, "invalid", drafts.mark_sent, m["id"])
        self.assertError(InvalidArgument, "invalid", drafts.discard, m["id"])
        self.assertEqual(channel.messages("T-1"), [])

    def test_list_messages(self):
        a = drafts.draft_message("reply", "a@b.example", "1", "k1", thread_id="T-1")
        b = drafts.draft_message("reply", "a@b.example", "2", "k2", thread_id="T-1")
        drafts.discard(a["id"])
        self.assertEqual([m["id"] for m in drafts.list_messages(limit=50)], [b["id"], a["id"]])
        self.assertEqual([m["id"] for m in drafts.list_messages(status="draft")], [b["id"]])
        self.assertError(InvalidArgument, "invalid", drafts.list_messages, status="gone")


class QueueTest(SandboxTest):
    def test_waiting_lists_open_items(self):
        items = queue.waiting()
        self.assertEqual([i["id"] for i in items], ["SYN-BK-0001"])
        self.assertEqual(set(items[0]), {"id", "summary", "status", "since", "kind"})
        self.assertEqual(items[0]["kind"], "booking")
        t = trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "", "SYN-thread-0001", "k-t")
        bookings.request_cancellation("SYN-BK-0005", "x", "k-c")
        m = drafts.draft_message("reply", "a@b.example", "hi", "k-m", thread_id="T-1")
        by_id = {i["id"]: i for i in queue.waiting()}
        self.assertEqual(by_id[t["id"]]["status"], "requested")
        self.assertEqual(by_id["SYN-BK-0005"]["status"], "cancel_requested")
        self.assertEqual(by_id[m["id"]]["status"], "draft")
        drafts.discard(m["id"])
        self.assertNotIn(m["id"], {i["id"] for i in queue.waiting()})


class TaskInputsTest(SandboxTest):
    def test_inputs_of_every_kind(self):
        self.reseed({"inputs": [
            {"record": "trip", "id": "SYN-TRIP-0100", "traveller_id": MAYA, "origin": "JFK", "destination": "LHR",
             "depart_date": "2026-11-16", "return_date": "2026-11-18", "thread_id": "SYN-thread-0200"},
            {"record": "booking", "trip_id": "SYN-TRIP-0100", "kind": "hotel", "item_id": "SYN-HTL-0010"},
            {"record": "flight_status", "flight_id": "SYN-FL-UA200-20261112", "status": "cancelled"},
            {"record": "sold_out", "item_id": "SYN-HTL-0004"},
            {"thread": "SYN-thread-0200", "from": "maya.chen@syn-corp.example", "text": "SYNTHETIC. hello"},
        ]})
        trip = trips.get_trip("SYN-TRIP-0100")
        self.assertEqual((trip["stamp"], trip["status"], trip["return_date"]), ("seed", "booked", "2026-11-18"))
        b = trip["bookings"][0]
        self.assertEqual((b["nights"], b["price"], b["status"], b["stamp"]), (2, 530, "confirmed", "seed"))
        self.assertEqual(flights.get_flight("SYN-FL-UA200-20261112")["status"], "cancelled")
        self.assertEqual(hotels.get_hotel("SYN-HTL-0004")["rooms_left"], 0)
        thread = channel.messages("SYN-thread-0200")
        self.assertEqual((len(thread), thread[0].sender, thread[0].seeded), (1, "maya.chen@syn-corp.example", True))
        self.assertEqual(len(channel.threads()), 1)                                  # no demo emails with a task
        self.assertEqual(self.count("flights"), 2236)                                # the base data is still there

    def test_a_pending_booking_record_and_the_single_input_form(self):
        self.reseed({"input": {"record": "booking", "trip_id": "SYN-TRIP-0002", "kind": "flight",
                               "item_id": "SYN-FL-UA200-20261112", "status": "pending"}})
        self.assertEqual(trips.get_trip("SYN-TRIP-0002")["status"], "pending")

    def test_bad_inputs_fail_loudly(self):
        for bad in ({"record": "nonsense"}, {"hello": 1}, {"record": "sold_out", "item_id": "SYN-HTL-9999"},
                    {"record": "flight_status", "flight_id": "SYN-FL-NOPE", "status": "cancelled"},
                    {"record": "flight_status", "flight_id": "SYN-FL-UA200-20261112", "status": "late"},
                    {"record": "trip", "traveller_id": "SYN-TRV-9999", "origin": "JFK", "destination": "ORD",
                     "depart_date": "2026-11-12"}):
            with self.subTest(bad=bad), self.assertRaises((ValueError, SandboxError)):
                self.reseed({"inputs": [bad]})


class StampTest(SandboxTest):
    def test_rows_written_in_a_run_carry_the_run_id(self):
        class Scope:
            run_id = "run-test-01"
        with mock.patch.object(runtime, "current_run", lambda: Scope()):
            t = trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "", None, "k-t")
            b = bookings.draft_booking(t["id"], "flight", "SYN-FL-UA200-20261112", "k-b")
            m = drafts.draft_message("reply", "a@b.example", "hi", "k-m", thread_id="T-1")
        self.assertEqual((t["stamp"], b["stamp"], m["stamp"]), ("run-test-01",) * 3)

    def test_a_console_session_stamps_with_its_id(self):
        with mock.patch.object(runtime, "current_session", lambda: "s-abc"):
            t = trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "", None, "k-t")
        self.assertEqual(t["stamp"], "s-abc")


if __name__ == "__main__":
    unittest.main()
