"""Compare two measured arms on the same golden tasks and sweep count."""
import argparse
import json
from math import hypot, sqrt
from pathlib import Path

from eval.reliability import summarize


def difference(old, new):
    gain = new['mean'] - old['mean']
    if old['sd'] is None or new['sd'] is None:
        return dict(gain=gain, ci95=None)
    margin = 1.96 * hypot(old['sd'] / sqrt(old['n']), new['sd'] / sqrt(new['n']))
    return dict(gain=gain, ci95=[gain - margin, gain + margin])


def compare(old, new, k):
    reports = [summarize(arm, k) for arm in (old, new)]
    before, after = reports
    if before['task_rates'].keys() != after['task_rates'].keys():
        raise ValueError("Arms cover different tasks")
    if len(before['sweep_ids']) != len(after['sweep_ids']):
        raise ValueError("Arms have different sweep counts")
    return {name: difference(before[name], after[name])
            for name in ('pass_rate', 'pass_at_k', 'pass_all_k')}


def read_arm(folder):
    return [json.loads(p.read_text()) for p in sorted(folder.glob('*.json'))]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('--k', type=int, required=True)
    args = parser.parse_args()
    print(json.dumps(compare(read_arm(args.before), read_arm(args.after), args.k), indent=2))
