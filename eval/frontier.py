"""Describe the cost/reliability frontier on comparable task sets.

Usage: python -m eval.frontier --k 3 results/tools-loading-deferred results/tools-loading-all
"""
import argparse
import json
from math import isfinite
from pathlib import Path
from statistics import mean

from eval.compare import read_arm
from eval.reliability import summarize


def frontier(arms, k):
    points = []
    population = None
    for records in arms:
        result = summarize(records, k)
        tasks = (frozenset(result['task_rates']), len(result['sweep_ids']))
        if population is not None and tasks != population:
            raise ValueError("Configurations must use the same tasks and run counts")
        population = tasks
        if any(r.get('free') or r.get('unpriced_calls') or r['cost_usd'] is None
               or not isfinite(r['cost_usd']) or r['cost_usd'] < 0 for r in records):
            raise ValueError("Frontier requires priced, measured runs")
        points.append(dict(arm=records[0]['arm'], runs=result['runs'],
                           cost_usd=mean(r['cost_usd'] for r in records),
                           accuracy=result['pass_all_k']['mean'], k=k))
    for p in points:
        p['dominated_by'] = [q['arm'] for q in points if
                             q['cost_usd'] <= p['cost_usd'] and q['accuracy'] >= p['accuracy']
                             and (q['cost_usd'] < p['cost_usd'] or q['accuracy'] > p['accuracy'])]
    return points


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('arms', nargs='+', type=Path)
    parser.add_argument('--k', type=int, required=True)
    args = parser.parse_args()
    print(json.dumps(frontier([read_arm(p) for p in args.arms], args.k), indent=2))
