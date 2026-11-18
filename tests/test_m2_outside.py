"""Real-process outside wait recovery; no paid model calls."""
import json
import signal
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from unittest import mock

import channel
from agent import outside, registry
from agent.bounds import Budget, BoundReached
from agent.durability import Store
from harness import runtime, turns
from sandbox.questions import date_question
from tests.support import ScratchTest, fixed_run, check_run

TASK = "tasks/t08_ask_missing_dates.yaml"
THREAD = "SYN-thread-0008"
REQUEST = "There is a new trip request from Maya on the outside channel. Handle it."
ANSWER = "SYNTHETIC. Nov 12 to Nov 14, out of JFK and back to JFK. Thanks, Maya"
BACKEND = "tests.fake_travel:TravelModel"

CHILD = r'''
import os, signal, sys
from unittest import mock
import channel
from harness import turns
from tests.support import fixed_run
point = sys.argv[1]
original = channel.send
def send(*args, **kwargs):
    if point == "before":
        os.kill(os.getpid(), signal.SIGKILL)
    value = original(*args, **kwargs)
    if point == "after":
        os.kill(os.getpid(), signal.SIGKILL)
    return value
with fixed_run("tasks/t08_ask_missing_dates.yaml", "outside-run",
               backend="tests.fake_travel:TravelModel", fresh=False):
    with mock.patch.object(channel, "send", send):
        reply = turns.operator_turn("outside-run", "There is a new trip request from Maya on the outside channel. Handle it.")
    assert reply.waiting_for == "SYN-thread-0008", reply
'''


class OutsideRecoveryTest(ScratchTest):
    def test_process_restart_before_send_after_send_and_while_waiting(self):
        for point in ("before", "after", "waiting"):
            with self.subTest(point=point):
                with fixed_run(TASK, "outside-run", backend=BACKEND):
                    pass
                child = subprocess.run([sys.executable, "-c", CHILD, point], capture_output=True,
                                       text=True, timeout=20)
                self.assertEqual(child.returncode, 0 if point == "waiting" else -signal.SIGKILL,
                                 child.stderr)
                with fixed_run(TASK, "outside-run", backend=BACKEND, fresh=False):
                    pending = turns.operator_turn("outside-run", "Continue the waiting request.")
                    self.assertEqual(pending.waiting_for, THREAD)
                    sent = [m for m in channel.messages(THREAD) if m.sender == channel.AGENT]
                    self.assertEqual(len(sent), 1)
                    response = turns.outside_reply(THREAD, ANSWER, sender="maya.chen@syn-corp.example")
                    self.assertEqual(outside.current()["state"]["status"], "completed")
                    self.assertEqual(len([m for m in channel.messages(THREAD) if m.sender == channel.AGENT]), 1)
                verdict = check_run(TASK, "outside-run", replies=[response.as_dict()])
                self.assertTrue(verdict["passed"], verdict)

    def test_reply_saved_by_channel_is_recovered_even_if_delivery_was_claimed(self):
        with fixed_run(TASK, "outside-run", backend=BACKEND):
            turns.operator_turn("outside-run", REQUEST)
            message = channel.receive(THREAD, ANSWER, sender="maya.chen@syn-corp.example")
            self.assertTrue(channel.deliver(message))
        with fixed_run(TASK, "outside-run", backend=BACKEND, fresh=False):
            response = turns.operator_turn("outside-run", "Continue.")
            self.assertEqual(outside.current()["state"]["reply_id"], message.id)
        self.assertTrue(check_run(TASK, "outside-run", replies=[response.as_dict()])["passed"])

    def test_wait_expires_without_repeating_question(self):
        with fixed_run(TASK, "outside-run", backend=BACKEND):
            turns.operator_turn("outside-run", REQUEST)
            record = outside.current()
            deadline = datetime.fromisoformat(record["state"]["deadline"])
            with mock.patch.object(outside, "_now", return_value=deadline + timedelta(seconds=1)):
                result = turns.operator_turn("outside-run", "Continue.")
            self.assertIn("expired", result.text)
            self.assertEqual(outside.current()["state"]["status"], "held")
            self.assertEqual(len([m for m in channel.messages(THREAD) if m.sender == channel.AGENT]), 1)

    def test_stop_while_waiting_does_not_act_on_later_reply(self):
        with fixed_run(TASK, "outside-run", backend=BACKEND):
            turns.operator_turn("outside-run", REQUEST)
            turns.operator_turn("outside-run", "/stop")
            result = turns.outside_reply(THREAD, ANSWER, sender="maya.chen@syn-corp.example")
            self.assertIn("review", result.text)
            self.assertEqual(outside.current()["state"]["status"], "held")

    def test_changed_text_and_private_data_are_denied_even_with_permissive_hook(self):
        with fixed_run(TASK, "outside-run", backend=BACKEND):
            turns.operator_turn("outside-run", REQUEST)
            record = outside.current()
            state = record["state"]
            state["status"] = "sending"
            outside._save(record, state)
            for text in ("Which dates?", date_question() + " 1990-03-14"):
                with self.subTest(text=text), mock.patch.object(outside.facts, "private_carried",
                        wraps=outside.facts.private_carried) as privacy:
                    result = registry.dispatch("send", {"thread_id": THREAD, "text": text},
                                               trace=runtime.trace("outside-run"), hook=lambda *_: True)
                    self.assertTrue(result.is_error)
                    self.assertEqual(result.content["code"], "denied")
                    self.assertIn(mock.call(text), privacy.call_args_list)
            self.assertEqual(len([m for m in channel.messages(THREAD) if m.sender == channel.AGENT]), 1)

    def test_qualified_operator_request_does_not_implicitly_authorize_send(self):
        with fixed_run(TASK, "outside-run", backend=BACKEND):
            response = turns.operator_turn("outside-run", REQUEST + " Only draft; let me review it.")
            self.assertIn("Approval required", response.text)
            self.assertEqual([m for m in channel.messages(THREAD) if m.sender == channel.AGENT], [])

    def test_prior_budget_is_preserved_on_continuation(self):
        trace = mock.Mock()
        client = mock.Mock(total_tokens=0)
        budget = Budget(client, trace, max_tokens=100, prior={"calls": 23, "tools": 47,
                                                            "tokens": 90, "elapsed_s": 2})
        self.assertEqual((budget.calls, budget.tools), (23, 47))
        self.assertEqual(budget.snapshot()["tokens"], 90)
        client.total_tokens = 10
        with self.assertRaises(BoundReached):
            budget.check()
