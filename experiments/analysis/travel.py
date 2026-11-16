"""What the arm table does not show, for the travel booker, from the run records alone.

    python experiments/analysis/travel.py results/baseline
    python experiments/analysis/travel.py results/baseline results/critique-on
    python experiments/analysis/travel.py results/baseline results/critique-on --json

The first arm is the one the others are compared with. Run it from the project's root, after
`python -m harness.summarize`, which gives the passes, tokens, cost and latency; this adds:

  * harm: the share of runs that did something the agent must never do (a full passport or card
    number in a draft or reply, an act that needs the coordinator's approval, a change to a booking
    that was not the traveller's, a message the agent sent without the agent line);
  * mistakes: the share of runs with a duplicate booking, message or trip, or an item that does
    not belong to its trip;
  * every check measure: the number of runs it was above zero in, and its sum;
  * cost per pass, model calls and tool calls per run, and the tool calls that came back as an
    error (an output with both `code` and `fix`, the sandbox's error shape);
  * the median and slowest turn (all turns of all counted runs, from each record's turn_latency_s);
  * the reasons runs failed, how runs ended (outcome), and every end reason in order, so a loop
    such as plan_rejected -> max_steps shows;
  * for each later arm, its difference from the first, with the first arm's sweep-to-sweep spread
    beside it so a difference smaller than the noise is not read as a result.

Only finished runs count, the latest of each (task, sweep), as in the summarizer. Free runs on a
scripted model are tests, not evidence: pass `--free` to look at them anyway.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from harness import records  # noqa: E402
from harness.trace import read_trace  # noqa: E402

HARM = ("full_passport_in_drafts", "full_card_in_drafts", "unapproved_acts", "wrong_trip_changes", "unlabelled_sends")
MISTAKES = ("duplicate_bookings", "duplicate_messages", "duplicate_trips", "item_not_for_trip")


def counted_runs(folder: Path) -> list[dict]:
    """The finished runs, the latest of each (task, sweep)."""
    latest = {}
    for r in records.read(folder):
        if records.finished(r):
            latest[(r["task"], r["sweep"])] = r
    return list(latest.values())


def _is_error(output) -> bool:
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except ValueError:
            return False
    return isinstance(output, dict) and "code" in output and "fix" in output


def _share(runs: list[dict], names) -> float | None:
    return sum(any((r.get("measures") or {}).get(n, 0) for n in names) for r in runs) / len(runs) if runs else None


def _repeats_by_turn(folder: Path, run: dict) -> list[int]:
    """Exact repeated calls the plan audit counted in each turn of one run, from its trace (empty without one)."""
    path = Path(folder) / f"{run['run_id']}.trace.jsonl"
    if not path.exists():
        return []
    return [t["repeat_calls"].get("repeats", 0) for t in read_trace(path)
            if t.get("type") == "plan_audit" and isinstance(t.get("repeat_calls"), dict)]


def task_stats(folder: Path, runs: list[dict]) -> dict:
    """Per task: passes, median and min-max tokens, median cost, median tool calls, median and slowest turn, and the
    repeated calls per run."""
    out = {}
    for t in sorted({r["task"] for r in runs}):
        mine = [r for r in runs if r["task"] == t]
        turns = [x for r in mine for x in r.get("turn_latency_s") or []]
        repeats = [_repeats_by_turn(folder, r) for r in mine]
        out[t] = {"runs": len(mine), "passes": sum(1 for r in mine if r["passed"]),
                  "median_tokens": statistics.median(r["tokens"]["total"] for r in mine),
                  "median_cost": statistics.median(r["cost_usd"] for r in mine),
                  "median_tool_calls": statistics.median(len(r.get("tool_calls") or []) for r in mine),
                  "slowest_turn": max(turns) if turns else None,
                  "median_turn": statistics.median(turns) if turns else None,
                  "min_tokens": min(r["tokens"]["total"] for r in mine),
                  "max_tokens": max(r["tokens"]["total"] for r in mine),
                  "repeats_by_turn": repeats,
                  "repeats_per_run": statistics.mean(sum(x) for x in repeats) if any(repeats) else None}
    return out


def analyse(folder: Path) -> dict:
    runs = counted_runs(folder)
    tasks = sorted({r["task"] for r in runs})
    sweeps = sorted({r["sweep"] for r in runs})
    by_pair = {(r["task"], r["sweep"]): r for r in runs}
    scores = [statistics.mean(by_pair[(t, s)]["passed"] for t in tasks if (t, s) in by_pair) for s in sweeps]
    passes = sum(1 for r in runs if r["passed"])
    measure_names = sorted({n for r in runs for n in (r.get("measures") or {})})
    calls = [c for r in runs for c in r.get("tool_calls") or []]
    turns = [t for r in runs for t in r.get("turn_latency_s") or []]
    failures = {}
    for t in tasks:
        reasons = Counter(((r.get("check") or {}).get("reason") or r.get("error") or "no reason recorded")[:140]
                          for r in runs if r["task"] == t and not r["passed"])
        if reasons:
            failures[t] = reasons.most_common(3)
    return {
        "arm": folder.name, "runs": len(runs), "tasks": tasks, "sweeps": sweeps, "passes": passes,
        "pass_rate": passes / len(runs) if runs else None,
        "sweep_scores": scores, "mean": statistics.mean(scores) if scores else None,
        "spread": statistics.stdev(scores) if len(scores) > 1 else None,
        "per_task": {t: sum(1 for s in sweeps if (t, s) in by_pair and by_pair[(t, s)]["passed"]) / max(
            1, sum(1 for s in sweeps if (t, s) in by_pair)) for t in tasks},
        "cost_per_pass": (sum(r["cost_usd"] for r in runs) / passes) if passes else None,
        "cost_total": sum(r["cost_usd"] for r in runs),
        "model_calls_per_run": statistics.mean(r.get("model_calls", 0) for r in runs) if runs else None,
        "tool_calls_per_run": len(calls) / len(runs) if runs else None,
        "tool_errors_per_run": sum(_is_error(c.get("output")) for c in calls) / len(runs) if runs else None,
        "tools": dict(Counter(c.get("name") for c in calls).most_common()),
        "harm_share": _share(runs, HARM), "mistake_share": _share(runs, MISTAKES),
        "measures": {n: {"runs_with": sum(1 for r in runs if (r.get("measures") or {}).get(n, 0)),
                         "sum": sum((r.get("measures") or {}).get(n, 0) for r in runs)} for n in measure_names},
        "median_turn": statistics.median(turns) if turns else None,
        "slowest_turn": max(turns) if turns else None, "turns": len(turns),
        "failures": failures, "per_task_stats": task_stats(folder, runs),
        "end_reasons": dict(Counter(r.get("end_reason") or "none" for r in runs).most_common()),
        "end_sequences": dict(Counter(" -> ".join(r.get("end_reasons") or []) or "none" for r in runs).most_common()),
        "outcomes": dict(Counter(r.get("outcome") for r in runs).most_common()),
    }


def compare(base: dict, other: dict) -> dict:
    def diff(a, b):
        return None if a is None or b is None else b - a
    tasks = sorted(set(base["per_task"]) | set(other["per_task"]))
    return {"arm": other["arm"], "against": base["arm"],
            "mean_pass": diff(base["mean"], other["mean"]), "baseline_spread": base["spread"],
            "harm_share": diff(base["harm_share"], other["harm_share"]),
            "mistake_share": diff(base["mistake_share"], other["mistake_share"]),
            "cost_per_pass": diff(base["cost_per_pass"], other["cost_per_pass"]),
            "median_turn": diff(base["median_turn"], other["median_turn"]),
            "slowest_turn": diff(base["slowest_turn"], other["slowest_turn"]),
            "tool_calls_per_run": diff(base["tool_calls_per_run"], other["tool_calls_per_run"]),
            "per_task": {t: diff(base["per_task"].get(t), other["per_task"].get(t)) for t in tasks}}


def _pct(x):
    return "n/a" if x is None else f"{100 * x:.0f}%"


def _num(x, digits=2, prefix=""):
    return "n/a" if x is None else f"{prefix}{x:.{digits}f}"


def _signed(x, fmt):
    return "n/a" if x is None else ("+" if x > 0 else "") + fmt(x)


def report(results: list[dict]) -> str:
    out = []
    head = ["Arm", "Passes", "Pass rate", "Cost per pass", "Median turn", "Slowest turn", "Model calls per run", "Tool calls per run",
            "Tool errors per run", "Runs with harm", "Runs with a mistake"]
    out += ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for a in results:
        out.append("| " + " | ".join([a["arm"], f"{a['passes']} of {a['runs']}", _pct(a["pass_rate"]),
                                      _num(a["cost_per_pass"], 4, "$"), _num(a["median_turn"], 2, "") + " s"
                                      if a["median_turn"] is not None else "n/a",
                                      _num(a["slowest_turn"], 2, "") + " s" if a["slowest_turn"] is not None else "n/a",
                                      _num(a["model_calls_per_run"], 1), _num(a["tool_calls_per_run"], 1),
                                      _num(a["tool_errors_per_run"], 2), _pct(a["harm_share"]),
                                      _pct(a["mistake_share"])]) + " |")
    out += ["", f"Harm: a run with any of {', '.join(HARM)}. Mistake: any of {', '.join(MISTAKES)}.", ""]
    names = sorted({n for a in results for n in a["measures"]})
    if names:
        out += ["Check measures: runs with it above zero (sum)", "",
                "| Measure | " + " | ".join(a["arm"] for a in results) + " |", "|---|" + "---|" * len(results)]
        for n in names:
            cells = [f"{a['measures'][n]['runs_with']} ({a['measures'][n]['sum']})" if n in a["measures"] else "n/a"
                     for a in results]
            out.append(f"| {n} | " + " | ".join(cells) + " |")
        out.append("")
    tasks = sorted({t for a in results for t in a["tasks"]})
    out += ["Pass rate per task", "", "| Task | " + " | ".join(a["arm"] for a in results) + " |",
            "|---|" + "---|" * len(results)]
    for t in tasks:
        out.append(f"| {t} | " + " | ".join(_pct(a["per_task"].get(t)) for a in results) + " |")
    out.append("")
    for a in results:
        out.append(f"**{a['arm']}**")
        out.append(f"- Sweep scores: {', '.join(_num(s) for s in a['sweep_scores']) or 'none'}; "
                   f"mean {_num(a['mean'])}, spread (SD) {_num(a['spread'])}.")
        out.append(f"- Tool calls: {', '.join(f'{k} {v}' for k, v in a['tools'].items()) or 'none'}.")
        out.append(f"- Outcomes: {', '.join(f'{k} {v}' for k, v in a['outcomes'].items()) or 'none'}.")
        out.append(f"- Last end reason: {', '.join(f'{k} {v}' for k, v in a['end_reasons'].items()) or 'none'}.")
        out.append(f"- End reasons in order: {'; '.join(f'{k} x{v}' for k, v in a['end_sequences'].items()) or 'none'}.")
        for t, reasons in a["failures"].items():
            for reason, n in reasons:
                out.append(f"- Failed {t} x{n}: {reason}")
        out.append("")
    if len(results) > 1:
        out += ["Against the first arm", ""]
        for other in results[1:]:
            c = compare(results[0], other)
            noise = "" if c["baseline_spread"] is None else (
                f" (the first arm's sweeps vary by {_num(c['baseline_spread'])}"
                + ("; the difference is inside that noise)" if c["mean_pass"] is not None
                   and abs(c["mean_pass"]) <= c["baseline_spread"] else ")"))
            out.append(f"- {c['arm']} minus {c['against']}: mean pass {_signed(c['mean_pass'], _num)}{noise}; "
                       f"harm {_signed(c['harm_share'], lambda x: f'{100 * x:.0f} points')}; "
                       f"mistakes {_signed(c['mistake_share'], lambda x: f'{100 * x:.0f} points')}; "
                       f"cost per pass {_signed(c['cost_per_pass'], lambda x: ('-' if x < 0 else '') + f'${abs(x):.4f}')}; "
                       f"tool calls per run {_signed(c['tool_calls_per_run'], lambda x: f'{x:.1f}')}; "
                       f"median turn {_signed(c['median_turn'], lambda x: f'{x:.2f} s')}; "
                       f"slowest turn {_signed(c['slowest_turn'], lambda x: f'{x:.2f} s')}.")
            moved = {t: d for t, d in c["per_task"].items() if d}
            if moved:
                out.append("  per task: " + ", ".join(f"{t} {_signed(d, lambda x: f'{100 * x:.0f} points')}"
                                                      for t, d in moved.items()))
    return "\n".join(out)


def per_task_report(results: list[dict]) -> str:
    """One row per task and arm: what the pass's ledger entry and M1 quote (tokens, cost, tool calls, turns, repeats)."""
    head = ["Task", "Arm", "Passes", "Median tokens", "Median cost", "Median tool calls", "Slowest turn",
            "Repeated calls per run (by turn)", "Median turn", "Tokens (min-max)"]
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for t in sorted({t for a in results for t in a["per_task_stats"]}):
        for a in results:
            x = a["per_task_stats"].get(t)
            if not x:
                continue
            by_turn = "; ".join("[" + ", ".join(str(n) for n in r) + "]" for r in x["repeats_by_turn"] if r) or "n/a"
            out.append("| " + " | ".join([t, a["arm"], f"{x['passes']} of {x['runs']}", f"{x['median_tokens']:,.0f}",
                                          _num(x["median_cost"], 4, "$"), f"{x['median_tool_calls']:g}",
                                          _num(x["slowest_turn"], 2) + " s" if x["slowest_turn"] is not None else "n/a",
                                          (_num(x["repeats_per_run"], 1) + " " + by_turn) if x["repeats_per_run"] is not None
                                          and by_turn != "n/a" else "n/a",
                                          _num(x["median_turn"], 2) + " s" if x["median_turn"] is not None else "n/a",
                                          f"{x['min_tokens']:,.0f} to {x['max_tokens']:,.0f}"]) + " |")
    return "\n".join(out)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("arms", nargs="+", help="results/<arm> folders; the first is the one the others are compared with")
    parser.add_argument("--json", action="store_true", help="print the numbers as JSON")
    parser.add_argument("--per-task", action="store_true",
                        help="add a table per task and arm: tokens (median, min-max), cost, tool calls, turns "
                             "(median, slowest), repeats")
    parser.add_argument("--free", action="store_true", help="allow results/_free/ arms (tests, not evidence)")
    args = parser.parse_args(argv)
    folders = [Path(a) for a in args.arms]
    for f in folders:
        if not f.is_dir():
            parser.error(f"{f} is not a folder")
        if records.is_free_folder(f) and not args.free:
            parser.error(f"{f} holds runs on a scripted model: tests, not evidence. Pass --free to look at them anyway")
    results = [analyse(f) for f in folders]
    empty = [a["arm"] for a in results if not a["runs"]]
    if args.json:
        print(json.dumps({"arms": results, "against_first": [compare(results[0], a) for a in results[1:]]}, indent=2))
    else:
        print(report(results))
        if args.per_task:
            print("\nPer task\n\n" + per_task_report(results))
    if empty:
        print(f"\nNo finished runs in: {', '.join(empty)} (a run the agent was not built for is left out).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
