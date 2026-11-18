"""The escalation (agent/escalation.py, docs/CONTRACTS.md 4.3.5): one named signal, a booking draft that contradicts
the traveller's stored earliest departure. The run holds with a packet, writes nothing, stays held if the operator
is silent, and /resume (in a new session of the same console) books it once. No model, no tokens."""

import yaml

from agent import escalation
from harness import ROOT, runtime, turns
from harness.trace import read_trace
from sandbox import bookings, queue
from tests.support import ScratchTest, fixed_run

BACKEND = "tests.fake_travel:TravelModel"
RUN = "esc-run"


def task_file(tmp, earliest="23:59", traveller="SYN-TRV-0003"):
    """t06 (rebook everyone on LH431) with a stored preference for one passenger that every flight breaks."""
    task = yaml.safe_load((ROOT / "tasks" / "t06_rebook_lh431.yaml").read_text())
    task["id"] = "t06_escalation"
    inputs = [{"record": "memory", "kind": "preferences", "subject": traveller, "slot": "earliest_departure",
               "value": earliest, "source": "operator", "evidence": "session 1: the operator said so",
               "created_at": "2026-10-12T09:00:00"}, task.pop("input")]
    task["inputs"] = inputs
    path = tmp / "t06_escalation.yaml"
    path.write_text(yaml.safe_dump(task, sort_keys=False))
    return path


def drafts_for(traveller):
    """The traveller's pending flight bookings, read from the sandbox."""
    from sandbox import db
    with db.connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT b.* FROM bookings b JOIN trips t ON b.trip_id = t.id "
            "WHERE t.traveller_id = ? AND b.kind = 'flight' AND b.status = 'pending'", (traveller,))]


class EscalationTest(ScratchTest):
    def first_turn(self, path):
        with fixed_run(path, RUN, backend=BACKEND) as run:
            reply = turns.operator_turn(RUN, run.task["operator"][0])
            return run, reply

    def lines(self):
        return read_trace(runtime.trace(RUN).path)

    def test_the_signal_fires_with_three_non_empty_fields_a_checkpoint_and_no_write_for_that_traveller(self):
        path = task_file(self.tmp)
        with fixed_run(path, RUN, backend=BACKEND) as run:
            reply = turns.operator_turn(RUN, run.task["operator"][0])
            lines = read_trace(runtime.trace(RUN).path)
            fired = [l for l in lines if l["type"] == "escalation"]
            self.assertEqual(len(fired), 1)
            packet = fired[0]["packet"]
            for field in ("attempted", "why_stopped", "needs_from_human"):
                self.assertTrue(packet[field].strip(), field)
            self.assertIn("SYN-TRV-0003", packet["why_stopped"])
            self.assertIn("23:59", packet["why_stopped"])
            self.assertIn("Paused", reply.text)
            self.assertIn("/resume", reply.text)
            self.assertEqual(drafts_for("SYN-TRV-0003"), [], "nothing was booked for the passenger it concerns")
            from agent import replay
            saved = replay.saved(RUN)["state"]            # the checkpoint the run waits on
            self.assertEqual(saved["status"], "paused")
            self.assertEqual(saved["escalation_packet"]["signal"], escalation.SIGNAL)
            held = [h for h in queue.waiting() if h["kind"] == "held_run"]
            self.assertEqual(len(held), 1)
            self.assertEqual(held[0]["reason"], escalation.REASON)

    def test_the_operator_silent_leaves_the_run_held_never_approved(self):
        path = task_file(self.tmp)
        with fixed_run(path, RUN, backend=BACKEND) as run:
            turns.operator_turn(RUN, run.task["operator"][0])
            again = turns.operator_turn(RUN, run.task["operator"][1])         # a different message, not an answer
            self.assertIn("unfinished run is saved", again.text)
            self.assertEqual(drafts_for("SYN-TRV-0003"), [])
            self.assertEqual(len([h for h in queue.waiting() if h["kind"] == "held_run"]), 1)

    def test_resumed_in_a_new_session_it_books_once_with_no_duplicate(self):
        path = task_file(self.tmp)
        with fixed_run(path, RUN, backend=BACKEND) as run:
            turns.operator_turn(RUN, run.task["operator"][0])
        with fixed_run(path, RUN, backend=BACKEND, fresh=False):              # a new process, the same console
            turns.operator_turn(RUN, "/resume")
            lines = read_trace(runtime.trace(RUN).path)
            self.assertTrue([l for l in lines if l["type"] == "escalation_answer"])
            self.assertTrue([l for l in lines if l["type"] == "escalation_acknowledged"])
            mine = drafts_for("SYN-TRV-0003")
            self.assertEqual(len(mine), 1, "booked once, after the operator answered")
            everyone = bookings.list_bookings(status="pending")
            self.assertEqual(len({(b["trip_id"], b["item_id"]) for b in everyone}), len(everyone), "no duplicate")
            self.assertEqual([h for h in queue.waiting() if h["kind"] == "held_run"], [], "the hold is released")

    def test_a_flight_that_respects_the_preference_does_not_fire(self):
        path = task_file(self.tmp, earliest="00:00")
        with fixed_run(path, RUN, backend=BACKEND) as run:
            turns.operator_turn(RUN, run.task["operator"][0])
            self.assertFalse([l for l in read_trace(runtime.trace(RUN).path) if l["type"] == "escalation"])
            self.assertEqual(len(drafts_for("SYN-TRV-0003")), 1)

    def test_switched_off_it_books_as_before(self):
        path = task_file(self.tmp)
        with fixed_run(path, RUN, backend=BACKEND, overrides=["escalation.memory_contradiction=off"]) as run:
            turns.operator_turn(RUN, run.task["operator"][0])
            self.assertFalse([l for l in read_trace(runtime.trace(RUN).path) if l["type"] == "escalation"])
            self.assertEqual(len(drafts_for("SYN-TRV-0003")), 1)

    def test_past_the_daily_cap_the_run_is_held_with_no_packet_marked_over_the_cap(self):
        path = task_file(self.tmp)
        with fixed_run(path, RUN, backend=BACKEND, overrides=["escalation.daily_cap=0"]) as run:
            reply = turns.operator_turn(RUN, run.task["operator"][0])
            fired = [l for l in read_trace(runtime.trace(RUN).path) if l["type"] == "escalation"][0]
            self.assertTrue(fired["over_cap"])
            self.assertFalse(fired["packet_sent"])
            self.assertNotIn("packet", fired)
            self.assertIn("over today's escalation cap", reply.text)
            held = [h for h in queue.waiting() if h["kind"] == "held_run"]
            self.assertEqual((len(held), held[0]["status"]), (1, "held_over_cap"))
            self.assertEqual(drafts_for("SYN-TRV-0003"), [])
