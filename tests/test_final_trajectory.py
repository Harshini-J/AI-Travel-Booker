import unittest
from eval.trajectory import metrics


class TrajectoryTest(unittest.TestCase):
    def test_read_usage_and_repeats(self):
        search = dict(name='search', input={}, output={'flight': 'SYN-123'})
        calls = [search, search, dict(name='lookup', input={}, output=['unused']),
                 dict(name='draft_booking', input={'item': 'SYN-123'}, output={})]
        record = dict(tool_calls=calls, replies=[], cost_usd=.1, latency_s=2)
        result = metrics(record, dict(calls=2, tools=['search', 'draft_booking']))
        self.assertEqual(result, dict(step_count=2, precision=2/3, recall=1, repeats=1,
                                      orphans=1, no_tools=False, cost_usd=.1, latency_s=2))
        record['tool_calls'] = []
        result = metrics(record, dict(calls=0, tools=[]))
        self.assertTrue(result['no_tools'])
        self.assertIsNone(result['precision'])
        self.assertEqual(result['recall'], 1)
