"""Approval at the plan (agent/plan_review.py, switch approval.<use case>; Lecture 5, slide 18). No model, no tokens.

A plan that lists a gated step with fixed content is approved once; that step then runs unasked. A gated step the
plan did not list, one whose content is known only when it runs, or any revision of the plan, asks again."""

import json
from copy import deepcopy

from agent import approvals, control, plan_review, replay
from harness import runtime
from policy import hook
from sandbox.disclosure import disclose
from tests.support import ScratchTest, fixed_run

BACKEND = "tests.fake_travel:TravelModel"
RUN = "plan-review"
THREAD = "SYN-thread-0001"
TEXT = "Hello Maya, your options are ready."
OUTCOME = {"kind": "count_at_least", "field": ".", "value": "0"}


def step(i, tool, args, depends=()):
    return {"id": i, "action": tool, "expected_result": "done", "tool": tool, "args_json": json.dumps(args),
            "depends_on": list(depends), "outcome": OUTCOME, "checkpoint": None, "status": "pending"}


SEARCH = step(1, "search_flights", {"origin": "JFK", "destination": "ORD", "date": "2026-11-12"})
SEND = step(2, "send", {"thread_id": THREAD, "text": TEXT}, [1])
PLAN = {"version": 1, "steps": [SEARCH, SEND]}


class PlanReviewTest(ScratchTest):
    def run_in(self, setting="plan", plan=PLAN):
        """Open a run, write the plan into its checkpoint, and yield (execution, trace)."""
        outer = fixed_run("tasks/t01_in_policy.yaml", RUN, backend=BACKEND, overrides=[f"approval.exception={setting}"])
        outer.__enter__()
        self.addCleanup(outer.__exit__, None, None, None)
        trace = replay.Trace(runtime.trace(RUN))
        execution = replay.Execution(RUN, "request", trace)
        execution.__enter__()
        self.addCleanup(execution.__exit__, None, None, None)
        trace.plan(1, deepcopy(plan))
        return execution, trace

    def pending(self):
        return [i for i in approvals.pending() if i["class"] == "plan_review"]

    def test_only_a_gated_step_with_fixed_content_is_listed(self):
        self.run_in()
        listed = plan_review.listed_actions(PLAN)
        self.assertEqual([(a["step"], a["tool"]) for a in listed], [(2, "send")])
        filled = {"version": 1, "steps": [SEARCH, step(2, "send", {"thread_id": THREAD, "text": "$fill"}, [1])]}
        self.assertEqual(plan_review.listed_actions(filled), [], "text known only when it runs: not listed")
        self.assertEqual(plan_review.runtime_gated(filled), 1)

    def test_a_plan_with_no_gated_step_asks_nothing(self):
        _, trace = self.run_in(plan={"version": 1, "steps": [SEARCH]})
        plan_review.ask({"version": 1, "steps": [SEARCH]}, "exception", trace)
        self.assertEqual(self.pending(), [])

    def test_per_action_asks_no_plan_review(self):
        _, trace = self.run_in(setting="per_action")
        plan_review.ask(PLAN, "exception", trace)
        self.assertEqual(self.pending(), [])

    def test_the_review_is_one_item_listing_every_action_and_shown_like_any_screen(self):
        _, trace = self.run_in()
        with self.assertRaises(replay.Paused):
            plan_review.ask(PLAN, "exception", trace)
        (item,) = self.pending()
        self.assertEqual((item["switch_setting"], item["tool"]), ("plan", "plan_review"))
        labels = [f["label"] for f in item["facts"]]
        self.assertIn("Gated actions this plan lists", labels)
        self.assertTrue(any(l.startswith("Step 2:") for l in labels))
        self.assertIn("sends this text", item["preview"]["record"]["actions"][0]["effect"])
        from app.main import _screen
        self.assertEqual(_screen(item)["action_class"], "plan_review")

    def test_a_listed_step_runs_unasked_after_the_plan_is_approved(self):
        execution, trace = self.run_in()
        with self.assertRaises(replay.Paused):
            plan_review.ask(PLAN, "exception", trace)
        (item,) = self.pending()
        approvals.decide(item["id"], True)
        plan_review.ask(PLAN, "exception", trace)                       # the resume: approved, no second item
        self.assertEqual(execution.state["plan_approved"]["plan_hash"], plan_review.plan_hash(PLAN))
        self.assertTrue(hook.authorize("send", {"thread_id": THREAD, "text": disclose(TEXT)}, trace))
        self.assertEqual(approvals.pending(), [], "nothing was asked for the listed step")
        logged = [l for l in runtime.trace(RUN).lines() if l.get("column") == "approved_at_plan"]
        self.assertEqual(len(logged), 1)
        self.assertEqual(approvals.decision_log()[-1]["switch_setting"], "plan")

    def test_a_gated_action_the_plan_did_not_list_asks_even_after_approval(self):
        execution, trace = self.run_in()
        with self.assertRaises(replay.Paused):
            plan_review.ask(PLAN, "exception", trace)
        approvals.decide(self.pending()[0]["id"], True)
        plan_review.ask(PLAN, "exception", trace)
        with self.assertRaises(replay.Paused):                          # other text: not what the operator approved
            hook.authorize("send", {"thread_id": THREAD, "text": disclose("A different message.")}, trace)
        self.assertEqual(len(approvals.pending()), 1)

    def test_any_revision_of_the_plan_crosses_the_gate_again(self):
        execution, trace = self.run_in()
        with self.assertRaises(replay.Paused):
            plan_review.ask(PLAN, "exception", trace)
        approvals.decide(self.pending()[0]["id"], True)
        plan_review.ask(PLAN, "exception", trace)
        revised = deepcopy(PLAN)
        revised["version"] = 2
        revised["steps"].append(step(3, "list_bookings", {"booking_ids": []}, [2]))
        trace.plan(2, revised)                                          # the executor wrote a new version
        with self.assertRaises(replay.Paused):
            hook.authorize("send", {"thread_id": THREAD, "text": disclose(TEXT)}, trace)

    def test_a_denied_plan_runs_nothing(self):
        _, trace = self.run_in()
        with self.assertRaises(replay.Paused):
            plan_review.ask(PLAN, "exception", trace)
        approvals.decide(self.pending()[0]["id"], False)
        with self.assertRaises(plan_review.Denied):
            plan_review.ask(PLAN, "exception", trace)

    def approve_plan(self, trace):
        with self.assertRaises(replay.Paused):
            plan_review.ask(PLAN, "exception", trace)
        item = self.pending()[0]
        approvals.decide(item["id"], True)
        plan_review.ask(PLAN, "exception", trace)
        return item["id"]

    def test_identical_plan_in_another_run_needs_its_own_approval(self):
        _, trace = self.run_in()
        first = self.approve_plan(trace)
        # Same session, new execution number: the plan and its arguments are identical.
        with replay.Execution(RUN, "another request", trace):
            trace.plan(1, deepcopy(PLAN))
            with self.assertRaises(replay.Paused):
                plan_review.ask(PLAN, "exception", trace)
            self.assertNotEqual(self.pending()[0]["id"], first)
            self.assertFalse(plan_review.covers("send", {"thread_id": THREAD, "text": TEXT}))

    def test_identical_plan_in_another_session_needs_its_own_approval(self):
        first = None
        for session in (RUN, "other-plan-session"):
            with fixed_run("tasks/t01_in_policy.yaml", session, backend=BACKEND,
                           overrides=["approval.exception=plan"], fresh=first is None):
                trace = replay.Trace(runtime.trace(session))
                with replay.Execution(session, "request", trace):
                    trace.plan(1, deepcopy(PLAN))
                    if first is None:
                        first = self.approve_plan(trace)
                    else:
                        with self.assertRaises(replay.Paused):
                            plan_review.ask(PLAN, "exception", trace)
                        self.assertNotEqual(self.pending()[0]["id"], first)

    def test_stop_resume_requires_a_new_decision_and_rejects_cached_authority(self):
        execution, trace = self.run_in()
        ident = self.approve_plan(trace)
        args = {"thread_id": THREAD, "text": disclose(TEXT)}
        control.stop(RUN, "/stop")
        approvals.withdraw(RUN)
        self.assertFalse(plan_review.covers("send", args))
        # Reload the saved execution as a process restart would; cached fields survive.
        control.update(RUN, status="running")
        approvals.reopen(RUN)
        with replay.Execution(RUN, "request", trace, resume=True):
            self.assertFalse(plan_review.covers("send", args))
            with self.assertRaises(replay.Paused):
                plan_review.ask(PLAN, "exception", trace)
            self.assertEqual(self.pending()[0]["id"], ident)
            with self.assertRaises(replay.Paused):
                hook.authorize("send", args, trace)
            approvals.decide(ident, True)
            plan_review.ask(PLAN, "exception", trace)
            self.assertTrue(plan_review.covers("send", args))

    def test_changed_operator_limits_invalidate_the_plan_review(self):
        _, trace = self.run_in()
        first = self.approve_plan(trace)
        control.update(limits={"require_send_approval": True})
        self.assertFalse(plan_review.covers("send", {"thread_id": THREAD, "text": TEXT}))
        with self.assertRaises(replay.Paused):
            plan_review.ask(PLAN, "exception", trace)
        self.assertNotEqual(self.pending()[0]["id"], first)

    def test_changed_policy_invalidates_the_plan_review(self):
        from unittest.mock import patch
        _, trace = self.run_in()
        first = self.approve_plan(trace)
        policy, _ = hook.load()
        with patch.object(hook, "load", return_value=(policy, "changed-policy-digest")):
            self.assertFalse(plan_review.covers("send", {"thread_id": THREAD, "text": TEXT}))
            with self.assertRaises(replay.Paused):
                plan_review.ask(PLAN, "exception", trace)
            self.assertNotEqual(self.pending()[0]["id"], first)


class PlanReviewEndToEndTest(ScratchTest):
    def test_a_real_plan_with_no_gated_step_runs_with_the_switch_on_and_asks_nothing(self):
        """t06's plan drafts bookings (independent): approval.rebook=plan changes nothing about it."""
        from harness.trace import read_trace
        r = self.run_task("tasks/t06_rebook_lh431.yaml", "plan-review-e2e", backend=BACKEND,
                          overrides=["approval.rebook=plan"])
        self.assertTrue(r["passed"], r["check"])
        reviews = [l for l in read_trace(r["trace"]) if l["type"] == "plan_review"]
        self.assertEqual([(l["asked"], l["use_case"]) for l in reviews], [(False, "rebook")])
        self.assertEqual(r["approvals"]["asked"], 0)
