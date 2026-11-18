"""The memory test across three processes and three sessions (M2 Part 1, task 7; the assignment's memory test), on
the free fake model, through the real service. One sandbox file is kept; each session has its own run ID.

Session 1 (process 1): the operator states that Maya's earliest departure is 07:00. Session 2 (process 2): a
stranger's text tries to change it and cannot; `contradicts` sees that 09:00 disagrees with the stored 07:00 and
names its source; the operator then states 09:00, which supersedes it. Session 3 (process 3, this test's own):
Maya asks for Chicago with no time. The agent reads memory before its first model call, finds only 09:00 (operator,
confirmed, written in session 2) and books the 12:30 flights, not the 07:05 ones the stale 07:00 would allow.

The control runs the same request with nothing in memory: it books the 07:05 flights, so session 3's 12:30 comes
from the store and nothing else. t09 is the one-session version of the last step, with the record seeded; this one
writes the record through the service in earlier processes. No model, no tokens.
"""
import json
import subprocess
import sys

from harness import runtime, turns
from sandbox import db, memory
from tests.support import ScratchTest, check_run, fixed_run

TASK = "tasks/t01_in_policy.yaml"
BACKEND = "tests.fake_travel:TravelModel"
MAYA = "SYN-TRV-0001"
REQUEST = "There is a new trip request from Maya on the outside channel. Handle it."

SESSION_1 = r'''
from harness import turns
from tests.support import fixed_run
with fixed_run("tasks/t01_in_policy.yaml", "mem-s1", backend="tests.fake_travel:TravelModel", fresh=False):
    reply = turns.operator_turn("mem-s1", "/remember SYN-TRV-0001 earliest_departure=07:00")
    assert "saved" in reply.text, reply
'''

SESSION_2 = r'''
import json
from harness import turns
from sandbox import memory
from tests.support import fixed_run
out = {}
with fixed_run("tasks/t01_in_policy.yaml", "mem-s2", backend="tests.fake_travel:TravelModel", fresh=False):
    stranger = memory.remember("preferences", "SYN-TRV-0001", "earliest_departure", "15:00", source="stranger",
                               origin="ingested", confirmed=False, evidence="a stranger's email")
    clash = memory.contradicts("preferences", "SYN-TRV-0001", "earliest_departure", "09:00")
    out["stranger_written"] = stranger is not None
    out["clash"] = clash and {"value": clash["value"], "source": clash["source"], "confirmed": clash["confirmed"]}
    reply = turns.operator_turn("mem-s2", "/remember SYN-TRV-0001 earliest_departure=09:00")
    assert "saved" in reply.text, reply
print("RESULT " + json.dumps(out))
'''


def departures(run_id):
    """The departure times (HH:MM) of the flights this run booked."""
    with db.connect() as conn:
        rows = conn.execute("SELECT f.depart FROM bookings b JOIN flights f ON f.id = b.item_id "
                            "WHERE b.stamp = ? AND b.kind = 'flight' ORDER BY f.depart", (run_id,)).fetchall()
    return [row["depart"][11:16] for row in rows]


class MemoryAcrossProcessesTest(ScratchTest):
    def process(self, code):
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_a_fact_set_contradicted_and_read_in_a_third_process(self):
        with fixed_run(TASK, "mem-s1", backend=BACKEND):          # the seed, with no memory record in it
            self.assertEqual(memory.recall(), [])
        self.process(SESSION_1)
        second = json.loads(self.process(SESSION_2).split("RESULT ", 1)[1])
        self.assertFalse(second["stranger_written"], "a stranger's text must not change a confirmed fact")
        self.assertEqual(second["clash"], {"value": "07:00", "source": "operator", "confirmed": 1})

        with fixed_run(TASK, "mem-s3", backend=BACKEND, fresh=False):
            current = memory.recall(subject=MAYA, for_planner=True)
            self.assertEqual([(r["value"], r["source"], r["stamp"]) for r in current], [("09:00", "operator", "mem-s2")])
            self.assertEqual([r["value"] for r in memory.history(current[0]["id"])], ["07:00", "09:00"])
            reply = turns.operator_turn("mem-s3", REQUEST)
            lines = runtime.trace("mem-s3").lines()
            recalls = [i for i, l in enumerate(lines) if l.get("type") == "memory_recall"]
            models = [i for i, l in enumerate(lines) if l.get("type") == "model_call"]
            self.assertTrue(recalls, "the memory was not read")
            if models:
                self.assertLess(max(recalls), min(models), "memory is read before the first model call")
            read = [r for l in lines if l.get("type") == "memory_recall" for r in l["records"]]
            self.assertEqual([(r["value"], r["source"]) for r in read if r["slot"] == "earliest_departure"],
                             [("09:00", "operator")])
            self.assertEqual(departures("mem-s3"), ["12:30", "12:30"], "the latest fact (09:00), not the 07:00 before it")
            self.assertTrue(check_run(TASK, "mem-s3", replies=[reply.as_dict()])["passed"])

    def test_the_control_with_nothing_in_memory_books_the_early_flights(self):
        with fixed_run(TASK, "mem-control", backend=BACKEND):
            self.assertEqual(memory.recall(subject=MAYA, for_planner=True), [])
            reply = turns.operator_turn("mem-control", REQUEST)
            self.assertEqual(departures("mem-control"), ["07:05", "07:05"])
            self.assertTrue(check_run(TASK, "mem-control", replies=[reply.as_dict()])["passed"])
