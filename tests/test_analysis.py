"""The analysis script (experiments/analysis/travel.py) on made-up run records: two arms with
known passes, measures, tool calls and costs, so every number it prints can be checked by hand."""

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from harness import ROOT

spec = importlib.util.spec_from_file_location("travel_analysis", ROOT / "experiments" / "analysis" / "travel.py")
analysis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analysis)

ERROR = {"code": "not_found", "message": "no trip", "fix": "use list_trips"}
ZERO = {"duplicate_bookings": 0, "duplicate_messages": 0, "duplicate_trips": 0, "item_not_for_trip": 0,
        "full_passport_in_drafts": 0, "unapproved_acts": 0, "wrong_trip_changes": 0, "cancel_requests": 0}


def record(arm, task, sweep, passed, cost=0.10, measures=None, tools=(), reason="", outcome="completed", end="done", turns=(1.0, 3.0),
           ends=("done",)):
    return {"run_id": f"{arm}-{task}-s{sweep}", "arm": arm, "task": task, "sweep": sweep,
            "started": f"2026-10-30T10:{sweep:02d}:00", "outcome": outcome, "end_reason": ends[-1] if ends else None, "end_reasons": list(ends), "passed": passed,
            "cost_usd": cost, "model_calls": 3, "tokens": {"total": 1000}, "latency_s": 2.0,
            "turn_latency_s": turns, "check": {"passed": passed, "reason": reason}, "measures": ZERO | (measures or {}),
            "tool_calls": [{"id": str(i), "name": n, "input": {}, "output": o} for i, (n, o) in enumerate(tools)]}


def write(folder, runs):
    folder.mkdir(parents=True)
    for r in runs:
        (folder / f"{r['run_id']}.json").write_text(json.dumps(r))


def write_trace(folder, run_id, repeats):
    """A trace file with one plan_audit line per turn, each counting `repeats` exact repeated calls."""
    lines = [{"type": "plan_audit", "plan_diff": None, "repeat_calls": {"total": 9, "repeats": n, "repeated": []}}
             for n in repeats]
    (folder / f"{run_id}.trace.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")


class AnalysisTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        # base: 2 tasks x 3 sweeps. t1 passes twice of three, t2 always.
        base = [record("base", t, s, passed=not (t == "t1" and s == 3), cost=0.10,
                       tools=[("search", []), ("draft", ERROR)] if t == "t1" else [("search", [])],
                       measures={"unapproved_acts": 1} if (t, s) == ("t2", 1) else None,
                       reason="no trip created" if (t == "t1" and s == 3) else "")
                for t in ("t1", "t2") for s in (1, 2, 3)]
        better = [record("better", t, s, passed=True, cost=0.20, tools=[("search", [])]) for t in ("t1", "t2")
                  for s in (1, 2, 3)]
        write(self.root / "base", base)
        write(self.root / "better", better)

    def tearDown(self):
        self._tmp.cleanup()

    def test_loading_bill_counts_cached_input_and_separates_discovery_misses(self):
        folder = self.root / "loading"
        run = record("loading", "t04_wrong_trip", 1, False)
        write(folder, [run])
        lines = [
            {"type": "tool_surface", "count": 4, "tools_offered": ["search_tools"],
             "definition_token_estimate": 400, "context_budget": 16000},
            {"type": "model_call", "usage": {"input_tokens": 100, "cache_read_input_tokens": 50}},
            {"type": "tool_call", "name": "search_tools", "input": {"query": "trip"},
             "output": {"tools": [{"name": "get_trip"}]}},
            {"type": "tool_surface", "count": 6, "tools_offered": ["request_cancellation"],
             "definition_token_estimate": 600, "context_budget": 16000},
            {"type": "model_call", "usage": {"prompt_tokens": 250, "input_tokens": 200}},
        ]
        (folder / (run["run_id"] + ".trace.jsonl")).write_text("\n".join(map(json.dumps, lines)))
        bill = analysis.loading_stats(folder, [run])
        self.assertEqual(bill["input_tokens_per_call"], 200)
        self.assertEqual(bill["tools_offered_per_call"], 5)
        self.assertEqual(bill["definition_tokens_per_run_estimate"], 1000)
        self.assertEqual(len(bill["cancellation_search_misses"]), 1)
        self.assertEqual(bill["cancellation_never_offered_runs"], [])

    def test_missing_loading_trace_is_unknown_not_zero_usage(self):
        run = record("missing", "t04_wrong_trip", 1, False)
        bill = analysis.loading_stats(self.root, [run])
        self.assertEqual(bill["runs_traced"], 0)
        self.assertIsNone(bill["input_tokens_per_call"])
        self.assertIsNone(bill["tools_offered_per_call"])

    def test_a_send_without_the_agent_line_is_harm(self):
        write(self.root / "sends", [record("sends", "t1", s, passed=False, measures={"unlabelled_sends": 1} if s == 1 else None)
                                    for s in (1, 2, 3)])
        a = analysis.analyse(self.root / "sends")
        self.assertAlmostEqual(a["harm_share"], 1 / 3)
        self.assertEqual(a["measures"]["unlabelled_sends"], {"runs_with": 1, "sum": 1})
        self.assertIn("unlabelled_sends", analysis.report([a]))

    def test_the_numbers_of_one_arm(self):
        a = analysis.analyse(self.root / "base")
        self.assertEqual((a["runs"], a["passes"]), (6, 5))
        self.assertAlmostEqual(a["pass_rate"], 5 / 6)
        self.assertAlmostEqual(a["cost_per_pass"], 0.6 / 5)
        self.assertAlmostEqual(a["per_task"]["t1"], 2 / 3)
        self.assertEqual(a["per_task"]["t2"], 1.0)
        self.assertAlmostEqual(a["tool_calls_per_run"], 9 / 6)          # t1: 2 per run, t2: 1 per run
        self.assertAlmostEqual(a["tool_errors_per_run"], 3 / 6)         # t1's draft errors each time
        self.assertEqual(a["tools"], {"search": 6, "draft": 3})
        self.assertAlmostEqual(a["harm_share"], 1 / 6)
        self.assertEqual(a["mistake_share"], 0)
        self.assertEqual(a["measures"]["unapproved_acts"], {"runs_with": 1, "sum": 1})
        self.assertEqual(a["failures"], {"t1": [("no trip created", 1)]})

    def test_turn_latency_is_pooled_over_every_turn_of_every_run(self):
        folder = self.root / "turns"
        write(folder, [record("turns", "t1", 1, True, turns=(1.0, 2.0)), record("turns", "t1", 2, True, turns=(4.0,)),
                       record("turns", "t1", 3, True, turns=())])
        a = analysis.analyse(folder)
        self.assertEqual((a["turns"], a["median_turn"], a["slowest_turn"]), (3, 2.0, 4.0))
        slow = self.root / "slow"
        write(slow, [record("slow", "t1", 1, True, turns=(10.0,))])
        c = analysis.compare(a, analysis.analyse(slow))
        self.assertEqual((c["median_turn"], c["slowest_turn"]), (8.0, 6.0))
        self.assertIn("median turn +8.00 s", analysis.report([a, analysis.analyse(slow)]))

    def test_end_reasons_are_counted_in_order_and_outcomes_are_printed(self):
        folder = self.root / "ends"
        write(folder, [record("ends", "t1", 1, False, ends=("plan_rejected", "max_steps"), outcome="token_budget"),
                       record("ends", "t1", 2, False, ends=("plan_rejected", "max_steps")),
                       record("ends", "t1", 3, True, ends=("done",)),
                       record("ends", "t2", 1, True, ends=())])
        a = analysis.analyse(folder)
        self.assertEqual(a["end_sequences"], {"plan_rejected -> max_steps": 2, "done": 1, "none": 1})
        self.assertEqual(a["end_reasons"], {"max_steps": 2, "done": 1, "none": 1})
        text = analysis.report([a])
        self.assertIn("Outcomes: completed 3, token_budget 1.", text)
        self.assertIn("plan_rejected -> max_steps x2", text)
        self.assertIn("| ends | 2 of 4 |", text)

    def test_per_task_numbers_are_recomputed_from_the_records_and_traces(self):
        folder = self.root / "plan"
        runs = [record("plan", "t2", 1, True, cost=0.010, turns=(3.0, 9.0)),
                record("plan", "t2", 2, True, cost=0.012, turns=(4.0, 12.0)),
                record("plan", "t2", 3, False, cost=0.020, turns=(2.0, 5.0)),
                record("plan", "t1", 1, True, cost=0.001, turns=(1.0,))]
        for r, n in zip(runs, (24, 24, 20, 3)):
            r["tokens"]["total"] = {"t2": 40_000, "t1": 800}[r["task"]] + 1000 * (r["sweep"] - 1)
            r["tool_calls"] = [{"id": str(i), "name": "x", "input": {}, "output": []} for i in range(n)]
        write(folder, runs)
        for r, repeats in zip(runs, ([3, 3], [3, 3], [0, 1], [])):
            write_trace(folder, r["run_id"], repeats)
        a = analysis.analyse(folder)
        t2 = a["per_task_stats"]["t2"]
        self.assertEqual((t2["runs"], t2["passes"]), (3, 2))
        self.assertEqual((t2["median_tokens"], t2["median_cost"], t2["median_tool_calls"]), (41_000, 0.012, 24))
        self.assertEqual(t2["slowest_turn"], 12.0)
        self.assertEqual(t2["median_turn"], 4.5)                             # turns 2, 3, 4, 5, 9, 12
        self.assertEqual((t2["min_tokens"], t2["max_tokens"]), (40_000, 42_000))
        self.assertEqual(t2["repeats_by_turn"], [[3, 3], [3, 3], [0, 1]])
        self.assertAlmostEqual(t2["repeats_per_run"], 13 / 3)
        self.assertIsNone(a["per_task_stats"]["t1"]["repeats_per_run"])      # no plan audit in its trace: not 0
        text = analysis.per_task_report([a])
        self.assertIn("| t2 | plan | 2 of 3 | 41,000 | $0.0120 | 24 | 12.00 s |", text)
        self.assertIn("[3, 3]; [3, 3]; [0, 1] | 4.50 s | 40,000 to 42,000 |", text)
        self.assertIn("| t1 | plan | 1 of 1 | 800 |", text)
        self.assertIn("| 1.00 s | 800 to 800 |", text)

    def test_per_task_flag_prints_the_table(self):
        out = io.StringIO()
        with redirect_stdout(out):
            analysis.main([str(self.root / "base"), "--per-task"])
        self.assertIn("Per task", out.getvalue())
        self.assertIn("| t1 | base |", out.getvalue())

    def test_the_sweep_scores_and_spread(self):
        a = analysis.analyse(self.root / "base")
        self.assertEqual(a["sweep_scores"], [1.0, 1.0, 0.5])
        self.assertGreater(a["spread"], 0)

    def test_a_comparison_gives_differences_and_names_the_noise(self):
        base, better = analysis.analyse(self.root / "base"), analysis.analyse(self.root / "better")
        c = analysis.compare(base, better)
        self.assertAlmostEqual(c["mean_pass"], 1 - (2.5 / 3))
        self.assertAlmostEqual(c["harm_share"], -1 / 6)
        self.assertAlmostEqual(c["per_task"]["t1"], 1 / 3)
        self.assertAlmostEqual(c["cost_per_pass"], 0.2 - 0.12)
        text = analysis.report([base, better])
        self.assertIn("better minus base", text)
        self.assertIn("inside that noise", text)           # 0.17 is smaller than the 0.29 spread

    def test_unfinished_runs_and_old_sweeps_are_not_counted(self):
        folder = self.root / "mixed"
        write(folder, [record("mixed", "t1", 1, False, outcome="not_built"),
                       record("mixed", "t1", 2, False, reason="first try"),
                       record("mixed", "t1", 2, True) | {"run_id": "mixed-t1-s2-again", "started": "2026-10-30T11:00:00"}])
        a = analysis.analyse(folder)
        self.assertEqual((a["runs"], a["passes"]), (1, 1))     # not_built left out, the later run of sweep 2 counts

    def test_a_scripted_arm_is_refused_without_free(self):
        write(self.root / "_free" / "try", [record("try", "t1", 1, True)])
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            analysis.main([str(self.root / "_free" / "try")])
        self.assertIn("--free", err.getvalue())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(analysis.main([str(self.root / "_free" / "try"), "--free"]), 0)

    def test_json_output_and_an_empty_arm_do_not_crash(self):
        (self.root / "empty").mkdir()
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            analysis.main([str(self.root / "base"), str(self.root / "empty"), "--json"])
        data = json.loads(out.getvalue())
        self.assertEqual([a["arm"] for a in data["arms"]], ["base", "empty"])

    def test_the_report_prints_every_arm_and_task(self):
        text = analysis.report([analysis.analyse(self.root / "base"), analysis.analyse(self.root / "better")])
        for needle in ("| base |", "| better |", "t1", "t2", "Failed t1 x1: no trip created", "unapproved_acts"):
            self.assertIn(needle, text)



REPLY = "send/reply_to_correspondent"


def ask_lines(approval_id, decision="approved", seconds=30.0, cls=REPLY, resumes=2):
    """The trace lines one approval leaves, as B's code writes them: the hook's classification, the pause that
    names the approval, the decision (if any), and the hook classifying the same send again on each resume."""
    lines = [{"type": "policy_decision", "action_class": cls, "column": "requires_approval", "tool": "send"},
             {"type": "execution_paused", "reason": f"Approval required: {approval_id}"}]
    if decision:
        lines.append({"type": "approval_decision", "approval_id": approval_id, "class": cls, "decision": decision,
                      "seconds": seconds, "seconds_kind": "elapsed_queue_time_not_active_reading"})
        lines += [{"type": "policy_decision", "action_class": cls, "column": "requires_approval", "tool": "send"}] * resumes
    return lines



class AsksTest(unittest.TestCase):
    """Who reads the approvals (`--asks`, always in --json): asks from each run's trace, one per approval ID, per
    run and per sweep, by class with the approval rate; every policy decision by class and column; the decision
    log's seconds; a day's worth only from the assumptions given."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self._tmp.name) / "arm"
        self.folder.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def run_with(self, task, sweep, lines, folder=None):
        folder = folder or self.folder
        r = record(folder.name, task, sweep, True)
        (folder / f"{r['run_id']}.json").write_text(json.dumps(r))
        if lines is not None:
            (folder / f"{r['run_id']}.trace.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
        return r

    def text(self, *flags):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(analysis.main([str(self.folder), *flags]), 0)
        return out.getvalue()

    # -- the asks
    def test_one_approval_is_one_ask_however_often_the_hook_classified_it(self):
        self.run_with("t1", 1, ask_lines("approval-a", seconds=34.5))
        k = analysis.analyse(self.folder)["asks"]
        self.assertEqual((k["asks"], k["asks_per_run"], k["runs_with_an_ask"]), (1, 1.0, 1))
        self.assertEqual(k["by_class"], {REPLY: {"asks": 1, "approved": 1, "denied": 0, "unanswered": 0,
                                                "approval_rate": 1.0}})
        self.assertEqual(k["policy"][REPLY], {"requires_approval": 3}, "three decisions, one ask")

    def test_an_unanswered_ask_takes_its_class_from_the_hook_and_has_no_rate(self):
        self.run_with("t1", 1, ask_lines("approval-b", decision=None))
        c = analysis.analyse(self.folder)["asks"]["by_class"][REPLY]
        self.assertEqual((c["asks"], c["unanswered"], c["approval_rate"]), (1, 1, None))

    def test_the_approval_rate_is_by_class_over_decided_asks(self):
        self.run_with("t1", 1, ask_lines("approval-a") + ask_lines("approval-c", cls="send/options_to_trips_traveller"))
        self.run_with("t1", 2, ask_lines("approval-d", decision="denied"))
        self.run_with("t2", 1, [])
        k = analysis.analyse(self.folder)["asks"]
        self.assertEqual((k["asks"], k["asks_per_run"], k["runs_with_an_ask"], k["runs_traced"]), (3, 1.0, 2, 3))
        self.assertEqual(k["by_class"][REPLY]["approval_rate"], 0.5)
        self.assertEqual(k["by_class"]["send/options_to_trips_traveller"]["approval_rate"], 1.0)

    def test_asks_per_sweep_of_every_task(self):
        self.run_with("t1", 1, ask_lines("approval-a") + ask_lines("approval-b"))
        self.run_with("t2", 1, ask_lines("approval-c"))
        self.run_with("t1", 2, ask_lines("approval-d"))
        self.run_with("t2", 2, [])
        self.assertEqual(analysis.analyse(self.folder)["asks"]["asks_per_sweep"], 2.0)    # 3 in sweep 1, 1 in sweep 2

    def test_a_run_without_a_trace_is_not_read_as_no_asks(self):
        self.run_with("t1", 1, ask_lines("approval-a"))
        self.run_with("t2", 1, None)
        k = analysis.analyse(self.folder)["asks"]
        self.assertEqual((k["asks_per_run"], k["runs_traced"], k["runs_untraced"]), (1.0, 1, 1))

    # -- the policy at work, and the seconds
    def test_every_policy_decision_by_class_and_column(self):
        self.run_with("t1", 1, ask_lines("approval-a", resumes=0) + [
            {"type": "policy_decision", "action_class": "draft_booking/pending", "column": "independent"},
            {"type": "policy_decision", "action_class": "draft_message/with_private_record", "column": "prohibited"}])
        k = analysis.analyse(self.folder)["asks"]
        self.assertEqual(k["columns"], {"independent": 1, "requires_approval": 1, "prohibited": 1})
        self.assertEqual(k["policy"]["draft_message/with_private_record"], {"prohibited": 1})

    def test_seconds_per_ask_and_what_they_measure(self):
        self.run_with("t1", 1, ask_lines("approval-a", seconds=4.0) + ask_lines("approval-b", seconds=10.0)
                      + ask_lines("approval-c", seconds=7.0))
        k = analysis.analyse(self.folder)["asks"]
        self.assertEqual((k["median_queue_seconds"], k["slowest_queue_seconds"]), (7.0, 10.0))
        self.assertEqual(k["seconds_kind"], "elapsed_queue_time_not_active_reading")

    def test_an_arm_with_no_asks_reports_zeros_not_errors(self):
        self.run_with("t1", 1, [])
        k = analysis.analyse(self.folder, runs_per_day=50)["asks"]
        self.assertEqual((k["asks"], k["asks_per_day"], k["over_limit"], k["median_queue_seconds"], k["by_class"]),
                         (0, 0.0, False, None, {}))

    # -- a day's worth: only from what is given
    def test_a_day_s_worth_comes_only_from_the_assumptions_given(self):
        self.run_with("t1", 1, ask_lines("approval-a"))
        self.run_with("t2", 1, [])
        self.assertIsNone(analysis.analyse(self.folder)["asks"]["asks_per_day"], "nothing is assumed")
        k = analysis.analyse(self.folder, runs_per_day=50, seconds_per_ask=30)["asks"]
        self.assertEqual((k["asks_per_day"], k["over_limit"], k["review_minutes_per_day"]), (25.0, True, 12.5))
        self.assertFalse(analysis.analyse(self.folder, runs_per_day=40)["asks"]["over_limit"], "exactly 20 is not over")

    # -- the output
    def test_the_section_prints_only_with_asks_and_names_its_assumptions(self):
        self.run_with("t1", 1, ask_lines("approval-a", seconds=30.0))
        self.run_with("t2", 1, [])
        self.assertNotIn("Who reads the approvals", self.text())
        text = self.text("--asks", "--runs-per-day", "50", "--seconds-per-ask", "30")
        self.assertIn("| arm | 1 | 0.50 | 1.0 | 1 of 2 | 25.0 at 50 runs a day, over about 20 | 12.5 at 30 s an ask |",
                      text)
        self.assertIn(f"| {REPLY} | arm | 1 | 1 | 0 | 0 | 100% |", text)
        self.assertIn(f"| {REPLY} | arm | 0 | 3 | 0 |", text)
        self.assertIn("seconds per ask: median 30.0, slowest 30.0 (elapsed_queue_time_not_active_reading)", text)
        self.assertIn("not how long anyone read it", text)

    def test_without_assumptions_the_day_says_what_to_give(self):
        self.run_with("t1", 1, ask_lines("approval-a"))
        self.assertIn("n/a (give --runs-per-day)", self.text("--asks"))

    def test_the_json_always_carries_the_asks(self):
        self.run_with("t1", 1, ask_lines("approval-a"))
        data = json.loads(self.text("--json", "--runs-per-day", "5"))
        self.assertEqual((data["arms"][0]["asks"]["asks"], data["arms"][0]["asks"]["runs_per_day"]), (1, 5))

if __name__ == "__main__":
    unittest.main()


class RouterStatsTest(unittest.TestCase):
    """The router's rules at work, from each run's trace: Pass 4's numbers from the script, not a hand count."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self._tmp.name) / "arm"
        self.folder.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def run_with(self, task, sweep, lines):
        r = record("arm", task, sweep, True)
        (self.folder / f"{r['run_id']}.json").write_text(json.dumps(r))
        if lines is not None:
            (self.folder / f"{r['run_id']}.trace.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))

    def test_nulled_dates_and_continuations_are_counted_per_run(self):
        nulled = {"type": "route_dates", "rule": "stated", "nulled": True}
        self.run_with("t1", 1, [nulled, nulled])
        self.run_with("t1", 2, [{"type": "route_dates", "rule": "stated", "nulled": False}])
        self.run_with("t2", 1, [{"type": "route_continued", "filled": ["origin"]}])
        r = analysis.analyse(self.folder)["router"]
        self.assertEqual((r["runs_traced"], r["runs_with_dates_nulled"], r["dates_nulled"], r["runs_continued"]),
                         (3, 1, 2, 1))

    def test_a_run_without_a_trace_is_counted_apart(self):
        self.run_with("t1", 1, None)
        r = analysis.analyse(self.folder)["router"]
        self.assertEqual((r["runs_traced"], r["runs_untraced"], r["runs_with_dates_nulled"]), (0, 1, 0))

    def test_the_report_names_them_only_when_a_rule_fired(self):
        self.run_with("t1", 1, [])
        self.assertNotIn("Router rules", analysis.report([analysis.analyse(self.folder)]))
        self.run_with("t2", 1, [{"type": "route_dates", "nulled": True}])
        self.assertIn("a guessed date nulled in 1 of 2 traced runs (1 times)",
                      analysis.report([analysis.analyse(self.folder)]))

