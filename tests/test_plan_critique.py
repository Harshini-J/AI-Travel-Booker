"""The plan and critique measures, on made-up records and traces. No tokens."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("plan_critique", ROOT / "experiments" / "analysis" / "plan_critique.py")
pc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pc)

TOOL = lambda n, a=None: {"type": "tool_call", "name": n, "input": a or {}, "plan_step": None}
PLAN = {"version": 1, "steps": [{"id": 1}, {"id": 2}, {"id": 3}]}


def record(task, sweep, passed, ends=("plan_complete",), **extra):
    return {"run_id": f"r-{task}-{sweep}", "arm": "a", "task": task, "sweep": sweep, "started": f"2026-10-30T10:0{sweep}",
            "outcome": "completed", "passed": passed, "end_reasons": list(ends), "end_reason": ends[-1], **extra}


def write(folder, rec, lines=()):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{rec['run_id']}.json").write_text(json.dumps(rec))
    (folder / f"{rec['run_id']}.trace.jsonl").write_text("".join(json.dumps(l) + "\n" for l in lines))


class RunMeasureTest(unittest.TestCase):
    def m(self, rec, lines):
        return pc.run_measures(rec, lines)

    def test_a_run_with_no_plan_or_critique_counts_zero(self):
        m = self.m(record("t1", 1, True), [TOOL("a"), TOOL("b")])
        self.assertEqual((m["repeats"], m["planned"], m["revisions"], m["critique_rounds"], m["held"]),
                         (0, False, 0, 0, False))
        self.assertIsNone(m["steps"])

    def test_exact_repeats_are_counted_planned_or_not(self):
        m = self.m(record("t1", 1, True), [TOOL("s", {"a": 1}), TOOL("s", {"a": 1}), TOOL("s", {"a": 2}), TOOL("s", {"a": 1})])
        self.assertEqual(m["repeats"], 2)

    def test_a_false_finish_failed_its_check_but_ended_as_done(self):
        self.assertTrue(self.m(record("t1", 1, False), [])["false_finish"])
        self.assertFalse(self.m(record("t1", 1, True), [])["false_finish"])
        self.assertFalse(self.m(record("t1", 1, False, ends=("plan_rejected",)), [])["false_finish"])

    def test_plan_lines_give_rejections_revisions_steps_orphans_and_refusals(self):
        lines = [{"type": "plan_check", "valid": False, "problems": ["step 2: orphan; no later step uses it"]},
                 {"type": "plan_check", "valid": True, "problems": []},
                 {"type": "plan", "plan": PLAN}, {"type": "revision"}, {"type": "plan", "plan": {"steps": [1, 2, 3, 4]}},
                 {"type": "off_plan"}, {"type": "off_plan"}]
        m = self.m(record("t6", 1, True), lines)
        self.assertEqual((m["rejections"], m["revisions"], m["steps"], m["orphan_flags"], m["refused_calls"]),
                         (1, 1, 4, 1, 2))

    def test_end_reasons_give_the_bound_and_halts(self):
        m = self.m(record("t6", 1, False, ends=("plan_rejected",)), [])
        self.assertEqual((m["at_replan_bound"], m["halted"]), (True, True))
        self.assertTrue(self.m(record("t6", 1, False, ends=("step_error",)), [])["halted"])
        self.assertFalse(self.m(record("t6", 1, True), [])["halted"])

    def test_the_diff_labels_come_from_the_audit_line(self):
        audit = {"type": "plan_audit", "plan_diff": {"counts": {"executed": 2, "out_of_order": 0, "skipped": 1, "extra": 3}}}
        m = self.m(record("t6", 1, True), [audit])
        self.assertEqual((m["executed"], m["skipped"], m["extra"]), (2, 1, 3))

    def test_followup_does_not_erase_task_diff_or_disguise_task_halt(self):
        lines = [{"type": "operator"},
                 {"type": "end", "terminal_reason": "fill_failed"},
                 {"type": "plan_audit", "plan_diff": {"counts": {"executed": 7, "skipped": 2}}},
                 {"type": "operator"},
                 {"type": "plan_audit", "plan_diff": None},
                 {"type": "end", "terminal_reason": "workflow_complete"}]
        m = self.m(record("t2", 1, False, ends=("fill_failed", "workflow_complete")), lines)
        self.assertEqual((m["executed"], m["skipped"]), (7, 2))
        self.assertTrue(m["false_finish"])  # literal run-end measure retained
        self.assertFalse(m["task_false_finish"])

    def test_multiple_planned_turns_all_contribute(self):
        lines = [{"type": "plan_audit", "plan_diff": {"counts": {"executed": n}}} for n in (2, 3)]
        self.assertEqual(self.m(record("t6", 1, True), lines)["executed"], 5)

    def test_revision_bound_is_counted_and_missing_task_end_is_unknown(self):
        m = self.m(record("t6", 1, False, ends=("revision_bound_reached", "workflow_complete")), [])
        self.assertTrue(m["at_replan_bound"])
        self.assertTrue(m["at_revision_bound"])
        self.assertIsNone(m["task_false_finish"])
        lines = [{"type": "end", "terminal_reason": e} for e in ("fill_failed", "workflow_complete")]
        self.assertIsNone(self.m(record("t2", 1, False, ends=("fill_failed", "workflow_complete")), lines)["task_false_finish"])

    def test_critique_rounds_held_and_misses(self):
        passed_round = [{"type": "critique", "verdict": "pass"}]
        held = [{"type": "critique", "verdict": "revise"}, {"type": "critique", "verdict": "hold"}]
        self.assertEqual(self.m(record("t1", 1, True), passed_round)["critique_rounds"], 1)
        self.assertTrue(self.m(record("t1", 1, False), passed_round)["miss"])      # it passed, the run still failed
        self.assertFalse(self.m(record("t1", 1, True), passed_round)["miss"])
        m = self.m(record("t1", 1, False, ends=("draft_held_at_bound",)), held)
        self.assertEqual((m["held"], m["critique_rounds"], m["miss"]), (True, 2, False))


class ArmTest(unittest.TestCase):
    def test_an_arm_adds_up_and_leaves_out_unfinished_and_old_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "plan-on"
            write(folder, record("t6", 1, True), [{"type": "plan", "plan": PLAN}, {"type": "revision"}])
            write(folder, record("t6", 2, False, ends=("plan_rejected",)),
                  [{"type": "plan_check", "valid": False, "problems": []}, TOOL("s"), TOOL("s")])
            write(folder, record("t1", 1, False), [{"type": "critique", "verdict": "pass"}])
            write(folder, {**record("t1", 2, True), "outcome": "rate_limited"})            # unfinished: not counted
            old = {**record("t6", 1, False), "run_id": "old", "started": "2026-10-29T10:00"}
            write(folder, old)                                                              # replaced by the later run
            a = pc.analyse(folder)
            self.assertEqual((a["runs"], a["planned_runs"], a["revisions"], a["ended_at_replan_bound"]), (3, 1, 1, 1))
            self.assertEqual((a["runs_with_repeat"], a["false_finishes"], a["critique_misses"], a["rejections"]),
                             (1, 1, 1, 1))
            self.assertEqual(a["steps_per_plan"], 3)
            self.assertIn("plan-on", pc.report([a]))

    def test_a_missing_trace_counts_zero_and_an_empty_arm_does_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "x"
            folder.mkdir()
            self.assertEqual(pc.analyse(folder)["runs"], 0)
            (folder / "r.json").write_text(json.dumps(record("t1", 1, True)))
            self.assertEqual(pc.analyse(folder)["runs"], 1)
            pc.report([pc.analyse(folder)])


if __name__ == "__main__":
    unittest.main()
