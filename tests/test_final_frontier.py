import unittest

from eval.frontier import frontier


def arm(name, price, outcomes):
    return [dict(arm=name, model='sample', commit='sha', switches={}, sweep=1, task=t,
                 check={'passed': passed}, cost_usd=price, free=False, unpriced_calls=0)
            for t, passed in enumerate(outcomes)]


class FrontierTest(unittest.TestCase):
    def test_dominance_ties_and_tradeoffs(self):
        points = frontier([arm('a', .1, [True, False]), arm('b', .2, [True, False]),
                           arm('c', .3, [True, True]), arm('d', .1, [True, False])], 1)
        self.assertEqual([p['dominated_by'] for p in points], [[], ['a','d'], [], []])

    def test_mismatched_sets_and_missing_prices(self):
        with self.assertRaisesRegex(ValueError, 'same tasks'):
            frontier([arm('a', 1, [True]), arm('b', 1, [True, True])], 1)
        with self.assertRaisesRegex(ValueError, 'priced'):
            frontier([arm('a', None, [True])], 1)
