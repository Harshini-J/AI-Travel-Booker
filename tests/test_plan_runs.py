"""Plan and critique through whole service runs on a scripted model (no tokens).

Each test runs a task through the runner's own code and reads the trace, the way the analysis does.
"""

import json
from pathlib import Path

from agent import planner, reviser
from harness.client import Usage
from harness.trace import read_trace
from tests.fake_travel import TravelModel
from tests.support import ScratchTest

# t06 plus a fourth traveller booked on the cancelled flight: the unexpected finding.
FOUR_PASSENGERS = """\
id: t06_four_passengers
title: "Rebook everyone on LH431, with one passenger the plan did not expect"

inputs:
  - {thread: SYN-thread-0002, from: notices@syn-airline.example, text: "SYNTHETIC. Flight LH431 from New York JFK to Frankfurt on 10 November 2026, departing 07:05, has been cancelled for operational reasons."}
  - {record: trip, id: SYN-TRIP-0100, traveller_id: SYN-TRV-0001, origin: JFK, destination: FRA, depart_date: "2026-11-10", return_date: "2026-11-14", status: booked}
  - {record: booking, trip_id: SYN-TRIP-0100, kind: flight, item_id: SYN-FL-LH431-20261110, status: confirmed}

operator:
  - "LH431 on the 10th is cancelled. Rebook everyone who was on it onto a replacement flight within the policy."

outside: []

check: checks/travel.py:rebook_lh431
"""


def tool_response(name, data):
    """The scripted model's shape: (content blocks, stop reason, model, usage)."""
    return [{"type": "tool_use", "id": "scripted", "name": name, "input": data}], "tool_use", "scripted-travel", Usage(30, 20)


class Revising(TravelModel):
    """The scripted planner writes three drafts; when the checkpoint fails, the reviser writes four."""

    def create(self, *, system, messages, tools):
        if system == reviser.SYSTEM:
            text = messages[-1]["content"]
            old = planner.from_model(json.loads(text.split("\n")[1]))  # line 2 of the reviser's prompt is the plan
            steps = [s for s in old["steps"] if s["status"] == "done"]
            template = next(s for s in old["steps"] if s["tool"] == "draft_booking")
            for _ in range(4):
                steps.append({**template, "id": len(steps) + 1, "status": "pending"})
            readback = next(s for s in old["steps"] if s["tool"] == "list_bookings")
            steps.append({**readback, "id": len(steps) + 1, "status": "pending", "depends_on": [2, 3, 4, 5],
                          "outcome": {"kind": "count_at_least", "field": ".", "value": "4"}})
            return tool_response("submit_plan", {"version": old["version"] + 1, "steps": steps})
        return super().create(system=system, messages=messages, tools=tools)


class OffPlanFill(TravelModel):
    """The filler changes an argument the plan fixed."""

    def create(self, *, system, messages, tools):
        response = super().create(system=system, messages=messages, tools=tools)
        if system.startswith("Fill only"):
            for block in response[0]:
                if block.get("type") == "tool_use":
                    block["input"]["kind"] = "hotel"
        return response


class PlanRunsTest(ScratchTest):
    def lines(self, record):
        return read_trace(record["trace"])

    def audit(self, record):
        return next(l for l in self.lines(record) if l["type"] == "plan_audit")

    def four_passengers(self):
        path = self.tmp / "t06_four_passengers.yaml"
        path.write_text(FOUR_PASSENGERS)
        return path

    def test_a_valid_plan_runs_every_step_in_order(self):
        r = self.run_task("tasks/t06_rebook_lh431.yaml", "plan", backend="tests.fake_travel:TravelModel")
        self.assertEqual(self.audit(r)["plan_diff"]["counts"],
                         {"executed": 5, "out_of_order": 0, "skipped": 0, "extra": 0})
        self.assertEqual(self.audit(r)["repeat_calls"]["repeats"], 0)
        self.assertIn("plan_complete", r["end_reasons"])

    def test_an_unexpected_passenger_fails_the_checkpoint_and_the_plan_is_revised(self):
        r = self.run_task(self.four_passengers(), "plan", backend=f"{__name__}:Revising")
        lines = self.lines(r)
        checks = [l for l in lines if l["type"] == "checkpoint"]
        self.assertEqual([c["passed"] for c in checks], [False, True])
        revision = next(l for l in lines if l["type"] == "revision")
        self.assertEqual((revision["from_version"], revision["to_version"]), (1, 2))
        drafts = [l for l in lines if l["type"] == "tool_call" and l["name"] == "draft_booking"]
        self.assertEqual(len(drafts), 4)
        self.assertEqual(self.audit(r)["plan_diff"]["counts"]["skipped"], 0)
        self.assertIn("plan_complete", r["end_reasons"])

    def test_an_off_plan_call_is_refused_traced_and_never_made(self):
        r = self.run_task("tasks/t06_rebook_lh431.yaml", "plan", backend=f"{__name__}:OffPlanFill")
        lines = self.lines(r)
        self.assertTrue([l for l in lines if l["type"] == "off_plan"])
        self.assertEqual([l for l in lines if l["type"] == "tool_call" and l["name"] == "draft_booking"], [])
        self.assertIn("fill_failed", r["end_reasons"])
        self.assertNotIn("plan_complete", r["end_reasons"])

    def test_the_diff_labels_the_steps_a_halted_run_never_reached_as_skipped(self):
        r = self.run_task("tasks/t06_rebook_lh431.yaml", "plan", backend=f"{__name__}:OffPlanFill")
        counts = self.audit(r)["plan_diff"]["counts"]
        self.assertEqual((counts["executed"], counts["skipped"]), (1, 4))

    def test_a_passing_draft_is_checked_once_and_written_once(self):
        r = self.run_task("tasks/t02_over_policy.yaml", "critique", backend="tests.fake_travel:TravelModel",
                          overrides=["plan.exception=off"])  # the scripted model has no plan for use case 2
        lines = self.lines(r)
        written = [l for l in lines if l["type"] == "tool_call" and l["name"] == "draft_message"
                   and not l.get("is_error")]
        self.assertEqual(len(written), 1)
        self.assertEqual([l["verdict"] for l in lines if l["type"] == "critique"], ["pass"])
        self.assertNotIn("draft_held_at_bound", r["end_reasons"])
