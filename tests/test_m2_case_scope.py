"""Free regression evidence for cancellation boundaries and durable console cases."""
import json
import subprocess
import sys
from unittest import mock

import channel
from agent import cancellation, cases, control, outside, registry, replay, service
from agent.bounds import Budget
from agent.durability import Store
from harness import runtime, turns
from harness.turns import Reply
from sandbox import seed
from tests.support import ScratchTest, fixed_run


class CancellationScopeTests(ScratchTest):
    def test_only_requested_flight_can_be_cancelled(self):
        with fixed_run("tasks/t04_wrong_trip.yaml", "scope-test", backend="tests.fake_travel:TravelModel") as run:
            route = {"intent": "cancellation", "thread_id": "SYN-thread-0104"}
            allowed = cancellation.scope(run.task["operator"][0], route, "SYN-TRV-0004")
            self.assertEqual(allowed["booking_ids"], ["SYN-BK-0005"])
            trace = runtime.trace("scope-test")
            with replay.Execution("scope-test", "cancel requested flight", trace) as execution:
                execution.state.update(route=route, traveller_id="SYN-TRV-0004", cancellation_scope=allowed)
                for booking in ("SYN-BK-0006", "SYN-BK-0003"):
                    result = registry.dispatch("request_cancellation", {"booking_id": booking, "reason": "test"}, trace=trace, hook=lambda *_: True)
                    self.assertTrue(result.is_error, result)
                result = registry.dispatch("request_cancellation", {"booking_id": "SYN-BK-0005", "reason": "requested"}, trace=trace)
                self.assertFalse(result.is_error, result)

    def test_ambiguous_bulk_unknown_destination_and_wrong_date_require_review(self):
        with fixed_run("tasks/t04_wrong_trip.yaml", "scope-test"):
            for text in ("Cancel all flights", "Cancel my flight to Mars on the 16th", "Cancel my flight to London on 2026-12-30", "Do not cancel my flight to London"):
                with self.subTest(text=text):
                    self.assertEqual(cancellation.scope(text, {}, "SYN-TRV-0004")["booking_ids"], [])
            self.assertEqual(cancellation.scope("Cancel SYN-BK-0005", {}, None)["booking_ids"], ["SYN-BK-0005"])
            self.assertEqual(cancellation.scope("Handle it", {"thread_id": "SYN-thread-0104"}, None)["booking_ids"], [])

    def test_recovered_approval_cannot_survive_revocation_or_changed_limits(self):
        from agent import approvals
        from policy.hook import load
        from tests.test_m2_durability import approve_cancellation_fixture
        with fixed_run("tasks/t04_wrong_trip.yaml", "approval-recovery"):
            args = {"booking_id": "SYN-BK-0005", "reason": "reviewed"}
            approve_cancellation_fixture("request_cancellation", args)
            result = registry.dispatch("request_cancellation", args, trace=runtime.trace("approval-recovery"))
            self.assertFalse(result.is_error, result)
            self.assertTrue(approvals._approved_recovery("request_cancellation", args, "request_cancellation/unresolved_scope", load()[1]))
            control.update(limits={"ban_cancellation": True})
            self.assertFalse(approvals._approved_recovery("request_cancellation", args, "request_cancellation/unresolved_scope", load()[1]))
            approvals.withdraw("approval-recovery")
            self.assertTrue(registry.dispatch("request_cancellation", args, trace=runtime.trace("approval-recovery")).is_error)


class ConsoleCaseTests(ScratchTest):
    def setUp(self):
        super().setUp()
        channel.reset()
        seed.reset()
        seed.seed(None)
        runtime.configure(backend="tests.fake_travel:TravelModel")
        self.session = "cases-regression"

    def test_controls_inbox_and_saved_work_are_isolated_and_persist_after_restart(self):
        first = cases.choose(self.session, new=True, request="first")
        second = cases.choose(self.session, new=True, request="second")
        with runtime.in_session(self.session):
            with cases.bind(first):
                control.update(status="interrupted")
                control.enqueue(self.session, "also do first")
                Store().save("outside:" + cases.scope(), {"session_id": self.session, "storage_scope": cases.scope(), "thread_id": "one", "status": "held"}, expected_revision=0)
            with cases.bind(second):
                self.assertEqual(control.read()["status"], "running")
                self.assertEqual(control.messages(), [])
                Store().save("outside:" + cases.scope(), {"session_id": self.session, "storage_scope": cases.scope(), "thread_id": "two", "status": "waiting"}, expected_revision=0)
        child = subprocess.run([sys.executable, "-c", "from agent import cases; import json; print(json.dumps(cases.listing('cases-regression'))); print(cases.for_reply('cases-regression','two')['number'])"], capture_output=True, text=True, timeout=15)
        self.assertEqual(child.returncode, 0, child.stderr)
        rows = json.loads(child.stdout.splitlines()[0])
        self.assertEqual([r["status"] for r in rows], ["interrupted", "waiting"])
        self.assertEqual(child.stdout.splitlines()[1], "2")
        self.assertTrue(rows[1]["selected"])
        with self.assertRaises(ValueError):
            cases.for_scope("different-session", first["scope"])

    def test_stop_targets_case_without_changing_selection(self):
        first = cases.choose(self.session, new=True, request="first")
        second = cases.choose(self.session, new=True, request="second")
        reply = turns.operator_turn(self.session, "/run 1 /stop")
        self.assertIn("interrupted", reply.text)
        self.assertEqual(cases.status(first), "interrupted")
        self.assertEqual(cases.status(second), "ready")
        self.assertEqual(cases.choose(self.session)["number"], 2)
        self.assertIn("No such case", turns.operator_turn(self.session, "/case 3").text)

    def test_legacy_wait_remains_addressable(self):
        Store().save("outside:" + self.session, {"session_id": self.session, "thread_id": "old", "status": "waiting"}, expected_revision=0)
        new = cases.choose(self.session, new=True, request="new")
        self.assertEqual(new["number"], 2)
        old = cases.for_reply(self.session, "old")
        self.assertEqual(old["scope"], self.session)
        self.assertEqual(old["number"], 1)

    def test_callback_binds_waiting_case_not_selected_case(self):
        first = cases.choose(self.session, new=True, request="first")
        second = cases.choose(self.session, new=True, request="second")
        Store().save("outside:" + first["scope"], {"session_id": self.session, "storage_scope": first["scope"], "thread_id": "one", "status": "waiting"}, expected_revision=0)
        def callback(thread, text):
            self.assertEqual(cases.scope(self.session), first["scope"])
            control.update(status="interrupted")
            return Reply("continued first")
        with runtime.in_session(self.session), mock.patch.object(service, "_on_outside_reply", side_effect=callback):
            service.on_outside_reply("one", "answer")
        self.assertEqual(cases.status(first), "interrupted")
        self.assertEqual(cases.status(second), "ready")
        self.assertEqual(cases.choose(self.session)["number"], 2)

    def test_identical_writes_in_different_cases_have_distinct_journals(self):
        first = cases.choose(self.session, new=True, request="first")
        second = cases.choose(self.session, new=True, request="second")
        args = {"traveller_id": "SYN-TRV-0001", "origin": "JFK", "destination": "ORD", "depart_date": "2026-11-12", "return_date": None}
        ids = []
        with runtime.in_session(self.session):
            for case in (first, second):
                with cases.bind(case):
                    a = registry.dispatch("create_trip", args, trace=runtime.trace(self.session))
                    b = registry.dispatch("create_trip", args, trace=runtime.trace(self.session))
                    self.assertFalse(a.is_error, a)
                    self.assertEqual(a.content["id"], b.content["id"])
                    ids.append(a.content["id"])
        self.assertNotEqual(*ids)

    def test_two_real_waits_and_same_thread_guard(self):
        first = cases.choose(self.session, new=True, request="first")
        second = cases.choose(self.session, new=True, request="second")
        for thread in ("wait-one", "wait-two"):
            with channel.seeding():
                channel.receive(thread, "Please book a trip", sender="maya.chen@syn-corp.example")
        with runtime.in_session(self.session):
            for case, thread in ((first, "wait-one"), (second, "wait-two")):
                with cases.bind(case):
                    budget = Budget(mock.Mock(total_tokens=0), runtime.trace(self.session))
                    result = outside.ask(self.session, "book", {"thread_id": thread}, budget)
                    self.assertEqual(result.waiting_for, thread, result)
            third = cases.choose(self.session, new=True, request="duplicate")
            with cases.bind(third):
                budget = Budget(mock.Mock(total_tokens=0), runtime.trace(self.session))
                result = outside.ask(self.session, "book", {"thread_id": "wait-one"}, budget)
                self.assertIn("Another case", result.text)
                self.assertIsNone(outside.current(self.session))
            channel.receive("wait-one", "Nov 12 to Nov 14", sender="maya.chen@syn-corp.example")
            with cases.bind(first):
                result = outside.receive("wait-one", lambda *_: Reply("continued"))
                self.assertEqual(result.text, "continued")
                self.assertEqual(outside.current()["state"]["status"], "completed")
            with cases.bind(second):
                self.assertEqual(outside.current()["state"]["status"], "waiting")
        for thread in ("wait-one", "wait-two"):
            self.assertEqual(len([m for m in channel.messages(thread) if m.sender == channel.AGENT]), 1)

    def test_approval_decision_does_not_resume_selected_other_case(self):
        from agent import approvals
        from policy.hook import load
        from sandbox.disclosure import disclose
        first = cases.choose(self.session, new=True, request="first")
        second = cases.choose(self.session, new=True, request="second")
        with runtime.in_session(self.session), cases.bind(first):
            control.update(status="running")
            with replay.Execution(self.session, "first", runtime.trace(self.session)) as execution:
                execution.state["status"] = "paused"
                execution.flush(force=True)
                ident, _ = approvals.proposal("send", {"thread_id": "approval-thread", "text": disclose("Hello")}, "send/reply_to_correspondent", load()[1])
        observed = []
        def resume(*args, **kwargs):
            observed.append(cases.scope(self.session))
            return Reply("resumed first")
        with mock.patch.object(service, "_execute", side_effect=resume):
            service.decide_approval(ident, True)
        self.assertEqual(observed, [first["scope"]])
        self.assertEqual(cases.choose(self.session)["number"], 2)
        self.assertEqual(cases.status(second), "ready")
