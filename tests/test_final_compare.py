import unittest

from eval.compare import compare, difference


class ComparisonTest(unittest.TestCase):
    def test_interval_uses_both_standard_errors(self):
        old = dict(mean=62, sd=1.5, n=10)
        new = dict(mean=65, sd=1.5, n=10)
        result = difference(old, new)
        self.assertEqual(result['gain'], 3)
        self.assertAlmostEqual(result['ci95'][0], 1.69, places=2)
        self.assertAlmostEqual(result['ci95'][1], 4.31, places=2)

    def test_task_mismatch_rejected(self):
        row = dict(arm='a', commit='x', model='m', switches={}, task='a', sweep=1,
                   check={'passed': True})
        with self.assertRaisesRegex(ValueError, 'different tasks'):
            compare([row], [dict(row, task='b')], 1)
