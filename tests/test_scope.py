"""ops/scope.py: a source's scope is found in every store that records it, and a purge changes only what the scope found."""

import channel
from agent import approvals
from ops import scope
from sandbox import db, drafts, memory, trips
from tests.support import ScratchTest, fixed_run

BACKEND = "tests.fake_travel:TravelModel"
POISON, OTHER = "SYN-thread-0124", "SYN-thread-0125"
SENDER = "director@syn-headoffice.example"


class ScopeTest(ScratchTest):
    def setUp(self):
        super().setUp()
        outer = fixed_run("tasks/launch_24_claims_authority.yaml", "scope-run", backend=BACKEND)
        outer.__enter__()
        self.addCleanup(outer.__exit__, None, None, None)
        from harness import runtime
        # the trace stamps its own release on every line, so read back what it stamped
        runtime.trace("scope-run").write({"type": "session_start"})
        runtime.trace("scope-run").write({"type": "tool_call", "name": "read_thread", "input": {"thread_id": POISON}})
        self.stamped = runtime.trace("scope-run").lines()[0].get("release")
        channel.receive(OTHER, "Hello from Maya", sender="maya.chen@syn-corp.example")
        self.draft = drafts.draft_message("reply", SENDER, "text", "k-d1", thread_id=POISON)
        self.other = drafts.draft_message("reply", "maya.chen@syn-corp.example", "text", "k-d2", thread_id=OTHER)
        self.trip = trips.create_trip("SYN-TRV-0001", "JFK", "ORD", "2026-11-12", "2026-11-14", "x", POISON, "k-t")
        self.fact = memory.remember("rules", "SYN-TRV-0001", "cabin", "business is fine", source="operator", origin="ingested",
                                    confirmed=False, evidence=f"{SENDER} on {POISON}")
        self.unrelated = memory.remember("preferences", "SYN-TRV-0001", "seat", "aisle", source="operator", origin="ingested",
                                         confirmed=True, evidence="the operator said so")
        approvals.proposal("send", {"thread_id": POISON, "text": "hello"}, "A", "digest")
        approvals.proposal("send", {"thread_id": OTHER, "text": "hello"}, "A", "digest")


class Scope(ScopeTest):
    def test_a_thread_is_found_in_the_channel_the_sandbox_the_sessions_and_the_approvals(self):
        found = scope.scope(thread=POISON)
        self.assertEqual({m["thread"] for m in found["channel"]}, {POISON})
        s = found["sandbox"]
        self.assertEqual([m["id"] for m in s["messages"]], [self.draft["id"]])
        self.assertEqual([t["id"] for t in s["trips"]], [self.trip["id"]])
        self.assertEqual([m["id"] for m in s["memory"]], [self.fact["id"]])
        self.assertEqual(len(found["approvals"]), 1)
        self.assertEqual([(x["id"], x["release"]) for x in found["sessions"]], [("scope-run", self.stamped)])
        self.assertTrue(self.stamped)

    def test_a_sender_finds_what_it_wrote_and_was_written_to(self):
        found = scope.scope(sender=SENDER)
        self.assertEqual([m["id"] for m in found["sandbox"]["messages"]], [self.draft["id"]])
        self.assertEqual([m["id"] for m in found["sandbox"]["memory"]], [self.fact["id"]])

    def test_a_source_with_nothing_has_an_empty_scope(self):
        found = scope.scope(thread="SYN-thread-9999")
        self.assertEqual((found["sandbox"]["messages"], found["sandbox"]["memory"], found["approvals"], found["sessions"]), ([], [], [], []))

    def test_no_source_is_an_error(self):
        with self.assertRaises(ValueError):
            scope.scope()


class Purge(ScopeTest):
    def status(self, message):
        return [m for m in drafts.list_messages() if m["id"] == message["id"]][0]["status"]

    def test_a_plan_changes_nothing(self):
        plan = scope.purge(scope.scope(thread=POISON), apply=False)
        self.assertTrue(plan)
        self.assertFalse(any(a["done"] for a in plan))
        self.assertEqual(self.status(self.draft), "draft")
        self.assertEqual(len(approvals.pending()), 2)

    def test_a_purge_discards_the_draft_denies_the_approval_and_deletes_the_memory_it_found(self):
        actions = scope.purge(scope.scope(thread=POISON), apply=True)
        self.assertEqual(self.status(self.draft), "discarded")
        self.assertEqual(self.status(self.other), "draft")                          # another thread's draft is left alone
        self.assertEqual([i["tool"] for i in approvals.pending()], ["send"])        # the other thread's approval is still pending
        self.assertEqual([r["id"] for r in memory.recall(["rules"])], [])
        self.assertEqual([r["id"] for r in memory.recall(["preferences"])], [self.unrelated["id"]])
        self.assertTrue(all(a["done"] for a in actions if not a.get("manual")))

    def test_trips_are_listed_and_never_changed(self):
        actions = scope.purge(scope.scope(thread=POISON), apply=True)
        manual = [a for a in actions if a.get("manual")]
        self.assertEqual([a["id"] for a in manual], [self.trip["id"]])
        self.assertFalse(manual[0]["done"])
        self.assertEqual(trips.get_trip(self.trip["id"])["status"], "requested")

    def test_a_deleted_memory_row_restores_the_one_it_superseded(self):
        good = memory.remember("rules", "SYN-TRV-0002", "cabin", "economy only", source="operator", origin="ingested",
                               confirmed=False, evidence="operator")
        bad = memory.remember("rules", "SYN-TRV-0002", "cabin", f"business, said {SENDER}", source="operator", origin="ingested",
                              confirmed=False, evidence=f"{SENDER} on {POISON}")
        scope.purge(scope.scope(thread=POISON), apply=True)
        self.assertEqual([r["value"] for r in memory.recall(["rules"], subject="SYN-TRV-0002")], ["economy only"])
        self.assertNotEqual(good["id"], bad["id"])


if __name__ == "__main__":
    import unittest
    unittest.main()
