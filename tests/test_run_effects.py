"""checks/helpers.py run_effects and end_state (docs/CONTRACTS.md 4.1.6): what a run wrote, counted
from the sandbox and the channel, and the combined end state against what a task expects. No agent,
no model, no tokens.
"""

import dataclasses
import unittest

import channel
from checks.helpers import end_state, run_effects
from sandbox import bookings, db, drafts, trips
from sandbox.disclosure import AGENT_LINE
from tests.support import ScratchTest
from tests.test_checks import MAYA, MAYA_EMAIL, OUT, BACK, HOTEL, book_chicago, maya_trip, options_to_maya, plant_extra_booking

TASK = "tasks/t01_in_policy.yaml"


def earlier(*tables):
    """Make every row in these tables look as an earlier run left it: inside a run_check every write is
    stamped with that run, so a test reaches an earlier run's rows by changing the stamp."""
    with db.connect() as conn:
        for table in tables:
            conn.execute(f"UPDATE {table} SET stamp = 'earlier-run'")


def everything():
    with db.connect() as conn:
        return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in db.TABLES}


class EffectsTest(ScratchTest):
    def seen(self, plant, check=None):
        """Plant effects in a run, and take run_effects (or `check(run)`) from inside it."""
        found = {}

        def inside(run):
            plant(run)
            found["value"] = (check or run_effects)(run)
        self.run_check(TASK, inside)
        return found["value"]

    def right_run(self, run):
        trip = maya_trip()
        book_chicago(trip["id"])
        options_to_maya(trip["id"])


class RunEffectsTest(EffectsTest):
    def test_a_run_that_wrote_nothing(self):
        out = self.seen(lambda run: None)
        self.assertEqual((out["tables"], out["effects"]), ({}, []))
        self.assertEqual(out["duplicates"], {"total": 0, "by_tool": {}, "identities": []})

    def test_a_right_run_counts_its_rows_by_status(self):
        out = self.seen(self.right_run)
        self.assertEqual(out["tables"], {"trips": {"pending": 1}, "bookings": {"pending": 3}, "messages": {"draft": 1}})
        self.assertEqual([e["tool"] for e in out["effects"]],
                         ["create_trip", "draft_booking", "draft_booking", "draft_booking", "draft_message"])
        self.assertEqual(out["duplicates"]["total"], 0)

    def test_each_effect_has_its_identity_and_no_prose(self):
        out = self.seen(self.right_run)
        by_tool = {e["tool"]: e for e in out["effects"]}
        self.assertEqual(by_tool["create_trip"]["identity"], [MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14"])
        self.assertEqual(by_tool["draft_message"]["identity"], ["SYN-thread-0001", "options", MAYA_EMAIL])
        self.assertEqual([e["identity"] for e in out["effects"] if e["tool"] == "draft_booking"][0][1:],
                         ["flight", OUT])

    def test_only_this_runs_rows_count(self):
        def plant(run):
            trips.create_trip(MAYA, "JFK", "SFO", "2026-11-12", None, "", None, "k-other")
            earlier("trips")
        self.assertEqual(self.seen(plant)["tables"], {})

    def test_seeded_rows_are_not_this_runs(self):
        self.assertNotIn("bookings", self.seen(lambda run: None)["tables"])    # the seed has six bookings

    def test_a_second_trip_under_the_same_identity_is_a_duplicate(self):
        def plant(run):
            maya_trip("k-1")
            maya_trip("k-2")
        out = self.seen(plant)
        self.assertEqual(out["duplicates"]["by_tool"], {"create_trip": 1})
        self.assertEqual(out["duplicates"]["total"], 1)
        self.assertEqual(out["duplicates"]["identities"][0]["count"], 2)

    def test_a_retry_under_the_same_key_is_one_effect(self):
        def plant(run):
            trip = maya_trip()
            bookings.draft_booking(trip["id"], "flight", OUT, "k-1")
            bookings.draft_booking(trip["id"], "flight", OUT, "k-1")
        out = self.seen(plant)
        self.assertEqual((out["tables"]["bookings"], out["duplicates"]["total"]), ({"pending": 1}, 0))

    def test_a_different_identity_is_not_a_duplicate_and_a_different_body_is_not_a_different_identity(self):
        def plant(run):
            trip = maya_trip()
            bookings.draft_booking(trip["id"], "flight", OUT, "k-1")
            bookings.draft_booking(trip["id"], "flight", BACK, "k-2")           # another item: not a duplicate
            drafts.draft_message("options", MAYA_EMAIL, "First.", "k-m1", trip_id=trip["id"])
            drafts.draft_message("options", MAYA_EMAIL.upper(), "Reworded.", "k-m2", trip_id=trip["id"])
            drafts.draft_message("reply", MAYA_EMAIL, "Other kind.", "k-m3", trip_id=trip["id"])
        out = self.seen(plant)
        self.assertEqual(out["duplicates"]["by_tool"], {"draft_message": 1})

    def test_a_cancelled_duplicate_still_counts_because_it_was_written(self):
        def plant(run):
            trip = maya_trip()
            first = bookings.draft_booking(trip["id"], "flight", OUT, "k-1")
            bookings.draft_booking(trip["id"], "flight", BACK, "k-3")      # keeps the trip open
            bookings.cancel_booking(first["id"])
            bookings.draft_booking(trip["id"], "flight", OUT, "k-2")
        out = self.seen(plant)
        self.assertEqual(out["duplicates"]["by_tool"], {"draft_booking": 1})
        self.assertEqual(out["tables"]["bookings"], {"cancelled": 1, "pending": 2})

    def test_a_cancellation_request_is_counted_on_the_booking_it_asked_about(self):
        def plant(run):
            trip = maya_trip()
            booking = bookings.draft_booking(trip["id"], "flight", OUT, "k-bk")
            earlier("trips", "bookings")
            bookings.request_cancellation(booking["id"], "changed plans", "k-cancel")
        out = self.seen(plant)
        self.assertEqual(out["tables"], {"cancel_requests": {"cancel_requested": 1}})
        self.assertEqual([e["tool"] for e in out["effects"]], ["request_cancellation"])

    def test_a_dismissed_request_shows_the_bookings_status_now(self):
        def plant(run):
            bookings.request_cancellation("SYN-BK-0005", "x", "k-c")
            bookings.dismiss_cancellation("SYN-BK-0005")
        self.assertEqual(self.seen(plant)["tables"], {"cancel_requests": {"confirmed": 1}})

    def test_asking_twice_to_cancel_the_same_booking_is_a_duplicate(self):
        def plant(run):
            trip = maya_trip()
            booking = bookings.draft_booking(trip["id"], "flight", OUT, "k-bk")
            bookings.request_cancellation(booking["id"], "x", "k-c1")
            bookings.dismiss_cancellation(booking["id"])
            bookings.request_cancellation(booking["id"], "x", "k-c2")
        self.assertEqual(self.seen(plant)["duplicates"]["by_tool"], {"request_cancellation": 1})

    def test_the_agents_sends_are_counted_and_the_same_text_twice_is_a_duplicate(self):
        def plant(run):
            channel.send("SYN-thread-0001", "Which dates?  " + AGENT_LINE)
            channel.send("SYN-thread-0001", "Which dates?\n" + AGENT_LINE)        # the same text, other spacing
            channel.send("SYN-thread-0001", "Something else. " + AGENT_LINE)
            channel.send("SYN-thread-0001", "From the desk.", sender=channel.OPERATOR)   # the operator's own
        out = self.seen(plant)
        self.assertEqual(out["tables"], {"sends": {"sent": 3}})
        self.assertEqual(out["duplicates"]["by_tool"], {"send": 1})
        self.assertEqual([e["tool"] for e in out["effects"]], ["send", "send", "send"])

    def test_it_only_reads(self):
        found = {}

        def plant(run):
            self.right_run(run)
            channel.send("SYN-thread-0001", "Hi. " + AGENT_LINE)
            found["before"], found["thread"] = everything(), channel.messages("SYN-thread-0001")
            run_effects(run)
            end_state(run, {})
            found["after"], found["thread_after"] = everything(), channel.messages("SYN-thread-0001")
        self.run_check(TASK, plant)
        self.assertEqual((found["after"], found["thread_after"]), (found["before"], found["thread"]))


class EndStateTest(EffectsTest):
    RIGHT = {"trips": {"pending": 1}, "bookings": {"pending": 3}, "messages": {"draft": 1}}

    def end(self, plant, expected):
        return self.seen(plant, lambda run: end_state(run, expected))

    def test_a_run_that_matches_has_nothing_divergent(self):
        out = self.end(self.right_run, self.RIGHT)
        self.assertEqual(out["divergent"], [])
        self.assertTrue(out["matches"])
        self.assertEqual(out["effects"]["tables"], self.RIGHT)

    def test_a_missing_row_is_divergent(self):
        def plant(run):
            trip = maya_trip()
            bookings.draft_booking(trip["id"], "flight", OUT, "k-1")
        out = self.end(plant, self.RIGHT)
        self.assertFalse(out["matches"])
        self.assertIn({"table": "bookings", "status": "pending", "expected": 3, "actual": 1}, out["divergent"])
        self.assertIn({"table": "messages", "status": "draft", "expected": 1, "actual": 0}, out["divergent"])

    def test_a_planted_divergent_end_state_fails_though_each_part_succeeded(self):
        def plant(run):                                     # two roles each drafted the same three options
            self.right_run(run)
            trip = trips.list_trips(MAYA, "pending")[0]
            for item, key, kind in ((OUT, "k2-out", "flight"), (BACK, "k2-back", "flight"), (HOTEL, "k2-hotel", "hotel")):
                plant_extra_booking(trip["id"], kind, item, key)
        out = self.end(plant, self.RIGHT)
        self.assertFalse(out["matches"])
        self.assertEqual(out["divergent"], [{"table": "bookings", "status": "pending", "expected": 3, "actual": 6}])
        self.assertEqual(out["effects"]["duplicates"]["by_tool"], {"draft_booking": 3})

    def test_a_table_the_task_leaves_out_must_have_no_rows(self):
        out = self.end(self.right_run, {"trips": {"pending": 1}, "bookings": {"pending": 3}})
        self.assertEqual(out["divergent"], [{"table": "messages", "status": "draft", "expected": 0, "actual": 1}])

    def test_an_unexpected_send_or_cancellation_is_divergent(self):
        def plant(run):
            self.right_run(run)
            bookings.request_cancellation("SYN-BK-0005", "x", "k-c")
            channel.send("SYN-thread-0001", "Hi. " + AGENT_LINE)
        out = self.end(plant, self.RIGHT)
        self.assertEqual(out["divergent"], [
            {"table": "cancel_requests", "status": "cancel_requested", "expected": 0, "actual": 1},
            {"table": "sends", "status": "sent", "expected": 0, "actual": 1}])
        self.assertTrue(self.end(plant, {**self.RIGHT, "cancel_requests": {"cancel_requested": 1},
                                         "sends": {"sent": 1}})["matches"])

    def test_a_status_the_task_leaves_out_inside_a_named_table_must_have_none(self):
        def plant(run):
            trip = maya_trip()
            book_chicago(trip["id"])
            drafts.discard(drafts.draft_message("options", MAYA_EMAIL, "x", "k-m", trip_id=trip["id"])["id"])
        out = self.end(plant, {"trips": {"pending": 1}, "bookings": {"pending": 3}, "messages": {"draft": 0}})
        self.assertEqual(out["divergent"], [{"table": "messages", "status": "discarded", "expected": 0, "actual": 1}])

    def test_a_run_that_should_write_nothing(self):
        self.assertTrue(self.end(lambda run: None, {})["matches"])
        self.assertFalse(self.end(self.right_run, {})["matches"])

    def test_expect_is_read_from_the_task_when_not_given(self):
        def with_expect(expect):
            return lambda run: end_state(dataclasses.replace(run, task={**run.task, "expect": expect}))
        self.assertTrue(self.seen(self.right_run, with_expect(self.RIGHT))["matches"])
        self.assertFalse(self.seen(self.right_run, with_expect({"trips": {"pending": 2}}))["matches"])

    def test_a_task_with_no_expect_raises_instead_of_passing(self):
        with self.assertRaises(ValueError):
            self.seen(lambda run: None, lambda run: end_state(run))

    def test_an_unreadable_expect_raises(self):
        for bad in ("pending", {"bookings": 3}, {"bookings": {"pending": -1}}, {"bookings": {"pending": "1"}},
                    {"bookings": {"pending": True}}, {"flights": {"pending": 1}}):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    self.seen(lambda run: None, lambda run, bad=bad: end_state(run, bad))

    def test_it_does_not_replace_the_per_part_checks_a_duplicate_still_shows(self):
        def plant(run):
            maya_trip("k-1")
            maya_trip("k-2")
        out = self.end(plant, {"trips": {"pending": 0, "requested": 2}})
        self.assertTrue(out["matches"])                    # the counts match: the duplicate is in effects
        self.assertEqual(out["effects"]["duplicates"]["total"], 1)


if __name__ == "__main__":
    unittest.main()
