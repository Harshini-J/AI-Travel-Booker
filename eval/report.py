"""Score a single results folder against an explicit list of golden task files."""
import argparse
import json
from collections import defaultdict
from pathlib import Path

import yaml

from eval.compare import read_arm
from eval.reliability import summarize
from eval.trajectory import metrics


def report(records, tasks, k):
    labels = {task['id']: task for task in tasks}
    if len(labels) != len(tasks):
        raise ValueError("Duplicate golden task ID")
    observed = {r['task'] for r in records}
    if observed != labels.keys():
        raise ValueError(f"Task coverage mismatch: missing={sorted(labels.keys()-observed)}, "
                         f"unexpected={sorted(observed-labels.keys())}")
    overall = summarize(records, k)
    groups = defaultdict(list)
    runs = []
    for record in records:
        label = labels[record['task']]
        groups[label['stratum']].append(record)
        runs.append(dict(run_id=record['run_id'], task=record['task'], sweep=record['sweep'],
                         scenario=label.get('scenario'), stratum=label['stratum'],
                         passed=record['check']['passed'], **metrics(record, label['reference'])))
    return dict(overall=overall, strata={s: summarize(rs, k) for s, rs in groups.items()},
                no_tool_runs=sum(r['no_tools'] for r in runs), runs=runs)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('arm', type=Path)
    parser.add_argument('tasks', nargs='+', type=Path)
    parser.add_argument('--k', type=int, required=True)
    args = parser.parse_args()
    print(json.dumps(report(read_arm(args.arm),
                            [yaml.safe_load(p.read_text()) for p in args.tasks], args.k), indent=2))
