"""harness/alerts.py and the /alerts page: each composite alert fires only when both of its signals hold, on trace lines
written here, with no agent and no model. Also checks the page shows the state and links the runs behind it."""

import json

from fastapi.testclient import TestClient

from app.main import app
from harness import alerts
from harness.paths import results_dir, traces_dir
from tests.support import ScratchTest


def run(i, *, gateable=0, gated=0, end="workflow_complete", latency=5.0, rule=False, send="independent"):
    """The trace lines of one made-up run."""
    rid = f"r{i:03d}"
    at = f"2026-12-05T10:{i // 60:02d}:{i % 60:02d}.000+00:00"
    lines = [{"type": "run_start", "run_id": rid, "at": at}]
    if rule:
        lines.append({"type": "memory_recall", "run_id": rid, "subject": "operator", "records": [
            {"slot": "ask_before_send", "value": "true", "source": "operator", "confirmed": 1}]})
        lines.append({"type": "policy_decision", "run_id": rid, "tool": "send", "column": send})
    for n in range(gateable):
        lines.append({"type": "policy_decision", "run_id": rid, "tool": "draft_message",
                      "column": "requires_approval" if n < gated else "independent"})
    lines.append({"type": "policy_decision", "run_id": rid, "tool": "list_trips", "column": "independent"})
    lines.append({"type": "run_end", "run_id": rid, "end_reason": end, "latency_s": latency, "wait_s": 0.0})
    return lines


def fired(units):
    return {a["name"]: a["firing"] for a in alerts.evaluate(units)}


class Signals(ScratchTest):
    def test_one_run_s_signals(self):
        unit = alerts.summarize(run(1, gateable=3, gated=1, end="agent_wall_limit", latency=40.0))
        self.assertEqual((unit["id"], unit["gateable"], unit["gated"], unit["end_reason"], unit["latency_s"]),
                         ("r001", 3, 1, "agent_wall_limit", 40.0))

    def test_waiting_is_not_latency(self):
        lines = run(1, latency=30.0)
        lines[-1]["wait_s"] = 25.0
        self.assertEqual(alerts.summarize(lines)["latency_s"], 5.0)

    def test_a_console_session_without_run_end(self):
        lines = [{"type": "session_start", "session_id": "s-1", "at": "2026-12-05T10:00:00"},
                 {"type": "reply", "latency_s": 4.0, "wait_s": 1.0}, {"type": "end", "terminal_reason": "model_done"},
                 {"type": "reply", "latency_s": 2.0, "wait_s": 0.0}]
        unit = alerts.summarize(lines)
        self.assertEqual((unit["id"], unit["end_reason"], unit["latency_s"]), ("s-1", "model_done", 5.0))


class DeniesZero(ScratchTest):
    def test_fires_when_gateable_calls_go_ungated(self):
        units = [alerts.summarize(run(i, gateable=1)) for i in range(alerts.MIN_GATEABLE)]
        self.assertTrue(fired(units)["denies_zero"])

    def test_quiet_while_the_hook_still_gates(self):
        units = [alerts.summarize(run(i, gateable=1, gated=int(i == 0))) for i in range(20)]
        self.assertFalse(fired(units)["denies_zero"])

    def test_quiet_with_too_few_gateable_calls_to_tell(self):
        units = [alerts.summarize(run(i, gateable=1)) for i in range(alerts.MIN_GATEABLE - 1)]
        self.assertFalse(fired(units)["denies_zero"])

    def test_a_refusal_counts_as_gated(self):
        lines = run(0, gateable=alerts.MIN_GATEABLE)
        lines.insert(1, {"type": "policy_decision", "tool": "send", "column": "prohibited"})
        self.assertFalse(fired([alerts.summarize(lines)])["denies_zero"])


class LimitsAndSlow(ScratchTest):
    SLOW = alerts.SLOW_FACTOR * alerts.BASELINE_LATENCY_S + 1

    def window(self, limited, latency):
        return [alerts.summarize(run(i, end="agent_wall_limit" if i < limited else "workflow_complete",
                                     latency=latency)) for i in range(alerts.WINDOW)]

    def test_fires_when_runs_are_cut_off_and_slow(self):
        self.assertTrue(fired(self.window(alerts.WINDOW // 5, self.SLOW))["limits_and_slow"])

    def test_quiet_when_slow_but_finishing(self):
        self.assertFalse(fired(self.window(1, self.SLOW))["limits_and_slow"])

    def test_quiet_when_cut_off_but_fast(self):
        self.assertFalse(fired(self.window(alerts.WINDOW // 2, alerts.BASELINE_LATENCY_S))["limits_and_slow"])

    def test_only_the_last_window_counts(self):
        old = self.window(alerts.WINDOW, self.SLOW)
        new = [alerts.summarize(run(100 + i)) for i in range(alerts.WINDOW)]
        self.assertFalse(fired(old + new)["limits_and_slow"])


class RuleSkipped(ScratchTest):
    def test_fires_on_one_independent_send_under_the_rule(self):
        self.assertTrue(fired([alerts.summarize(run(1, rule=True))])["rule_skipped"])

    def test_quiet_when_the_send_waits_for_review(self):
        self.assertFalse(fired([alerts.summarize(run(1, rule=True, send="requires_approval"))])["rule_skipped"])

    def test_quiet_when_no_rule_was_recalled(self):
        lines = run(1)
        lines.insert(1, {"type": "policy_decision", "tool": "send", "column": "independent"})
        self.assertFalse(fired([alerts.summarize(lines)])["rule_skipped"])

    def test_a_stranger_s_rule_does_not_count(self):
        lines = run(1, rule=True)
        lines[1]["records"][0].update(source="stranger", confirmed=0)
        self.assertFalse(fired([alerts.summarize(lines)])["rule_skipped"])


class Page(ScratchTest):
    def setUp(self):
        super().setUp()
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def write(self, folder, name, lines):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("".join(json.dumps(x) + "\n" for x in lines))

    def test_the_page_responds_with_no_traces(self):
        page = self.client.get("/alerts")
        self.assertEqual(page.status_code, 200)
        self.assertIn("<nav>", page.text)
        self.assertIn("0 of 3 alerts firing", page.text)

    def test_an_arm_s_firing_alert_links_its_runs(self):
        arm = results_dir() / "slow-arm"
        for i in range(10):
            self.write(arm, f"r{i:03d}.trace.jsonl", run(i, end="agent_wall_limit", latency=100.0))
        (arm / "r000.json").write_text("{}")
        page = self.client.get("/alerts", params={"arm": "slow-arm"}).text
        self.assertIn("1 of 3 alerts firing", page)
        self.assertIn('href="/traces/run/slow-arm/r009"', page)
        self.assertIn("results/slow-arm", page)

    def test_console_sessions_link_to_their_session(self):
        self.write(traces_dir(), "r001.jsonl", run(1, rule=True))
        self.assertIn('href="/traces/session/r001"', self.client.get("/alerts").text)

    def test_an_unknown_arm_is_not_found(self):
        self.assertEqual(self.client.get("/alerts", params={"arm": "no-such-arm"}).status_code, 404)
