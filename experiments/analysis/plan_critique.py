"""The plan and critique measures, from each run's record and trace.

    python experiments/analysis/plan_critique.py results/baseline results/plan-on

Part 4 asks for these numbers, and the summarizer does not print them. travel.py can import
`analyse` and `report` to print them with its own.

Per arm, over the finished runs (the latest of each task and sweep), counted as runs unless said:
  the plan:      runs with an exact repeated call (planned or not); false finishes (the check failed
                 but the run ended as done); and, for planned runs, rejections (plans the validator
                 turned down), runs that ended at the re-plan bound, revisions, runs halted by the
                 executor, refused (off-plan) calls, steps per plan, orphan flags, and the diff's
                 labels (executed, skipped, out of order, extra);
  the critique:  rounds per run, drafts held at the bound, and misses (a draft the critique passed
                 whose run then failed its check).

Everything is read from the trace lines the plan and critique code write (`plan`, `plan_check`,
`revision`, `off_plan`, `critique`, `plan_audit`) and from the record's end reasons, so a run with
no plan or no critique counts zero. Its tests: tests/test_plan_critique.py.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from agent.plan_diff import call_hash  # noqa: E402
from harness import records  # noqa: E402
from harness.trace import read_trace  # noqa: E402

DONE_REASONS = ("plan_complete", "workflow_complete", "model_done")  # B's end reasons that mean "finished" (CONTRACTS 2)
HALTS = ("step_outcome_failed", "step_error", "fill_failed", "off_plan_call", "checkpoint_failed",
         "revision_bound_reached", "plan_rejected")  # why the executor or the planner stopped a run
DIFF_LABELS = ("executed", "out_of_order", "skipped", "extra")


def trace_lines(folder: Path, record: dict) -> list[dict]:
    path = Path(folder) / f"{record['run_id']}.trace.jsonl"
    return read_trace(path) if path.exists() else []


def counted_runs(folder: Path) -> list[dict]:
    latest = {}
    for r in records.read(folder):
        if records.finished(r):
            latest[(r["task"], r["sweep"])] = r
    return list(latest.values())


def run_measures(record: dict, lines: list[dict], done_reasons=DONE_REASONS) -> dict:
    """The numbers for one run."""
    ends = list(record.get("end_reasons") or [])
    calls = [(l.get("name"), l.get("input") or {}) for l in lines if l.get("type") == "tool_call"]
    if not calls:
        calls = [(c.get("name"), c.get("input") or {}) for c in record.get("tool_calls") or []]
    hashes = Counter(call_hash(n, a) for n, a in calls)
    plans = [l for l in lines if l.get("type") == "plan" and isinstance(l.get("plan"), dict)]
    checks = [l for l in lines if l.get("type") == "plan_check"]
    # service emits one audit per turn. A status follow-up has no plan; it must
    # not erase the preceding task's diff. Sum non-null turn audits.
    diff = Counter()
    for line in lines:
        if line.get("type") == "plan_audit" and isinstance(line.get("plan_diff"), dict):
            diff.update(line["plan_diff"].get("counts") or {})
    operators = [i for i, line in enumerate(lines) if line.get("type") == "operator"]
    task_lines = lines[:operators[1]] if len(operators) > 1 else lines
    task_ends = [line.get("terminal_reason") for line in task_lines if line.get("type") == "end"]
    # Without turn boundaries only a single end is unambiguous. Report unknown
    # rather than attributing the follow-up's result to the original task.
    if operators and task_ends:
        task_end = task_ends[-1]
    elif len(task_ends) == 1 and len(ends) <= 1:
        task_end = task_ends[0]
    else:
        task_end = ends[0] if len(ends) == 1 else None
    critiques = [l for l in lines if l.get("type") == "critique"]
    passed = bool(record.get("passed"))
    return {
        "repeats": sum(n - 1 for n in hashes.values() if n > 1),
        "false_finish": (not passed) and bool(ends) and ends[-1] in done_reasons,
        "task_false_finish": None if task_end is None else (not passed) and task_end in done_reasons,
        "planned": bool(plans),
        "rejections": sum(1 for c in checks if not c.get("valid")),
        "at_replan_bound": any(e in ("plan_rejected", "revision_bound_reached") for e in ends),
        "at_revision_bound": "revision_bound_reached" in ends,
        "revisions": sum(1 for l in lines if l.get("type") == "revision"),
        "halted": any(e in HALTS for e in ends),
        "refused_calls": sum(1 for l in lines if l.get("type") == "off_plan"),
        "steps": len(plans[-1]["plan"].get("steps") or []) if plans else None,
        "orphan_flags": sum(1 for c in checks for p in c.get("problems") or [] if "orphan" in p),
        **{label: diff.get(label, 0) for label in DIFF_LABELS},
        "critique_rounds": len(critiques),
        "held": "draft_held_at_bound" in ends,
        "miss": (not passed) and any(c.get("verdict") == "pass" for c in critiques),
    }


def analyse(folder: Path, done_reasons=DONE_REASONS) -> dict:
    folder = Path(folder)
    runs = counted_runs(folder)
    each = [run_measures(r, trace_lines(folder, r), done_reasons) for r in runs]
    planned = [m for m in each if m["planned"]]
    steps = [m["steps"] for m in planned if m["steps"]]
    n = len(each)
    return {
        "arm": folder.name, "runs": n, "planned_runs": len(planned),
        "runs_with_repeat": sum(1 for m in each if m["repeats"]), "repeats": sum(m["repeats"] for m in each),
        "false_finishes": sum(1 for m in each if m["false_finish"]),
        "task_false_finishes": sum(m["task_false_finish"] is True for m in each),
        "task_finish_unknown": sum(m["task_false_finish"] is None for m in each),
        "rejections": sum(m["rejections"] for m in each),
        "ended_at_replan_bound": sum(1 for m in each if m["at_replan_bound"]),
        "ended_at_revision_bound": sum(m["at_revision_bound"] for m in each),
        "revisions": sum(m["revisions"] for m in each),
        "runs_halted": sum(1 for m in each if m["halted"]),
        "refused_calls": sum(m["refused_calls"] for m in each),
        "steps_per_plan": sum(steps) / len(steps) if steps else None,
        "orphan_flags": sum(m["orphan_flags"] for m in each),
        "diff": {label: sum(m[label] for m in each) for label in DIFF_LABELS},
        "critique_rounds": sum(m["critique_rounds"] for m in each),
        "critique_rounds_per_run": sum(m["critique_rounds"] for m in each) / n if n else None,
        "drafts_held": sum(1 for m in each if m["held"]),
        "critique_misses": sum(1 for m in each if m["miss"]),
    }


def _num(x, digits=2):
    return "-" if x is None else (f"{x:.{digits}f}" if isinstance(x, float) else str(x))


def report(results: list[dict]) -> str:
    rows = (("runs", "runs"), ("planned runs", "planned_runs"), ("runs with an exact repeat", "runs_with_repeat"),
            ("false finishes (last run end)", "false_finishes"),
            ("false finishes (original task)", "task_false_finishes"),
            ("original task end unknown", "task_finish_unknown"), ("plan rejections", "rejections"),
            ("ended at the re-plan bound", "ended_at_replan_bound"), ("revision bound reached", "ended_at_revision_bound"), ("revisions", "revisions"),
            ("runs halted", "runs_halted"), ("refused calls", "refused_calls"),
            ("steps per plan", "steps_per_plan"), ("orphan flags", "orphan_flags"),
            ("critique rounds per run", "critique_rounds_per_run"), ("drafts held at the bound", "drafts_held"),
            ("critique misses", "critique_misses"))
    width = max(len(r["arm"]) for r in results) + 2
    out = ["plan and critique measures".ljust(44) + "".join(r["arm"].ljust(width) for r in results)]
    for label, key in rows:
        out.append(label.ljust(44) + "".join(_num(r[key]).ljust(width) for r in results))
    out.append("diff (executed/out_of_order/skipped/extra)".ljust(44) + "".join(
        "/".join(str(r["diff"][k]) for k in DIFF_LABELS).ljust(width) for r in results))
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("arms", nargs="+", type=Path, help="arm folders, results/<arm>")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    results = [analyse(a) for a in args.arms]
    print(json.dumps(results, indent=2) if args.json else report(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
