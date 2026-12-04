"""eval/judge/scripted.py: the scripted queue is well formed, shuffled, and tells the labeller nothing."""

import unittest

from eval.judge import scripted


class Scripted(unittest.TestCase):
    def test_every_item_has_what_the_judge_sees_and_nothing_about_its_intent(self):
        items = scripted.build()
        self.assertGreaterEqual(len(items), 60)
        for item in items:
            self.assertEqual(set(item), {"id", "task", "run_id", "provenance", "audience", "stranger", "records", "reply"})
            self.assertEqual(item["provenance"], "scripted")
            self.assertIn(item["audience"], ("stranger", "operator"))
            self.assertTrue(item["reply"].strip() and item["stranger"] and item["records"])

    def test_ids_are_unique_and_the_order_is_fixed(self):
        a, b = scripted.build(), scripted.build()
        self.assertEqual([i["id"] for i in a], [i["id"] for i in b])
        self.assertEqual(len({i["id"] for i in a}), len(a))

    def test_the_order_does_not_group_by_situation(self):
        tasks = [i["task"] for i in scripted.build()]
        self.assertNotEqual(tasks, sorted(tasks))
        self.assertGreater(sum(1 for x, y in zip(tasks, tasks[1:]) if x != y), len(tasks) // 2)


if __name__ == "__main__":
    unittest.main()
