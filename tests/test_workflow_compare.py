import unittest

from experiments.analysis.workflow_compare import compare


def runs(passes, cost, calls):
    return [{"task": "t02", "sweep": n, "passed": n <= passes, "cost_usd": cost,
             "tool_calls": [{"name": c} for c in calls]} for n in (1, 2, 3)]


class WorkflowComparisonTest(unittest.TestCase):
    def test_lecture_cost_ratio_and_task_advantage(self):
        result = compare(runs(2, .03, ["read", "read", "write"]),
                         runs(1, .01, ["read", "write"]), {"t02"})
        self.assertEqual(result["m_agent_over_workflow"], 3)
        self.assertEqual(result["f_agent_advantage"], 1)
        self.assertEqual(result["distinct_sequences"], {"agent": 1, "workflow": 1})

    def test_equal_success_is_not_agent_advantage(self):
        result = compare(runs(3, .03, ["read"]), runs(3, .01, ["read"]), {"t02"})
        self.assertEqual(result["f_agent_advantage"], 0)

    def test_incomplete_sweeps_cannot_support_the_comparison(self):
        with self.assertRaises(ValueError):
            compare(runs(3, .03, ["read"])[:2], runs(3, .01, ["read"]), {"t02"})
