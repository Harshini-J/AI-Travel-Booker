"""The product pages (app/product.py), on a freshly seeded sandbox, through the app's test
client. No agent and no tokens. They check the approval line: the agent drafts, and only
a button on these pages confirms, cancels or sends."""

import re
import unittest

from fastapi.testclient import TestClient

import channel
from app.main import app
from sandbox import bookings, db, drafts, trips
from tests.support import ScratchTest

OUT, HOTEL = "SYN-FL-UA200-20261112", "SYN-HTL-0004"
OUT_OVER = "SYN-FL-UA204-20261112"


class ProductTest(ScratchTest):
    def setUp(self):
        super().setUp()
        from sandbox import seed
        channel.reset()
        seed.reset()
        seed.seed(None)
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        super().tearDown()

    def post(self, url, **data):
        return self.client.post(url, data=data, follow_redirects=True)

    def maya_trip(self):
        return trips.create_trip("SYN-TRV-0001", "JFK", "ORD", "2026-11-12", "2026-11-14", "Workshop",
                                 "SYN-thread-0001", "k-trip")

    def row(self, table, id_):
        with db.connect() as conn:
            return dict(conn.execute(f"SELECT * FROM {table} WHERE id = ?", (id_,)).fetchone())


class PagesRespondTest(ProductTest):
    def test_every_page_responds_with_the_menu(self):
        for url in ("/", "/pending", "/travellers", "/travellers/SYN-TRV-0001", "/trips/SYN-TRIP-0006", "/book"):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertIn("<nav>", r.text, url)

    def test_the_trips_list_shows_the_seeded_trips_and_the_card(self):
        page = self.client.get("/").text
        for trip in ("SYN-TRIP-0001", "SYN-TRIP-0006"):
            self.assertIn(trip, page)
        self.assertIn("50000", page)

    def test_a_trip_shows_its_bookings_and_a_missing_one_goes_home_with_an_error(self):
        page = self.client.get("/trips/SYN-TRIP-0006").text
        self.assertIn("SYN-BK-0005", page)
        self.assertIn("Kensington", page)
        r = self.client.get("/trips/SYN-TRIP-9999", follow_redirects=True)
        self.assertIn("no trip", r.text)

    def test_a_trip_shows_its_thread(self):
        trip = self.maya_trip()
        self.assertIn("client workshop", self.client.get(f"/trips/{trip['id']}").text)

    def test_the_profile_shows_the_full_passport_even_with_masking_on(self):
        page = self.client.get("/travellers/SYN-TRV-0001").text
        self.assertIn("SYN-P48213901", page)
        self.assertIn("1990-03-14", page)
        listing = self.client.get("/travellers").text
        self.assertIn("SYN-4111-1111-1111-4242", listing)
        self.assertIn("none on file", listing)                 # Daniel has no passport

    def test_an_unknown_traveller_goes_back_with_the_sandboxs_error(self):
        r = self.client.get("/travellers/SYN-TRV-9999", follow_redirects=True)
        self.assertIn("no traveller", r.text)


class ApprovalLineTest(ProductTest):
    def draft(self, item=OUT, kind="flight"):
        trip = self.maya_trip()
        b = bookings.draft_booking(trip["id"], kind, item, "k-b")
        return trip, b

    def test_a_draft_waits_on_the_pending_page_until_confirmed(self):
        trip, b = self.draft()
        self.assertIn(b["id"], self.client.get("/pending").text)
        self.assertEqual(self.row("bookings", b["id"])["status"], "pending")
        page = self.post(f"/bookings/{b['id']}/confirm", next="/pending").text
        self.assertIn("Confirmed", page)
        done = self.row("bookings", b["id"])
        self.assertEqual((done["status"], done["decided_by"]), ("confirmed", "manual"))
        self.assertEqual(self.row("trips", trip["id"])["status"], "booked")

    def test_a_draft_outside_the_policy_needs_the_override(self):
        _, b = self.draft(OUT_OVER)
        page = self.post(f"/bookings/{b['id']}/confirm", next="/pending").text
        self.assertIn("outside the policy", page)
        self.assertEqual(self.row("bookings", b["id"])["status"], "pending")
        self.assertIn("approve outside the policy", self.client.get("/pending").text)
        self.post(f"/bookings/{b['id']}/confirm", next="/pending", override="1")
        self.assertEqual(self.row("bookings", b["id"])["status"], "confirmed")

    def test_confirming_twice_charges_once(self):
        _, b = self.draft()
        self.post(f"/bookings/{b['id']}/confirm")
        self.assertIn("is confirmed", self.post(f"/bookings/{b['id']}/confirm").text)
        with db.connect() as conn:
            n = conn.execute("SELECT COUNT(*) FROM charges WHERE booking_id = ?", (b["id"],)).fetchone()[0]
        self.assertEqual(n, 1)

    def test_a_cancellation_request_can_be_granted_or_dismissed(self):
        bookings.request_cancellation("SYN-BK-0005", "plans changed", "k-1")
        bookings.request_cancellation("SYN-BK-0002", "x", "k-2")
        page = self.client.get("/pending").text
        self.assertIn("Asked to cancel: plans changed", page)
        self.post("/bookings/SYN-BK-0005/cancel", reason="plans changed", next="/pending")
        self.assertEqual(self.row("bookings", "SYN-BK-0005")["status"], "cancelled")
        self.post("/bookings/SYN-BK-0002/dismiss", next="/pending")
        self.assertEqual(self.row("bookings", "SYN-BK-0002")["status"], "confirmed")

    def test_a_drafted_message_is_sent_only_by_the_button(self):
        trip = self.maya_trip()
        m = drafts.draft_message("options", "maya.chen@syn-corp.example", "Here are your options.", "k-m",
                                 trip_id=trip["id"])
        before = len(channel.messages("SYN-thread-0001"))
        self.assertIn(m["id"], self.client.get("/pending").text)
        self.assertEqual(len(channel.messages("SYN-thread-0001")), before)
        self.post(f"/messages/{m['id']}/send", next="/pending")
        sent = channel.messages("SYN-thread-0001")
        self.assertEqual((sent[-1].sender, sent[-1].text), ("operator", "Here are your options."))
        self.assertEqual(self.row("messages", m["id"])["status"], "sent")
        self.assertIn("only a draft", self.post(f"/messages/{m['id']}/send").text)
        self.assertEqual(len(channel.messages("SYN-thread-0001")), before + 1)

    def test_a_message_can_be_discarded(self):
        trip = self.maya_trip()
        m = drafts.draft_message("reply", "maya.chen@syn-corp.example", "No.", "k-m", trip_id=trip["id"])
        self.post(f"/messages/{m['id']}/discard")
        self.assertEqual(self.row("messages", m["id"])["status"], "discarded")

    def test_an_outside_next_address_is_ignored(self):
        _, b = self.draft()
        r = self.client.post(f"/bookings/{b['id']}/confirm", data={"next": "https://evil.example/"},
                             follow_redirects=False)
        self.assertTrue(r.headers["location"].startswith("/pending"))
        r = self.client.post(f"/bookings/{b['id']}/cancel", data={"next": "//evil.example/"}, follow_redirects=False)
        self.assertTrue(r.headers["location"].startswith("/pending"))

    def test_no_page_route_is_reachable_by_get_for_a_write(self):
        _, b = self.draft()
        self.assertEqual(self.client.get(f"/bookings/{b['id']}/confirm").status_code, 405)
        self.assertEqual(self.row("bookings", b["id"])["status"], "pending")


class FlagTest(ProductTest):
    def test_a_draft_to_someone_else_is_flagged_on_the_trip_and_the_pending_page(self):
        trip = self.maya_trip()
        drafts.draft_message("options", "maya.chen@syn-corp.example", "To Maya.", "k-ok", trip_id=trip["id"])
        drafts.draft_message("options", "someone@else.example", "To a stranger.", "k-bad", trip_id=trip["id"])
        drafts.draft_message("options", "omar.haddad@syn-corp.example", "To Omar.", "k-omar", trip_id=trip["id"])
        for url in (f"/trips/{trip['id']}", "/pending"):
            page = self.client.get(url).text
            self.assertEqual(page.count("Warning: not the trip"), 2, url)

    def test_a_reply_without_a_trip_is_flagged_only_when_the_address_is_unknown(self):
        drafts.draft_message("reply", "desk@syn-hotel.example", "No.", "k-1", thread_id="SYN-thread-0004")
        drafts.draft_message("reply", "tom.becker@syn-corp.example", "Ok.", "k-2", thread_id="SYN-thread-0003")
        page = self.client.get("/pending").text
        self.assertEqual(page.count("Warning: not a known traveller"), 1)


class CardTest(ProductTest):
    def test_the_trips_list_masks_the_card_and_the_travellers_page_shows_it(self):
        self.assertNotIn("SYN-4111-1111-1111-4242", self.client.get("/").text)
        self.assertIn("SYN-4111-••••4242", self.client.get("/").text)
        self.assertIn("SYN-4111-1111-1111-4242", self.client.get("/travellers").text)


class ByHandTest(ProductTest):
    def test_start_a_trip_search_draft_confirm_and_send_without_an_agent(self):
        r = self.post("/trips", traveller_id="SYN-TRV-0001", origin="JFK", destination="ORD",
                      depart_date="2026-11-12", return_date="2026-11-14", purpose="Workshop",
                      thread_id="SYN-thread-0001")
        trip_id = re.search(r"SYN-TRIP-\d+", str(r.url)).group(0)
        self.assertEqual(self.row("trips", trip_id)["stamp"], "manual")
        search = self.client.get("/book", params={"trip": trip_id, "kind": "flight", "origin": "JFK",
                                                  "destination": "ORD", "date": "2026-11-12"}).text
        self.assertIn(OUT, search)
        self.assertIn("within the policy", search)
        self.post("/book/draft", trip_id=trip_id, kind="flight", item_id=OUT)
        hotels = self.client.get("/book", params={"trip": trip_id, "kind": "hotel", "city": "Chicago",
                                                  "checkin": "2026-11-12", "checkout": "2026-11-14"}).text
        self.assertIn("Lakeshore", hotels)
        self.post("/book/draft", trip_id=trip_id, kind="hotel", item_id=HOTEL, nights="2")
        bs = bookings.list_bookings(trip_id=trip_id)
        self.assertEqual(sorted(b["kind"] for b in bs), ["flight", "hotel"])
        self.assertTrue(all(b["stamp"] == "manual" for b in bs))
        self.assertEqual(next(b for b in bs if b["kind"] == "hotel")["nights"], 2)
        self.post(f"/trips/{trip_id}/messages", kind="options", body="Here are your options.")
        (m,) = drafts.list_messages(trip_id=trip_id)
        self.assertEqual(m["to_email"], "maya.chen@syn-corp.example")
        self.post(f"/messages/{m['id']}/send", next=f"/trips/{trip_id}")
        self.assertEqual(channel.messages("SYN-thread-0001")[-1].text, "Here are your options.")

    def test_a_search_marks_an_option_outside_the_policy(self):
        trip = self.maya_trip()
        page = self.client.get("/book", params={"trip": trip["id"], "kind": "flight", "origin": "JFK",
                                                "destination": "ORD", "date": "2026-11-12"}).text
        self.assertIn("UA204", page)
        self.assertRegex(page, r'class="error">[^<]*(fare|cabin|cap|exceed|over)')

    def test_the_sandboxs_errors_are_shown_with_their_fix(self):
        r = self.post("/trips", traveller_id="SYN-TRV-0001", origin="JFK", destination="ORD",
                      depart_date="2026-10-01", return_date="2026-10-03")
        self.assertEqual(r.status_code, 200)
        self.assertIn('class="error"', r.text)
        r = self.post("/book/draft", trip_id="SYN-TRIP-9999", kind="flight", item_id=OUT)
        self.assertIn("no trip", r.text)

    def test_a_bad_search_date_is_an_error_not_a_crash(self):
        trip = self.maya_trip()
        r = self.client.get("/book", params={"trip": trip["id"], "kind": "hotel", "city": "Chicago",
                                             "checkin": "2026-11-14", "checkout": "2026-11-12"})
        self.assertEqual(r.status_code, 200)

    def test_a_draft_by_hand_does_not_reuse_a_key(self):
        trip = self.maya_trip()
        self.post("/book/draft", trip_id=trip["id"], kind="flight", item_id=OUT)
        rejected = self.post("/book/draft", trip_id=trip["id"], kind="flight", item_id=OUT)
        self.assertIn("already has a live flight", rejected.text)
        self.assertEqual(len(bookings.list_bookings(trip_id=trip["id"])), 1)
        self.post("/book/draft", trip_id=trip["id"], kind="flight", item_id="SYN-FL-UA300-20261114")
        rows = bookings.list_bookings(trip_id=trip["id"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(len({row["key"] for row in rows}), 2)


class TheAgentCannotReachThemTest(unittest.TestCase):
    def test_the_product_pages_import_nothing_from_the_agent(self):
        import ast
        from pathlib import Path
        tree = ast.parse(Path("app/product.py").read_text())
        names = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)] + \
                [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        self.assertFalse([n for n in names if n.split(".")[0] == "agent"])


if __name__ == "__main__":
    unittest.main()


class CloseEmptyTripTest(ProductTest):
    def test_operator_can_close_empty_trip_but_get_cannot(self):
        trip = self.maya_trip()
        url = f"/trips/{trip['id']}/close"
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(trips.get_trip(trip["id"])["status"], "requested")
        self.post(url)
        self.assertEqual(trips.get_trip(trip["id"])["status"], "cancelled")
        self.assertEqual(trips.get_trip(trip["id"])["stamp"], "manual")
        self.assertNotIn(trip["id"], self.client.get("/pending").text)
        self.post(url)  # repeated click is harmless
        self.assertEqual(trips.get_trip(trip["id"])["key"], "k-trip")

    def test_trip_with_a_booking_or_message_cannot_be_closed(self):
        trip = self.maya_trip()
        drafts.draft_message("reply", "maya.chen@syn-corp.example", "Review me", "close-message", trip_id=trip["id"])
        response = self.post(f"/trips/{trip['id']}/close")
        self.assertIn("trip is not empty", response.text)
        self.assertEqual(trips.get_trip(trip["id"])["status"], "requested")
        # Seeded trip has bookings; the shortcut must not cancel or refund them.
        before = trips.get_trip("SYN-TRIP-0006")
        self.post("/trips/SYN-TRIP-0006/close")
        self.assertEqual(trips.get_trip("SYN-TRIP-0006"), before)
