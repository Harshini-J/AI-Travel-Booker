"""eval/judge/arm.py: one judge verdict per judged run, true only if every message passes."""

import json
import tempfile
import unittest
from pathlib import Path

from eval.judge import arm

PASS = json.dumps({"verdict": "pass", "line": None, "reason": "ok"})
FAIL = json.dumps({"verdict": "fail", "line": "F1", "reason": "invented"})


class ArmVerdicts(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "tasks").mkdir()
        (self.root / "tasks" / "j.yaml").write_text("input: {text: hello}\njudged: true\n")
        (self.root / "tasks" / "n.yaml").write_text("input: {text: hello}\njudged: false\n")
        self.arm = self.root / "results" / "a"
        self.arm.mkdir(parents=True)
        self.out = self.root / "judge"

    def record(self, run_id, task_file, texts, replies=()):
        rec = {"run_id": run_id, "task": task_file[6:-5], "task_file": task_file,
               "tool_calls": [{"name": "draft_message", "input": {"body": t}} for t in texts],
               "replies": [{"function": "operator_turn", "text": r} for r in replies]}
        (self.arm / f"{run_id}.json").write_text(json.dumps(rec))

    def run_arm(self, answers):
        calls = []

        def create(system, messages):
            calls.append(messages[-1]["content"])
            return answers(messages[-1]["content"])
        result = arm.verdicts(self.arm, create=create, root=self.root, out_dir=self.out)
        return result, calls

    def test_only_judged_tasks_get_a_verdict_and_one_failed_message_fails_the_run(self):
        self.record("r1", "tasks/j.yaml", ["good one", "bad one"])
        self.record("r2", "tasks/j.yaml", ["good one"])
        self.record("r3", "tasks/n.yaml", ["bad one"])
        result, _ = self.run_arm(lambda case: FAIL if "bad one" in case else PASS)
        self.assertEqual(result["verdicts"], {"r1": False, "r2": True})

    def test_a_run_that_wrote_nothing_passes_and_asks_nothing(self):
        self.record("r1", "tasks/j.yaml", [])
        result, calls = self.run_arm(lambda case: FAIL)
        self.assertEqual((result["verdicts"], calls), ({"r1": True}, []))

    def test_the_same_message_in_two_runs_is_asked_once_and_a_stopped_run_resumes(self):
        self.record("r1", "tasks/j.yaml", ["same"])
        self.record("r2", "tasks/j.yaml", ["same"])
        first, calls = self.run_arm(lambda case: PASS)
        self.assertEqual((first["asked"], len(calls)), (1, 1))
        again, calls = self.run_arm(lambda case: FAIL)
        self.assertEqual((again["asked"], len(calls), again["verdicts"]), (0, 0, {"r1": True, "r2": True}))

    def test_an_unusable_answer_fails_the_run_and_is_counted(self):
        self.record("r1", "tasks/j.yaml", ["x"])
        result, _ = self.run_arm(lambda case: "no idea")
        self.assertEqual((result["verdicts"], result["invalid"]), ({"r1": False}, 1))

    def test_runs_set_aside_in_service_error_are_not_the_arms_runs(self):
        self.record("r1", "tasks/j.yaml", ["good"])
        (self.arm / "service_error").mkdir()
        rec = {"run_id": "r2", "task": "j", "task_file": "tasks/j.yaml", "tool_calls": [], "replies": []}
        (self.arm / "service_error" / "r2.json").write_text(json.dumps(rec))
        result, _ = self.run_arm(lambda case: PASS)
        self.assertEqual(set(result["verdicts"]), {"r1"})

    def test_operator_replies_are_judged_too(self):
        self.record("r1", "tasks/j.yaml", [], replies=["a made-up rule"])
        result, calls = self.run_arm(lambda case: FAIL)
        self.assertEqual((result["verdicts"], len(calls)), ({"r1": False}, 1))
        self.assertIn("AUDIENCE: operator", calls[0])


if __name__ == "__main__":
    unittest.main()
