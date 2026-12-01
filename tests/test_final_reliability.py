import unittest

from eval.reliability import distribution, pass_rates, summarize


class ReliabilityTest(unittest.TestCase):
    def test_exact_combinations(self):
        at, every = pass_rates(8, 6, 2)
        self.assertAlmostEqual(at, 27/28)
        self.assertAlmostEqual(every, 15/28)
        self.assertAlmostEqual(pass_rates(8, 6, 4)[1], 15/70)

    def test_interval(self):
        result = distribution([0, 1])
        self.assertAlmostEqual(result['sd'], 2**-0.5)
        self.assertAlmostEqual(result['ci95'][0], -0.48)
        self.assertIsNone(distribution([1])['ci95'])

    def test_grounded_grid(self):
        rows = [dict(arm='a', commit='c', model='m', switches={}, task=t,
                     sweep=i, check={'passed': t=='x' or i==1})
                for t in ('x','y') for i in (1,2)]
        report = summarize(rows, 2)
        self.assertEqual(report['sweep_scores'], [1, .5])
        self.assertEqual(report['pass_at_k']['mean'], 1)
        self.assertEqual(report['pass_all_k']['mean'], .5)
        for bad in [rows[:-1], rows + rows[:1]]:
            with self.assertRaises(ValueError):
                summarize(bad, 2)
