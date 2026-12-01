"""Summarize a single balanced arm using the harness's grounded check records.

Run python -m eval.reliability results/ARM --k K. All scores are fractions.
"""
import argparse
import json
from collections import defaultdict
from math import comb, sqrt
from pathlib import Path
from statistics import mean, stdev


def pass_rates(n, c, k):
    if not 0 <= c <= n or not 1 <= k <= n:
        raise ValueError("Require 0 <= passes <= runs and 1 <= k <= runs")
    ways = comb(n, k)
    return 1 - comb(n - c, k) / ways, comb(c, k) / ways


def distribution(values):
    values = list(values)
    center = mean(values)
    if len(values) < 2:
        return dict(mean=center, sd=None, ci95=None, n=len(values))
    sd = stdev(values)
    margin = 1.96 * sd / sqrt(len(values))
    return dict(mean=center, sd=sd, ci95=[center - margin, center + margin], n=len(values))


def summarize(records, k):
    grid = defaultdict(dict)
    configs = set()
    for record in records:
        configs.add((record['arm'], record['commit'], record['model'],
                     json.dumps(record['switches'], sort_keys=True)))
        task, sweep = record['task'], record['sweep']
        if sweep in grid[task]:
            raise ValueError(f"Duplicate run for {task} sweep {sweep}")
        passed = record['check']['passed']
        if type(passed) is not bool:
            raise ValueError(f"Missing boolean grounded result for {task}")
        grid[task][sweep] = passed
    if len(configs) != 1:
        raise ValueError("Expected one nonempty arm with constant configuration")
    sweeps = sorted(next(iter(grid.values())))
    if any(sorted(row) != sweeps for row in grid.values()):
        raise ValueError("Tasks have different sweep IDs")
    scores = [mean(row[i] for row in grid.values()) for i in sweeps]
    rates = {task: pass_rates(len(row), sum(row.values()), k) for task, row in grid.items()}
    return dict(k=k, runs=len(scores)*len(grid), sweep_ids=sweeps, sweep_scores=scores,
                pass_rate=distribution(scores), pass_at_k=distribution(v[0] for v in rates.values()),
                pass_all_k=distribution(v[1] for v in rates.values()), task_rates=rates)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('arm', type=Path)
    parser.add_argument('--k', type=int, required=True)
    args = parser.parse_args()
    print(json.dumps(summarize((json.loads(p.read_text()) for p in sorted(args.arm.glob('*.json'))),
                               args.k), indent=2))
