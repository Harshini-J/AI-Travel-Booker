"""Score a single results folder against an explicit list of golden task files."""
import argparse
import json
from collections import defaultdict
from pathlib import Path

import yaml

from eval.compare import read_arm
from eval.reliability import summarize
from eval.trajectory import metrics


def report(records, tasks, k, judge_verdicts=None):
    labels = {task['id']: task for task in tasks}
    if len(labels) != len(tasks):
        raise ValueError("Duplicate golden task ID")
    observed = {r['task'] for r in records}
    if observed != labels.keys():
        raise ValueError(f"Task coverage mismatch: missing={sorted(labels.keys()-observed)}, "
                         f"unexpected={sorted(observed-labels.keys())}")
    judge_verdicts = {} if judge_verdicts is None else judge_verdicts
    required = {r['run_id'] for r in records if labels[r['task']].get('judged') is True}
    if not isinstance(judge_verdicts, dict) or required != judge_verdicts.keys():
        raise ValueError("Judge verdicts must cover exactly the judged run IDs")
    if any(type(value) is not bool for value in judge_verdicts.values()):
        raise ValueError("Each judge verdict must be a boolean")
    grounded = {r['run_id']: r['check']['passed'] for r in records}
    if any(type(value) is not bool for value in grounded.values()):
        raise ValueError("Grounded results must be boolean")
    records = [dict(r, check=dict(r['check'], passed=grounded[r['run_id']]
                                  and judge_verdicts.get(r['run_id'], True))) for r in records]
    overall = summarize(records, k)
    groups = defaultdict(list)
    runs = []
    for record in records:
        label = labels[record['task']]
        groups[label['stratum']].append(record)
        runs.append(dict(run_id=record['run_id'], task=record['task'], sweep=record['sweep'],
                         scenario=label.get('scenario'), stratum=label['stratum'],
                         grounded_passed=grounded[record['run_id']],
                         judge_passed=judge_verdicts.get(record['run_id']),
                         passed=record['check']['passed'], **metrics(record, label['reference'])))
    return dict(overall=overall, strata={s: summarize(rs, k) for s, rs in groups.items()},
                no_tool_runs=sum(r['no_tools'] for r in runs), runs=runs)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('arm', type=Path)
    parser.add_argument('tasks', nargs='+', type=Path)
    parser.add_argument('--k', type=int, required=True)
    parser.add_argument('--judge-verdicts', type=Path,
                        help='JSON object mapping each judged run ID to true or false')
    args = parser.parse_args()
    print(json.dumps(report(read_arm(args.arm),
                            [yaml.safe_load(p.read_text()) for p in args.tasks], args.k,
                            json.loads(args.judge_verdicts.read_text()) if args.judge_verdicts else None), indent=2))
