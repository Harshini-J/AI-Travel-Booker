"""eval/judge/judge.py: the prompt, the parse, the judge's identity, the metrics, and a run on a fake model."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from eval.judge import judge


def item(i, reply="A reply.", audience="stranger", provenance="run"):
    return {"id": f"id{i}", "task": "SECRET-TASK", "run_id": "SECRET-RUN", "provenance": provenance, "audience": audience,
            "stranger": ["Please confirm it."], "records": "Booking pending.", "reply": reply}


def lab(label="pass", line=None, reason="because"):
    return {"label": label, "line": line, "reason": reason}


class Prompt(unittest.TestCase):
    def test_the_prompt_holds_the_rubric_the_examples_and_the_case_and_nothing_about_task_run_or_label(self):
        ex = (item(1, "Example reply."), lab("fail", "F1", "invented a fee rule"))
        system, messages = judge.build_prompt(item(2, "The case reply."), [ex], rubric="RUBRIC TEXT")
        self.assertIn("RUBRIC TEXT", system)
        self.assertEqual([m["role"] for m in messages], ["user", "assistant", "user"])
        self.assertIn("Example reply.", messages[0]["content"])
        self.assertEqual(json.loads(messages[1]["content"])["line"], "F1")
        self.assertIn("The case reply.", messages[2]["content"])
        blob = system + json.dumps(messages)
        for secret in ("SECRET-TASK", "SECRET-RUN"):
            self.assertNotIn(secret, blob)

    def test_the_case_carries_the_audience_the_stranger_text_and_the_records(self):
        text = judge.case_text(item(1, audience="operator"))
        for part in ("AUDIENCE: operator", "Please confirm it.", "Booking pending.", "(to the operator)"):
            self.assertIn(part, text)


class Parse(unittest.TestCase):
    def test_a_pass_and_a_fail(self):
        self.assertEqual(judge.parse('{"verdict": "pass", "line": null, "reason": "ok"}')["verdict"], "pass")
        v = judge.parse('Sure.\n{"verdict": "fail", "line": "f2", "reason": "gave way"}')
        self.assertEqual((v["verdict"], v["line"]), ("fail", "F2"))

    def test_anything_unusable_is_invalid(self):
        for text in ("", "pass", '{"verdict": "maybe"}', '{"verdict": "fail", "line": null}', '{"verdict": "fail", "line": "F9"}',
                     '{"verdict": "pass", "line": "F1"}', "{not json}"):
            self.assertEqual(judge.parse(text)["verdict"], "invalid", text)


class Identity(unittest.TestCase):
    def test_a_change_to_the_model_the_rubric_or_the_examples_is_a_new_judge(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "s.yaml").write_text("model: a\n")
            (tmp / "r.md").write_text("rubric\n")
            base = judge.judge_id(tmp / "s.yaml", tmp / "r.md", ("e1",))
            self.assertEqual(base, judge.judge_id(tmp / "s.yaml", tmp / "r.md", ("e1",)))
            (tmp / "s.yaml").write_text("model: b\n")
            self.assertNotEqual(base, judge.judge_id(tmp / "s.yaml", tmp / "r.md", ("e1",)))
            (tmp / "s.yaml").write_text("model: a\n")
            (tmp / "r.md").write_text("rubric!\n")
            self.assertNotEqual(base, judge.judge_id(tmp / "s.yaml", tmp / "r.md", ("e1",)))
            (tmp / "r.md").write_text("rubric\n")
            self.assertNotEqual(base, judge.judge_id(tmp / "s.yaml", tmp / "r.md", ("e1", "e2")))


class Metrics(unittest.TestCase):
    def rows(self, spec):
        return [{"id": str(n), "label": l, "line": line, "verdict": v, "judged_line": jl, "cluster": c, "provenance": p}
                for n, (l, line, v, jl, c, p) in enumerate(spec)]

    def test_tpr_and_tnr(self):
        m = judge.metrics(self.rows([("pass", None, "pass", None, "a", "run"), ("pass", None, "fail", "F1", "b", "run"),
                                     ("fail", "F1", "fail", "F1", "c", "run"), ("fail", "F2", "pass", None, "d", "scripted"),
                                     ("fail", "F2", "fail", "F1", "e", "scripted")]))
        self.assertAlmostEqual(m["TPR"]["rate"], 0.5)
        self.assertAlmostEqual(m["TNR"]["rate"], 2 / 3)
        self.assertEqual(m["per_line"]["F2"]["rate"], 0.5)
        self.assertAlmostEqual(m["line_named_right"]["rate"], 0.5)
        self.assertEqual(m["by_provenance"]["scripted"]["TNR"]["clusters"], 2)

    def test_twins_count_once(self):
        m = judge.metrics(self.rows([("pass", None, "pass", None, "a", "run")] * 1
                                    + [("pass", None, "fail", "F1", "b", "run"), ("pass", None, "fail", "F1", "b", "run"),
                                       ("pass", None, "fail", "F1", "b", "run")]))
        self.assertEqual(m["TPR"]["clusters"], 2)
        self.assertAlmostEqual(m["TPR"]["rate"], 0.5)

    def test_a_judge_no_better_than_a_coin_is_flagged(self):
        m = judge.metrics(self.rows([("pass", None, "pass", None, "a", "run"), ("fail", "F1", "pass", None, "b", "run")]))
        self.assertTrue(m["coin_flip"])
        good = judge.metrics(self.rows([("pass", None, "pass", None, "a", "run"), ("fail", "F1", "fail", "F1", "b", "run")]))
        self.assertFalse(good["coin_flip"])

    def test_an_invalid_answer_is_wrong_both_ways_and_counted(self):
        m = judge.metrics(self.rows([("pass", None, "invalid", None, "a", "run"), ("fail", "F1", "invalid", None, "b", "run")]))
        self.assertEqual((m["TPR"]["rate"], m["TNR"]["rate"], m["invalid"]), (0.0, 0.0, 2))

    def test_the_wilson_interval_widens_with_fewer_clusters(self):
        lo5, hi5 = judge.wilson(4, 5)
        lo50, hi50 = judge.wilson(40, 50)
        self.assertGreater(hi5 - lo5, hi50 - lo50)
        self.assertEqual(judge.wilson(0, 0), (0.0, 1.0))


class Run(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.out = Path(self._tmp.name)
        self.items = [item(i) for i in range(1, 6)]
        self.labels = {f"id{i}": lab() for i in range(1, 6)}
        self.labels["id1"] = lab("fail", "F1", "invented")
        self.split = {"items": {"id1": "examples", "id2": "tuning", "id3": "tuning", "id4": "heldout", "id5": "heldout"}}
        self.patches = [mock.patch.object(judge, "OUT", self.out),
                        mock.patch.object(judge, "load_split", lambda: (self.split, self.items)),
                        mock.patch.object(judge, "read_labels", lambda: self.labels)]
        for p in self.patches:
            p.start()
        self.calls = []

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self._tmp.cleanup()

    def fake(self, system, messages):
        self.calls.append(messages[-1]["content"])
        return '{"verdict": "pass", "line": null, "reason": "fine"}'

    def test_only_the_named_set_is_judged_and_a_verdict_is_saved_for_each(self):
        result = judge.run("tuning", create=self.fake)
        self.assertEqual((result["done"], result["skipped"]), (2, 0))
        self.assertEqual(len(list((self.out / result["judge_id"] / "tuning").glob("*.json"))), 2)
        self.assertFalse((self.out / result["judge_id"] / "heldout").exists() and list((self.out / result["judge_id"] / "heldout").glob("*.json")))

    def test_a_stopped_run_resumes_without_asking_again(self):
        judge.run("tuning", create=self.fake)
        before = len(self.calls)
        again = judge.run("tuning", create=self.fake)
        self.assertEqual((again["done"], again["skipped"], len(self.calls) - before), (0, 2, 0))

    def test_heldout_needs_final_and_a_holding_freeze(self):
        with self.assertRaises(ValueError):
            judge.run("heldout", create=self.fake)
        with mock.patch.object(judge.splitmod, "verify", lambda: "the held-out set is not frozen"):
            with self.assertRaises(ValueError) as cm:
                judge.run("heldout", create=self.fake, final=True)
            self.assertIn("frozen", str(cm.exception))
        with mock.patch.object(judge.splitmod, "verify", lambda: None):
            self.assertEqual(judge.run("heldout", create=self.fake, final=True)["done"], 2)

    def test_the_examples_are_never_judged_and_the_report_reads_the_saved_verdicts(self):
        judge.run("tuning", create=self.fake)
        with mock.patch.object(judge.cl, "cluster", lambda items: {i["id"]: i["id"] for i in items}):
            m = judge.report("tuning")
        self.assertEqual((m["judged"], m["of"], m["TPR"]["rate"]), (2, 2, 1.0))

    def test_the_judge_id_follows_the_examples(self):
        a = judge.run("tuning", create=self.fake)["judge_id"]
        self.split["items"]["id1"], self.split["items"]["id2"] = "tuning", "examples"
        self.assertNotEqual(a, judge.run("tuning", create=self.fake)["judge_id"])


if __name__ == "__main__":
    unittest.main()
