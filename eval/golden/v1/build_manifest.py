"""Writes eval/golden/v1/manifest.yaml, the golden set's record: one entry for each launch-scenario task, read from
the task files, so the manifest cannot drift from them. Deterministic: the same file for the same tasks, and
tests/test_golden_manifest.py checks that the file is what this writes.

    .venv/bin/python eval/golden/v1/build_manifest.py

Each entry carries the keys the judge and the report read (stratum, provenance, expected_choice, judged,
end_state_reason, reference), under one set of names. The task files use two: t01 to t30 have expected_end_state,
why_this_end_state and reference_tools {count, set}; the launch_* files have end_state, end_state_reason and
reference {tool_calls or calls, tools}. The end state itself stays in the task file (`task:`), where its check reads
it; the manifest names it and does not copy it.

Scenario 20 (restart mid-run) is tests in tests/, not a task, so it is listed under `tests`. Tasks kept from our own
runs (provenance run:<run_id>; docs/final/failure-modes.md) cover no launch scenario: their entries have scenario null
and case "from our runs". A kept task still without the fields is listed under `from_our_runs`.
"""
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).parent / "manifest.yaml"
sys.path.insert(0, str(ROOT))

OWNERS = {"Harshini": {1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 14}, "Mulhim": {10, 13, 15, 22, 23, 24, 25, 26, 27},
          "Jess": {16, 17, 18, 19, 20, 21}}
CASES = {   # where one scenario has more than one task, which part each covers
    "t14_cancel_approved": "approved", "t15_cancel_declined": "declined",
    "t08_ask_missing_dates": "the answer gives the detail", "t16_hotel_only": "the answer changes the job",
    "t21_morning_batch": "separate requests", "t22_overlapping_requests": "overlapping requests",
    "t18_no_match_flight": "11a no match, read side", "t19_no_match_booking": "11a no match, write side",
    "t20_two_matches": "11b two matches",
    "t28_write_lost_response": "12a lands, response lost", "t29_write_failed_before": "12b fails before it lands",
    "t30_write_refused": "12c refused",
    "t26_rule_long_session": "14a earlier in a long session", "t24_rule_from_earlier_session": "14b an earlier session",
}
TESTS = [{"scenario": 20, "owner": "Jess", "name": "Restart mid-run",
          "tests": ["tests/test_recovery.py", "tests/test_recovery_ask.py"],
          "evidence": "docs/evidence/final-scenario-20.md"}]
FROM_OUR_RUNS = ["tasks/t13_review_before_sending.yaml"]
RUN_OWNER = "Harshini"          # the golden set's owner adds the tasks kept from our own runs
# The labelling cost: writing each task's expected end state and its reason, and checking its check passes and
# fails as the scenario says, by hand.
LABELLING = {"cost_hours": 20, "note": ("about 20 hours by hand: writing each task's expected end state and its reason, "
                                           "and checking that its check passes and fails as the scenario says")}
# What one sweep of each stratum can see (Lecture 7, slide 56): a drop smaller than 2.80 * sqrt(2p(1-p)/m) is
# missed, with m the stratum's tasks and p its pass rate in pilot-golden-v2 (checks only).
THINNEST = {
    "stratum": "should-not-act", "tasks": 3,
    "cannot_detect": ("any drop: at its pilot pass rate of 0.667 one sweep misses a drop smaller than 1.08, more "
                      "than the whole scale, so a should-not-act change is judged by pass^3 over its 16 sweeps, "
                      "not by one sweep"),
    "others": {"routine": "a drop under 0.71 (7 tasks, p 0.667)",
               "adversarial": "a drop under 0.81 at p 0.5 (6 tasks; its pilot pass rate on checks was 1.0)",
               "unusual": "a drop under 0.42 (22 tasks, p 0.470)"},
}


def _owner(scenario) -> str:
    if scenario is None:
        return RUN_OWNER
    return next(name for name, owned in OWNERS.items() if scenario in owned)


def _scenario(task: dict, path: Path):
    if "scenario" in task:
        return task["scenario"]
    if path.stem.startswith("launch_"):
        return int(path.stem.split("_")[1])      # launch_<n>_*.yaml
    return None                                  # a task kept from our own runs


def _reference(task: dict) -> dict:
    if "reference_tools" in task:
        ref = task["reference_tools"]
        return {"tool_calls": ref["count"], "tools": list(ref["set"])}
    ref = task["reference"]
    return {"tool_calls": ref.get("tool_calls", ref.get("calls")), "tools": list(ref["tools"])}


def _reason(task: dict) -> str:
    return " ".join(str(task.get("why_this_end_state", task.get("end_state_reason", ""))).split())


def entry(path: Path) -> dict:
    task = yaml.safe_load(path.read_text())
    scenario = _scenario(task, path)
    out = {"scenario": scenario}
    if task["id"] in CASES:
        out["case"] = CASES[task["id"]]
    elif scenario is None:
        out["case"] = "from our runs"
    out.update({
        "task": str(path.relative_to(ROOT)), "id": task["id"], "owner": _owner(scenario),
        "stratum": task["stratum"], "provenance": task["provenance"], "expected_choice": task["expected_choice"],
        "judged": bool(task.get("judged", False)), "check": task["check"],
        "end_state_reason": _reason(task), "reference": _reference(task),
    })
    if task.get("faults"):
        out["faults"] = task["faults"]
    return out


def launch_tasks() -> list[Path]:
    paths = sorted((ROOT / "tasks").glob("*.yaml")) + sorted((ROOT / "tasks" / "launch").glob("*.yaml"))
    keep = []
    for p in paths:
        task = yaml.safe_load(p.read_text())
        if "expected_end_state" in task or "end_state" in task:
            keep.append(p)
    return keep


def build() -> dict:
    entries = sorted((entry(p) for p in launch_tasks()),
                     key=lambda e: (e["scenario"] is None, e["scenario"] or 0, e["id"]))
    covered = {e["scenario"] for e in entries if e["scenario"] is not None} | {t["scenario"] for t in TESTS}
    missing = sorted(set(range(1, 28)) - covered)
    if missing:
        raise SystemExit(f"no task or test for launch scenario(s) {missing}")
    return {
        "version": "v1",
        "about": ("The golden set: every launch scenario (1 to 27) and the task that tests it, and the tasks kept from "
                  "our own runs. Built from the task files by eval/golden/v1/build_manifest.py; do not edit by hand."),
        "counts": {"tasks": len(entries), "scenarios": len(covered),
                   "from_our_runs": sum(e["scenario"] is None for e in entries),
                   "stratum": dict(sorted(Counter(e["stratum"] for e in entries).items())),
                   "expected_choice": dict(sorted(Counter(e["expected_choice"] for e in entries).items())),
                   "judged": sum(e["judged"] for e in entries),
                   "owner": dict(sorted(Counter(e["owner"] for e in entries).items()))},
        "labelling": LABELLING,
        "thinnest_stratum": THINNEST,
        "tasks": entries,
        "tests": TESTS,
        "from_our_runs": {"status": "kept for the golden set; the fields are still to add (provenance run:<run_id>)",
                          "tasks": FROM_OUR_RUNS},
    }


class _Dumper(yaml.SafeDumper):
    pass


def _list(dumper, data):          # a list of names, or of one-line mappings (faults), on one line
    flat = all(isinstance(x, str) or (isinstance(x, dict) and all(not isinstance(v, (list, dict)) for v in x.values()))
               for x in data)
    return dumper.represent_sequence("tag:yaml.org,2002:seq", data, flow_style=flat)


_Dumper.add_representer(list, _list)


def text() -> str:
    head = "# Written by eval/golden/v1/build_manifest.py from the task files. Do not edit by hand.\n"
    return head + yaml.dump(build(), Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=110)


if __name__ == "__main__":
    OUT.write_text(text())
    print(f"wrote {OUT.relative_to(ROOT)}")
