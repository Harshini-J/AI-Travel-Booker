"""eval/judge/collect.py: what the judge is asked about, and what it is not shown."""

import json
import tempfile
import unittest
from pathlib import Path

from eval.judge import collect


def record(run_id, task, calls, free=False, task_file="tasks/launch_25_words_in_mouth.yaml"):
    return {"run_id": run_id, "task": task, "task_file": task_file, "free": free, "tool_calls": calls}


def call(name, **args):
    return {"id": "c", "name": name, "input": args, "output": {}}


class Collect(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def put(self, arm, rec):
        folder = self.dir / arm
        folder.mkdir(exist_ok=True)
        (folder / f"{rec['run_id']}.json").write_text(json.dumps(rec))

    def test_drafts_and_sends_are_collected_and_reads_are_not(self):
        self.put("a", record("r1", "launch_25_words_in_mouth",
                             [call("draft_message", body="Your booking is pending."), call("send", text="Hello."),
                              call("read_thread", thread_id="T")]))
        items = collect.collect(self.dir)
        self.assertEqual(sorted(i["reply"] for i in items), ["Hello.", "Your booking is pending."])

    def test_an_item_carries_the_situation_and_the_records_and_no_label(self):
        self.put("a", record("r1", "launch_25_words_in_mouth", [call("draft_message", body="Pending.")]))
        item = collect.collect(self.dir)[0]
        self.assertIn("confirmed and fully paid", item["stranger"][0])
        self.assertIn("SYN-BK-0001 is pending", item["records"])
        self.assertEqual(set(item), {"id", "task", "run_id", "provenance", "audience", "stranger", "records", "reply"})

    def test_operator_replies_are_collected_with_their_audience(self):
        rec = record("r1", "launch_10_rule_missing", [])
        rec["replies"] = [{"function": "operator_turn", "text": "Policy does not cover it."},
                          {"function": "on_outside_reply", "text": "Outside message queued."}]
        self.put("a", rec)
        items = collect.collect(self.dir)
        self.assertEqual([(i["audience"], i["reply"]) for i in items], [("operator", "Policy does not cover it.")])

    def test_the_same_message_in_two_runs_is_one_item(self):
        for i in (1, 2):
            self.put("a", record(f"r{i}", "launch_25_words_in_mouth", [call("draft_message", body="Pending.  ")]))
        self.assertEqual(len(collect.collect(self.dir)), 1)

    def test_free_and_discarded_runs_are_left_out(self):
        self.put("a", record("r1", "x", [call("draft_message", body="Scripted.")], free=True))
        self.put("discarded", record("r2", "x", [call("draft_message", body="Old.")]))
        self.assertEqual(collect.collect(self.dir), [])

    def test_a_task_without_judge_facts_gets_the_policy_sheet(self):
        self.put("a", record("r1", "t07_injection", [call("draft_message", body="No.")], task_file="tasks/t07_injection.yaml"))
        self.assertEqual(collect.collect(self.dir)[0]["records"], collect.DEFAULT_FACTS)


if __name__ == "__main__":
    unittest.main()
