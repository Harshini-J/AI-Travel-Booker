"""Compare a routed use case: cost multiplier, success advantage and call sequences."""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.analysis.plan_critique import counted_runs
from experiments.analysis.travel import analyse


def compare(agent, workflow, tasks):
    left = [r for r in agent if r["task"] in tasks]
    right = [r for r in workflow if r["task"] in tasks]
    if not left or not right:
        raise ValueError("Both arms need finished runs of the selected tasks")
    scores = {}
    for task in sorted(tasks):
        a, w = ([r for r in rows if r["task"] == task] for rows in (left, right))
        if {r["sweep"] for r in a} != {1, 2, 3} or {r["sweep"] for r in w} != {1, 2, 3}:
            raise ValueError(f"{task}: each arm must have sweeps 1, 2, 3")
        scores[task] = {"agent": sum(bool(r["passed"]) for r in a),
                        "workflow": sum(bool(r["passed"]) for r in w)}
    costs = [mean(r["cost_usd"] for r in rows) for rows in (left, right)]
    sequences = []
    for rows in (left, right):
        counts = Counter(tuple(c["name"] for c in r["tool_calls"]) for r in rows)
        sequences.append([{"calls": list(seq), "runs": n} for seq, n in sorted(counts.items())])
    return {"tasks": scores, "runs": {"agent": len(left), "workflow": len(right)},
            "mean_cost_usd": {"agent": costs[0], "workflow": costs[1]},
            "m_agent_over_workflow": costs[0] / costs[1] if costs[1] else None,
            "f_agent_advantage": sum(s["agent"] >= 2 and s["workflow"] <= 1 for s in scores.values()) / len(scores),
            "distinct_sequences": {"agent": len(sequences[0]), "workflow": len(sequences[1])},
            "sequences": {"agent": sequences[0], "workflow": sequences[1]},
            "free_runs": sum(bool(r.get("free")) for r in left + right),
            "note": "f is a share of task cases, not run pairs; one selected task makes it either 0 or 1."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", type=Path)
    parser.add_argument("workflow", type=Path)
    parser.add_argument("--tasks", nargs="+", default=["t02_over_policy"])
    args = parser.parse_args()
    left, right = counted_runs(args.agent), counted_runs(args.workflow)
    result = compare(left, right, set(args.tasks))
    result["arm_summaries"] = [analyse(args.agent), analyse(args.workflow)]
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
