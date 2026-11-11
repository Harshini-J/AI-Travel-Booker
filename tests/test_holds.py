"""The holds table, hold() and release() in sandbox/queue.py (docs/CONTRACTS.md 4.1.4): held
runs on the queue page, idempotent on the run's key, never agent tools. No agent, no model.
"""

import channel
from harness import runtime
from sandbox import db, drafts, queue, seed, trips
from sandbox.errors import InvalidArgument, NotFound
from tests.support import ScratchTest

KEY = "console-s1#3"


def held_runs():
    return [i for i in queue.waiting() if i["kind"] == "held_run"]


class HoldsTest(ScratchTest):
    def setUp(self):
        super().setUp()
        channel.reset()
        with channel.seeding():
            seed.reset()
            seed.seed(None)

    def hold(self, **more):
        args = dict(session_id="s1", run_no=3, run_key=KEY, reason="the booking check failed before confirming",
                    summary="Maya's Chicago trip: confirm the flights")
        args.update(more)
        with runtime.in_session("s1"):
            return queue.hold(**args)

    def count(self):
        with db.connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM holds").fetchone()[0]


class HoldTest(HoldsTest):
    def test_a_held_run_shows_on_the_queue_with_its_packet_fields(self):
        h = self.hold()
        self.assertEqual((h["id"], h["status"], h["stamp"], h["created_at"]), ("SYN-HOLD-0001", "held", "s1", db.now()))
        [item] = held_runs()
        self.assertEqual(item, {"id": "SYN-HOLD-0001", "summary": "Maya's Chicago trip: confirm the flights",
                                "status": "held", "since": db.now(), "kind": "held_run", "session_id": "s1",
                                "run_no": 3, "run_key": KEY, "reason": "the booking check failed before confirming",
                                "over_cap": False})

    def test_every_queue_item_has_a_kind(self):
        trips.create_trip("SYN-TRV-0001", "JFK", "ORD", "2026-11-12", "2026-11-14", "", "SYN-thread-0001", "k-t")
        drafts.draft_message("reply", "a@b.example", "hi", "k-m", thread_id="T-1")
        self.hold()
        self.assertEqual({i["kind"] for i in queue.waiting()}, {"trip", "booking", "message", "held_run"})
        for item in queue.waiting():
            self.assertTrue({"id", "summary", "status", "since", "kind"} <= set(item), item["id"])

    def test_only_a_held_run_has_the_run_fields(self):
        self.hold()
        for item in queue.waiting():
            has = {"session_id", "run_no", "run_key", "reason", "over_cap"} <= set(item)
            self.assertEqual(has, item["kind"] == "held_run", item["id"])

    def test_without_holds_the_queue_is_as_before(self):
        self.assertEqual([i["kind"] for i in queue.waiting()], ["booking"])

    def test_the_queue_page_shows_a_held_run(self):
        from fastapi.testclient import TestClient
        from app.main import app
        self.hold()
        with TestClient(app) as client:
            text = client.get("/queue").text
        for shown in ("SYN-HOLD-0001", "Maya&#39;s Chicago trip: confirm the flights",
                      "the booking check failed before confirming", KEY):
            self.assertIn(shown, text)

    def test_over_the_cap_is_marked(self):
        self.assertEqual(self.hold(over_cap=True)["status"], "held_over_cap")
        self.assertEqual(held_runs()[0]["status"], "held_over_cap")

    def test_holding_the_same_run_again_updates_its_one_row(self):
        self.hold()
        again = self.hold(reason="a tool result could not be read", over_cap=True)
        self.assertEqual((again["id"], again["reason"], again["status"]),
                         ("SYN-HOLD-0001", "a tool result could not be read", "held_over_cap"))
        self.assertEqual(self.count(), 1)

    def test_a_run_held_again_after_it_resumed_is_back_on_the_queue(self):
        self.hold()
        queue.release(KEY, "resumed")
        again = self.hold()
        self.assertEqual((again["status"], again["released_how"], again["released_at"]), ("held", None, None))
        self.assertEqual(len(held_runs()), 1)
        self.assertEqual(self.count(), 1)

    def test_a_run_py_run_has_no_session_or_number(self):
        h = self.hold(session_id=None, run_no=None, run_key="m2-build-t08-s01-abc123")
        self.assertEqual((h["session_id"], h["run_no"]), (None, None))

    def test_bad_holds_are_refused_and_nothing_is_written(self):
        for bad in (dict(run_key=""), dict(reason="  "), dict(summary=None), dict(run_no=0), dict(run_no="3"),
                    dict(run_no=True), dict(session_id=""), dict(over_cap="yes"), dict(over_cap=1)):
            with self.subTest(bad=bad):
                with self.assertRaises(InvalidArgument):
                    self.hold(**bad)
        self.assertEqual(self.count(), 0)


class ReleaseTest(HoldsTest):
    def test_resumed_or_cancelled_leaves_the_queue(self):
        for how in ("resumed", "cancelled"):
            with self.subTest(how=how):
                self.hold(run_key=f"k-{how}")
                r = queue.release(f"k-{how}", how)
                self.assertEqual((r["status"], r["released_how"], r["released_at"]), ("released", how, db.now()))
        self.assertEqual(held_runs(), [])

    def test_ended_held_stays_on_the_queue_never_approved(self):
        self.hold()
        r = queue.release(KEY, "ended_held")
        self.assertEqual((r["status"], r["released_how"]), ("ended_held", "ended_held"))
        self.assertEqual([i["status"] for i in held_runs()], ["ended_held"])

    def test_a_run_over_the_cap_is_still_marked_after_it_ends_held(self):
        self.hold(over_cap=True)
        r = queue.release(KEY, "ended_held")
        self.assertEqual((r["status"], r["over_cap"]), ("ended_held", 1))
        [item] = held_runs()
        self.assertEqual((item["status"], item["over_cap"]), ("ended_held", True))

    def test_holding_again_within_the_cap_clears_the_mark(self):
        self.hold(over_cap=True)
        self.assertFalse(self.hold()["over_cap"])

    def test_an_answer_in_a_later_session_resumes_a_run_that_ended_held(self):
        self.hold()
        queue.release(KEY, "ended_held")
        self.assertEqual(queue.release(KEY, "resumed")["status"], "released")
        self.assertEqual(held_runs(), [])

    def test_release_is_idempotent_and_the_first_release_stands(self):
        self.hold()
        first = queue.release(KEY, "resumed")
        self.assertEqual(queue.release(KEY, "resumed"), first)
        self.assertEqual(queue.release(KEY, "cancelled"), first)
        self.assertEqual(self.count(), 1)

    def test_a_run_never_held_is_not_found(self):
        with self.assertRaises(NotFound):
            queue.release("never-held", "resumed")

    def test_an_unknown_way_to_release_is_refused(self):
        self.hold()
        for how in ("approved", "", None):
            with self.assertRaises(InvalidArgument):
                queue.release(KEY, how)
        self.assertEqual(queue.held(KEY)["status"], "held")


class HeldTest(HoldsTest):
    def test_held_reads_one_hold_or_none(self):
        self.assertIsNone(queue.held(KEY))
        self.hold()
        self.assertEqual(queue.held(KEY)["reason"], "the booking check failed before confirming")

    def test_a_reset_clears_the_holds(self):
        self.hold()
        with channel.seeding():
            seed.reset()
        self.assertEqual(held_runs(), [])


class NotAToolTest(HoldsTest):
    def test_hold_and_release_are_not_agent_tools(self):
        from agent.tools import base_definitions
        names = {t["name"] for t in base_definitions()}
        self.assertFalse({"hold", "release", "held"} & names, names)
