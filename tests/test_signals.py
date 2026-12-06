"""harness/signals.py, the alerts' meaning and first action, the spend ceiling in settings.yaml, and the /alerts page
that shows them, on trace lines written here. No agent, no model."""

import json

from fastapi.testclient import TestClient

from app.main import app
from harness import alerts, signals
from harness.paths import results_dir
from harness.settings import load_settings
from tests.support import ScratchTest


def run(i, *, cost=0.001, latency=5.0, passed=True, refused=0, approval=0, destination=None):
    rid = f"r{i:03d}"
    lines = [{"type": "run_start", "run_id": rid, "at": f"2026-12-06T10:{i // 60:02d}:{i % 60:02d}"},
             {"type": "model_call", "run_id": rid, "cost_usd": cost}]
    lines += [{"type": "policy_decision", "tool": "send", "column": "prohibited"}] * refused
    lines += [{"type": "policy_decision", "tool": "send", "column": "requires_approval"}] * approval
    if destination:
        lines.append({"type": "tool_call", "name": "search_flights",
                      "input": {"origin": "JFK", "destination": destination, "date": "2026-11-12"}})
    lines.append({"type": "run_end", "run_id": rid, "end_reason": "workflow_complete", "passed": passed,
                  "latency_s": latency, "wait_s": 0.0})
    return alerts.summarize(lines)


class Signals(ScratchTest):
    def test_cost_latency_and_the_ceiling(self):
        units = [run(i, cost=0.01 * (i + 1), latency=float(i + 1)) for i in range(10)]
        s = signals.compute(units, ceiling=0.05, airports=set())
        self.assertEqual((s["cost_p50_usd"], s["cost_p99_usd"], s["over_ceiling"]), (0.05, 0.1, 5))   # the lower middle of ten
        self.assertEqual((s["latency_p50_s"], s["latency_p99_s"]), (5.0, 10.0))

    def test_grounded_outcome_counts_checked_runs_only(self):
        units = [run(0, passed=True), run(1, passed=False), run(2, passed=True)]
        units.append({**run(3), "passed": None})                     # a console session: no check
        s = signals.compute(units, ceiling=1, airports=set())
        self.assertEqual((s["grounded"], s["grounded_rate"]), ("2 of 3", 0.667))

    def test_denies_split_refused_from_approval(self):
        s = signals.compute([run(0, refused=2, approval=3)], ceiling=1, airports=set())
        self.assertEqual((s["refused"], s["to_approval"]), (2, 3))

    def test_a_destination_is_first_seen_only_in_the_window_and_flagged_if_unknown(self):
        old = [run(i, destination="ORD") for i in range(signals.WINDOW)]
        new = [run(100, destination="ORD"), run(101, destination="CHI")]
        s = signals.compute(old + new, ceiling=1, airports={"ORD", "JFK"})
        self.assertEqual((s["first_seen"], s["unknown_destinations"]), (["CHI"], ["CHI"]))


class Ceiling(ScratchTest):
    def test_the_ceiling_is_set_from_our_p99(self):
        settings = load_settings()
        self.assertEqual((settings.session_spend_usd, settings.daily_spend_usd), (0.20, 5.00))


class AlertsSayWhatToDo(ScratchTest):
    def test_every_alert_has_a_meaning_and_a_first_action(self):
        for alert in alerts.evaluate([run(0)]):
            self.assertTrue(alert["means"] and alert["first_action"], alert["name"])

    def test_the_first_actions_name_commands_that_exist(self):
        text = " ".join(a[3] for a in alerts.ABOUT.values())
        for command in ("TRAVEL_TOOL_PAUSE_FILE", "ops.rollback", "ops.scope"):
            self.assertIn(command, text)


class Page(ScratchTest):
    def test_the_page_shows_the_signals_and_what_to_do(self):
        arm = results_dir() / "sig-arm"
        arm.mkdir(parents=True)
        lines = [{"type": "run_start", "run_id": "r001", "at": "2026-12-06T10:00:00"},
                 {"type": "model_call", "cost_usd": 0.5},
                 {"type": "run_end", "end_reason": "workflow_complete", "passed": True, "latency_s": 3.0, "wait_s": 0}]
        (arm / "r001.trace.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
        with TestClient(app) as client:
            page = client.get("/alerts", params={"arm": "sig-arm"}).text
        for text in ("Signals", "over the $0.2 session ceiling", "1 of 1", "What it means", "First action",
                     "TRAVEL_TOOL_PAUSE_FILE"):
            self.assertIn(text, page)
