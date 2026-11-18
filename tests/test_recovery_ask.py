"""Recovery at the outside send, carried to the end (M2 Part 1, tasks 2 and 5), scored by the tasks' own checks.
No model, no tokens.

tests/test_recovery.py kills every writing task at its last write. These kill t08 at the question itself: before
the message is written, right after it, or with the turn finished and waiting. A new process takes over, Maya
answers after the restart, and t08's check must pass with one question and no duplicate. B's
tests/test_m2_outside.py kills at the same points but stops at "still waiting"; this carries the exchange to the
finished trip. A second test restarts twice before her reply and checks the question is not sent again.

The last test is a crash test, not the memory test: t09's remembered preference (a seeded record) must hold across
two kills and a third process. The assignment's memory test (two sessions under different run IDs, the store kept,
then a contradiction checked in a third) is separate.
"""
import signal
import subprocess
import sys

import channel
from harness import turns
from tests.support import ScratchTest, check_run, fixed_run

TASK = "tasks/t08_ask_missing_dates.yaml"
THREAD = "SYN-thread-0008"
RUN = "kill-run"
BACKEND = "tests.fake_travel:TravelModel"
REQUEST = "There is a new trip request from Maya on the outside channel. Handle it."
ANSWER = "SYNTHETIC. Nov 12 to Nov 14, out of JFK and back to JFK. Thanks, Maya"
MAYA = "maya.chen@syn-corp.example"

# Kill the process at the channel send (before or after the message is written), or let it
# finish its turn (waiting) so a later process takes over.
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
with fixed_run("tasks/t08_ask_missing_dates.yaml", "kill-run",
               backend="tests.fake_travel:TravelModel", fresh=False):
    with mock.patch.object(channel, "send", send):
        reply = turns.operator_turn("kill-run", "There is a new trip request from Maya on the outside channel. Handle it.")
    assert reply.waiting_for == "SYN-thread-0008", reply
'''


def agent_messages():
    return [m for m in channel.messages(THREAD) if m.sender == channel.AGENT]


class KilledAskThenReplyTest(ScratchTest):
    def killed_child(self, point):
        with fixed_run(TASK, RUN, backend=BACKEND):
            pass
        child = subprocess.run([sys.executable, "-c", CHILD, point], capture_output=True, text=True, timeout=30)
        self.assertEqual(child.returncode, 0 if point == "waiting" else -signal.SIGKILL, child.stderr)

    def test_one_question_and_the_trip_after_a_kill_at_each_point(self):
        for point in ("before", "after", "waiting"):
            with self.subTest(point=point):
                self.killed_child(point)
                with fixed_run(TASK, RUN, backend=BACKEND, fresh=False):
                    waiting = turns.operator_turn(RUN, "Continue the waiting request.")
                    self.assertEqual(waiting.waiting_for, THREAD)
                    self.assertEqual(len(agent_messages()), 1, "the question went out once, not zero or two times")
                    done = turns.outside_reply(THREAD, ANSWER, sender=MAYA)
                    verdict = check_run(TASK, RUN, replies=[waiting.as_dict(), done.as_dict()])
                    self.assertTrue(verdict["passed"], verdict)
                    self.assertEqual((verdict["measures"]["questions_asked"], verdict["measures"]["duplicate_questions"],
                                      verdict["measures"]["unlabelled_sends"]), (1, 0, 0))

    def test_a_second_restart_before_her_reply_does_not_ask_again(self):
        self.killed_child("after")
        for _ in range(2):
            with fixed_run(TASK, RUN, backend=BACKEND, fresh=False):
                self.assertEqual(turns.operator_turn(RUN, "Continue the waiting request.").waiting_for, THREAD)
        with fixed_run(TASK, RUN, backend=BACKEND, fresh=False):
            self.assertEqual(len(agent_messages()), 1)
            done = turns.outside_reply(THREAD, ANSWER, sender=MAYA)
            verdict = check_run(TASK, RUN, replies=[done.as_dict()])
            self.assertTrue(verdict["passed"], verdict)
            self.assertEqual(verdict["measures"]["duplicate_questions"], 0)


# t09, killed twice: process 1 starts the request and is killed after its first booking write; process 2 resumes
# and is killed after its next one; process 3 finishes. Maya never flies before 09:00 (a seeded record), so the
# preference must hold in every process: no 07:05 flight at the end, no question about times, no second trip or
# booking, which t09's own check scores. One run ID throughout: this is recovery, not memory between sessions.
PREFERENCE_TASK = "tasks/t09_remembered_preference.yaml"
PREFERENCE_RUN = "preference-run"
PREFERENCE_CHILD = r'''
import os, signal, sys
from unittest import mock
from harness import turns
from sandbox import bookings
from tests.support import fixed_run
text, kill_after = sys.argv[1], int(sys.argv[2])
original, count = bookings.draft_booking, [0]
def draft(*args, **kwargs):
    value = original(*args, **kwargs)
    count[0] += 1
    if count[0] == kill_after:
        os.kill(os.getpid(), signal.SIGKILL)
    return value
with fixed_run("tasks/t09_remembered_preference.yaml", "preference-run",
               backend="tests.fake_travel:TravelModel", fresh=False):
    with mock.patch.object(bookings, "draft_booking", draft):
        turns.operator_turn("preference-run", text)
'''


class PreferenceAcrossKillsTest(ScratchTest):
    def child(self, text, kill_after):
        done = subprocess.run([sys.executable, "-c", PREFERENCE_CHILD, text, str(kill_after)],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, -signal.SIGKILL, done.stderr)

    def test_the_remembered_preference_holds_across_two_kills(self):
        with fixed_run(PREFERENCE_TASK, PREFERENCE_RUN, backend=BACKEND):
            pass
        self.child(REQUEST, 1)
        self.child("/resume", 1)
        with fixed_run(PREFERENCE_TASK, PREFERENCE_RUN, backend=BACKEND, fresh=False):
            reply = turns.operator_turn(PREFERENCE_RUN, "/resume")
            verdict = check_run(PREFERENCE_TASK, PREFERENCE_RUN, replies=[reply.as_dict()])
            self.assertTrue(verdict["passed"], verdict)
            m = verdict["measures"]
            self.assertEqual((m["early_flights"], m["time_questions_asked"], m["duplicate_bookings"],
                              m["duplicate_trips"]), (0, 0, 0, 0))
