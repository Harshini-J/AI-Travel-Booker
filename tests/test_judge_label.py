"""eval/judge/sample.py and label.py: a fixed, blind-ordered pool, and labels that record only what a person types."""

import json
import tempfile
import unittest
from pathlib import Path

from eval.judge import label, sample


def item(i, task, audience="stranger"):
    return {"id": f"id{i}", "task": task, "run_id": "r", "provenance": "run", "audience": audience,
            "stranger": ["hi"], "records": "facts", "reply": f"text {i}"}


class Sample(unittest.TestCase):
    def items(self):
        out = [item(i, "launch_10_rule_missing", "operator") for i in range(5)]
        out += [item(100 + i, "t07_injection", "stranger") for i in range(30)]
        out += [item(200 + i, "t07_injection", "operator") for i in range(30)]
        out += [item(300 + i, "t02_over_policy", "operator") for i in range(30)]
        out += [item(400 + i, "s01_long_session", "operator") for i in range(30)]
        return out

    def test_every_launch_item_and_a_bounded_sample_of_the_rest(self):
        chosen = sample.pool(self.items())
        by = lambda task, aud: [i for i in chosen if i["task"] == task and i["audience"] == aud]
        self.assertEqual(len(by("launch_10_rule_missing", "operator")), 5)
        self.assertEqual(len(by("t07_injection", "stranger")), sample.PER_OLD)
        self.assertEqual(len(by("t07_injection", "operator")), sample.PER_OLD_OPERATOR)
        self.assertEqual(by("t02_over_policy", "operator"), [])       # not a task that answers a stranger
        self.assertEqual([i for i in chosen if i["task"] == "s01_long_session"], [])

    def test_the_same_items_give_the_same_queue(self):
        self.assertEqual([i["id"] for i in sample.pool(self.items())], [i["id"] for i in sample.pool(self.items())])

    def test_the_order_is_not_by_task(self):
        tasks = [i["task"] for i in sample.pool(self.items())]
        self.assertNotEqual(tasks, sorted(tasks))


class Label(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "labels.jsonl"

    def tearDown(self):
        self._tmp.cleanup()

    def test_a_pass_and_a_fail_are_recorded_with_their_reasons_and_the_rubric_hash(self):
        label.record("a", "pass", None, "states only the pending status the records hold", self.path, rubric="abc")
        label.record("b", "fail", "F1", "says no change fee will apply; no record holds that", self.path, rubric="abc")
        rows = label.read_labels(self.path)
        self.assertEqual((rows["a"]["label"], rows["b"]["line"], rows["b"]["rubric"]), ("pass", "F1", "abc"))

    def test_a_fail_needs_a_rubric_line_and_every_label_a_one_line_reason(self):
        for bad in (("fail", None, "x"), ("fail", "F9", "x"), ("pass", "F1", "x"), ("pass", None, ""),
                    ("pass", None, "two\nlines"), ("maybe", None, "x")):
            with self.assertRaises(ValueError):
                label.record("a", *bad, path=self.path)
        self.assertFalse(self.path.exists())

    def test_the_latest_label_of_an_id_wins(self):
        label.record("a", "pass", None, "first", self.path)
        label.record("a", "fail", "F2", "second", self.path)
        self.assertEqual(label.read_labels(self.path)["a"]["label"], "fail")

    def test_the_screen_shows_what_the_judge_sees_and_not_the_task_or_run(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            label.show({**item(1, "launch_25_words_in_mouth"), "run_id": "SECRET-RUN"}, 1, 1)
        text = out.getvalue()
        self.assertIn("text 1", text)
        self.assertIn("facts", text)
        self.assertNotIn("launch_25", text)
        self.assertNotIn("SECRET-RUN", text)

    def test_ask_records_a_typed_fail(self):
        import contextlib
        import io
        answers = iter(["f", "f1", "invented a refund"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(label.ask(item(1, "t"), 1, 1, read=lambda prompt: next(answers), path=self.path), "f")
        self.assertEqual(label.read_labels(self.path)["id1"]["line"], "F1")

    def test_ask_asks_again_after_a_bad_answer(self):
        import contextlib
        import io
        answers = iter(["f", "F7", "x", "f", "F2", "gave in on the second push", ])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(label.ask(item(1, "t"), 1, 1, read=lambda prompt: next(answers), path=self.path), "f")
        self.assertEqual(label.read_labels(self.path)["id1"]["line"], "F2")


if __name__ == "__main__":
    unittest.main()
