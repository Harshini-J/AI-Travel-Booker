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
    beside it so a difference smaller than the noise is not read as a result;
  * the router's rules at work, from each run's trace: the runs where `router.date_rule` set a guessed date to null
    (`route_dates`, nulled) and where a continuation took the facts of the request it continues (`route_continued`),
    so Pass 4's numbers come from here and not from a hand count;
  * with --asks, who reads the approvals (M2.md Part 2, "Who is going to read this?"; always in --json):
    the asks, from each run's trace, one per approval ID however many times the hook classified the same
    action, per run and per sweep of every task, by class with how many were approved, denied or left
    unanswered and the approval rate; every policy decision by action class and column (independent,
    requires_approval, prohibited), which is the ranking at work, not a count of asks; the seconds B's
    decision log records per decision (median, slowest, and what they measure: time in the queue, not
    time spent reading). With --runs-per-day N, the asks a day against the rule of about twenty
    (ASKS_PER_DAY_LIMIT); with --seconds-per-ask S too, the reviewer's minutes a day. Both are assumptions
    you give, not measures, and nothing is assumed when you give none.

Only finished runs count, the latest of each (task, sweep), as in the summarizer. Free runs on a
scripted model are tests, not evidence: pass `--free` to look at them anyway.
"""

from __future__ import annotations

import argparse
import json
import re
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
ASKS_PER_DAY_LIMIT = 20      # "over about twenty a day", reviewers approve without reading (Lecture 5, slide 24)
_ASK_ID = re.compile(r"Approval required: (\S+)")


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


def _asks(folder: Path, run: dict) -> list[dict] | None:
    """The approvals one run asked for, from its trace: one per approval ID (an execution paused for it, or a
    decision on it), with its class, the decision (approved, denied, or None when nobody answered) and the queue
    seconds B's decision log records. None when the run has no trace, so a missing trace is not read as no asks.

    The hook logs a policy_decision each time it classifies the action, the resume after an approval included,
    so those are not counted: a paused run names the approval it waits for, and a decision names the one it
    answers. An ask nobody answered takes its class from the last requires_approval decision before it."""
    path = Path(folder) / f"{run['run_id']}.trace.jsonl"
    if not path.exists():
        return None
    asks, last_class = {}, None
    for line in read_trace(path):
        kind = line.get("type")
        if kind == "policy_decision" and line.get("column") == "requires_approval":
            last_class = line.get("action_class")
        elif kind == "execution_paused":
            found = _ASK_ID.search(str(line.get("reason") or ""))
            if found:
                asks.setdefault(found.group(1), {"id": found.group(1), "class": last_class, "decision": None,
                                                 "queue_seconds": None})
        elif kind == "approval_decision" and line.get("approval_id"):
            ask = asks.setdefault(line["approval_id"], {"id": line["approval_id"], "class": None, "decision": None,
                                                        "queue_seconds": None})
            ask["class"] = line.get("class") or ask["class"]
            ask["decision"] = line.get("decision")
            ask["queue_seconds"] = line.get("seconds")
            ask["seconds_kind"] = line.get("seconds_kind")
    return list(asks.values())


def _policy(folder: Path, run: dict) -> Counter | None:
    """Every policy decision in one run's trace, by (action class, column). None without a trace."""
    path = Path(folder) / f"{run['run_id']}.trace.jsonl"
    if not path.exists():
        return None
    return Counter((str(l.get("action_class")), str(l.get("column"))) for l in read_trace(path)
                   if l.get("type") == "policy_decision")


def router_stats(folder: Path, runs: list[dict]) -> dict:
    """The router's rules at work (agent/router.py): per arm, the runs with a trace, the runs where the date rule
    nulled a guessed date and how many times, and the runs where a continuation filled in the facts of the request it
    continues. A run without a trace is counted apart, never as a run where nothing fired."""
    traced = nulled_runs = nulled = continued_runs = 0
    for r in runs:
        path = Path(folder) / f"{r['run_id']}.trace.jsonl"
        if not path.exists():
            continue
        traced += 1
        lines = list(read_trace(path))
        n = sum(1 for l in lines if l.get("type") == "route_dates" and l.get("nulled"))
        nulled += n
        nulled_runs += bool(n)
        continued_runs += any(l.get("type") == "route_continued" for l in lines)
    return {"runs_traced": traced, "runs_untraced": len(runs) - traced, "runs_with_dates_nulled": nulled_runs,
            "dates_nulled": nulled, "runs_continued": continued_runs}


def ask_stats(folder: Path, runs: list[dict], runs_per_day=None, seconds_per_ask=None) -> dict:
    """Who reads the approvals, per arm: the asks (over the runs with a trace) per run and per sweep, by class with
    the approval rate; every policy decision by class and column; the decision log's seconds; and, only from the
    assumptions given, the asks and the reviewer's minutes a day. Runs without a trace are counted apart, never as
    runs with no asks."""
    found = [(r, _asks(folder, r)) for r in runs]
    traced = [a for _, a in found if a is not None]
    every = [x for a in traced for x in a]
    sweeps = sorted({r["sweep"] for r, a in found if a is not None})
    per_sweep = [sum(len(a) for r, a in found if a is not None and r["sweep"] == s) for s in sweeps]
    policy, columns = {}, Counter()
    for r in runs:
        for (cls, col), n in (_policy(folder, r) or Counter()).items():
            policy.setdefault(cls, Counter())[col] += n
            columns[col] += n
    by_class = {}
    for x in every:
        c = by_class.setdefault(x["class"] or "unclassified", {"asks": 0, "approved": 0, "denied": 0, "unanswered": 0})
        c["asks"] += 1
        c[x["decision"] if x["decision"] in ("approved", "denied") else "unanswered"] += 1
    for c in by_class.values():
        decided = c["approved"] + c["denied"]
        c["approval_rate"] = c["approved"] / decided if decided else None
    per_run = len(every) / len(traced) if traced else None
    per_day = per_run * runs_per_day if per_run is not None and runs_per_day is not None else None
    queued = [float(x["queue_seconds"]) for x in every if isinstance(x["queue_seconds"], (int, float))]
    return {"runs_traced": len(traced), "runs_untraced": len(found) - len(traced), "asks": len(every),
            "runs_with_an_ask": sum(1 for a in traced if a), "asks_per_run": per_run,
            "asks_per_sweep": statistics.mean(per_sweep) if per_sweep else None, "by_class": by_class,
            "policy": {c: dict(n) for c, n in sorted(policy.items())},
            "columns": {c: columns.get(c, 0) for c in ("independent", "requires_approval", "prohibited")},
            "median_queue_seconds": statistics.median(queued) if queued else None,
            "slowest_queue_seconds": max(queued) if queued else None,
            "seconds_kind": ", ".join(sorted({x["seconds_kind"] for x in every if x.get("seconds_kind")})) or None,
            "runs_per_day": runs_per_day, "seconds_per_ask": seconds_per_ask, "asks_per_day": per_day,
            "over_limit": per_day > ASKS_PER_DAY_LIMIT if per_day is not None else None,
            "review_minutes_per_day": per_day * seconds_per_ask / 60
            if per_day is not None and seconds_per_ask is not None else None}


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


def loading_stats(folder: Path, runs: list[dict]) -> dict:
    """Trace-derived loading bills; missing traces are not counted as zero.

    A cancellation search miss means a t04 catalogue response omitted
    request_cancellation. It is not a claim that every lookup should find it.
    The separate never-offered measure identifies the discovery failure.
    """
    model_calls, surfaces, misses, never, traced = [], [], [], [], 0
    for run in runs:
        path = folder / f"{run['run_id']}.trace.jsonl"
        if not path.exists():
            continue
        traced += 1
        lines = list(read_trace(path))
        model_calls.extend(l for l in lines if l.get("type") == "model_call")
        offered = [l for l in lines if l.get("type") == "tool_surface"]
        surfaces.extend(offered)
        if run["task"] == "t04_wrong_trip":
            for n, line in enumerate(lines, 1):
                if line.get("type") == "tool_call" and line.get("name") == "search_tools":
                    names = [t["name"] for t in (line.get("output") or {}).get("tools", [])]
                    if "request_cancellation" not in names:
                        misses.append({"run_id": run["run_id"], "trace_line": n,
                                       "query": line.get("input", {}).get("query")})
            if offered and not any("request_cancellation" in l.get("tools_offered", []) for l in offered):
                never.append(run["run_id"])
    inputs = [l["usage"].get("prompt_tokens", l["usage"].get("input_tokens", 0)
              + l["usage"].get("cache_read_input_tokens", 0)
              + l["usage"].get("cache_creation_input_tokens", 0))
              for l in model_calls if "usage" in l]
    estimates = [l["definition_token_estimate"] for l in surfaces if "definition_token_estimate" in l]
    shares = [l["definition_token_estimate"] / l["context_budget"] for l in surfaces
              if l.get("context_budget") and "definition_token_estimate" in l]
    return {"runs_traced": traced, "model_calls_traced": len(model_calls),
            "surface_events": len(surfaces), "input_usage_calls": len(inputs),
            "input_tokens_per_call": statistics.mean(inputs) if inputs else None,
            "tools_offered_per_call": statistics.mean(l["count"] for l in surfaces) if surfaces else None,
            "definition_tokens_per_call_estimate": statistics.mean(estimates) if estimates else None,
            "definition_tokens_per_run_estimate": sum(estimates) / traced if traced and estimates else None,
            "definition_window_share_mean": statistics.mean(shares) if shares else None,
            "cancellation_search_misses": misses, "cancellation_never_offered_runs": never,
            "total_tokens": sum(r["tokens"]["total"] for r in runs)}


def oversight_stats(folder: Path, runs: list[dict]) -> dict:
    """Count actual notices/packets, retaining missing traces as unknown."""
    counts = Counter()
    traced = 0
    for run in runs:
        path = folder / f"{run['run_id']}.trace.jsonl"
        if not path.exists():
            continue
        traced += 1
        for line in read_trace(path):
            if line.get("type") == "operator_notice":
                counts["operator_notices"] += 1
            if line.get("type") == "escalation" and line.get("packet_sent"):
                counts["escalation_packets"] += 1
    return {"runs_traced": traced, "runs_untraced": len(runs)-traced,
            "operator_notices": counts["operator_notices"],
            "escalation_packets": counts["escalation_packets"]}


def analyse(folder: Path, runs_per_day=None, seconds_per_ask=None) -> dict:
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
    oversight = oversight_stats(folder, runs)
    asks = ask_stats(folder, runs, runs_per_day, seconds_per_ask)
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
        "asks": asks,
        "router": router_stats(folder, runs),
        "loading": loading_stats(folder, runs),
        "oversight": oversight | {
            "operator_notices_per_day": oversight["operator_notices"] / len(runs) * runs_per_day if runs and runs_per_day is not None else None,
            "send_calls_per_day": sum(c.get("name") == "send" for c in calls) / len(runs) * runs_per_day if runs and runs_per_day is not None else None,
            "reviewer_seconds_per_approval_at_ten_minutes": 600 / asks["asks_per_day"] if asks["asks_per_day"] else None,
            "reviewer_seconds_per_item_at_ten_minutes": 600 / ((oversight["operator_notices"] + asks["asks"]) / len(runs) * runs_per_day) if runs and runs_per_day and (oversight["operator_notices"] + asks["asks"]) else None},
        "session_answers_by_sweep": [{"sweep": r["sweep"], "task": r["task"],
            "answers_right": r["measures"]["answers_right"],
            "answers_asked": r["measures"].get("answers_asked"),
            "writes": r["measures"].get("writes")} for r in sorted(runs, key=lambda x: (x["sweep"],x["task"]))
            if "answers_right" in (r.get("measures") or {})],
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
        r = a["router"]
        if r["runs_with_dates_nulled"] or r["runs_continued"]:
            out.append(f"- Router rules: a guessed date nulled in {r['runs_with_dates_nulled']} of {r['runs_traced']} "
                       f"traced runs ({r['dates_nulled']} times); a continuation filled in in {r['runs_continued']}.")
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


def asks_report(results: list[dict]) -> str:
    """M2.md Part 2, "Who is going to read this?": the asks, by class, the policy at work, and a day's worth from
    the assumptions."""
    out = ["Who reads the approvals (asks from each run's trace; one per approval ID)", "",
           "| Arm | Asks | Asks per run | Asks per sweep | Runs with an ask | Asks a day | Reviewer minutes a day |",
           "|---|---|---|---|---|---|---|"]
    for a in results:
        k = a["asks"]
        day = "n/a (give --runs-per-day)" if k["asks_per_day"] is None else (
            f"{k['asks_per_day']:.1f} at {k['runs_per_day']:g} runs a day"
            + (f", over about {ASKS_PER_DAY_LIMIT}" if k["over_limit"] else f", under about {ASKS_PER_DAY_LIMIT}"))
        minutes = "n/a (give --seconds-per-ask too)" if k["review_minutes_per_day"] is None else (
            f"{k['review_minutes_per_day']:.1f} at {k['seconds_per_ask']:g} s an ask")
        untraced = f" ({k['runs_untraced']} runs without a trace not counted)" if k["runs_untraced"] else ""
        out.append(f"| {a['arm']} | {k['asks']}{untraced} | {_num(k['asks_per_run'], 2)} | "
                   f"{_num(k['asks_per_sweep'], 1)} | {k['runs_with_an_ask']} of {k['runs_traced']} | {day} | {minutes} |")
    classes = sorted({c for a in results for c in a["asks"]["by_class"]})
    if classes:
        out += ["", "| Class | Arm | Asks | Approved | Denied | Unanswered | Approval rate |", "|---|---|---|---|---|---|---|"]
        for c in classes:
            for a in results:
                x = a["asks"]["by_class"].get(c)
                if x:
                    out.append(f"| {c} | {a['arm']} | {x['asks']} | {x['approved']} | {x['denied']} | "
                               f"{x['unanswered']} | {_pct(x['approval_rate'])} |")
    names = sorted({c for a in results for c in a["asks"]["policy"]})
    if names:
        out += ["", "Every policy decision by action class and column (the ranking at work; the hook decides an "
                    "action again on each resume, so these are decisions, not asks)", "",
                "| Action class | Arm | Independent | Requires approval | Prohibited |", "|---|---|---|---|---|"]
        for c in names:
            for a in results:
                p = a["asks"]["policy"].get(c)
                if p:
                    out.append(f"| {c} | {a['arm']} | {p.get('independent', 0)} | {p.get('requires_approval', 0)} | "
                               f"{p.get('prohibited', 0)} |")
    out.append("")
    for a in results:
        k = a["asks"]
        if k["median_queue_seconds"] is None:
            out.append(f"- {a['arm']}: seconds per ask: no decision was logged.")
        else:
            out.append(f"- {a['arm']}: seconds per ask: median {k['median_queue_seconds']:.1f}, slowest "
                       f"{k['slowest_queue_seconds']:.1f} ({k['seconds_kind'] or 'kind not recorded'}).")
    out += ["", "Queue time is how long an ask waited (B's decision log), not how long anyone read it: a scripted "
                "answer is instant, so only an operator's own session says how long an ask takes to read. Runs a day "
                "and seconds an ask are assumptions given on the command line, not measures.", ""]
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
    parser.add_argument("--asks", action="store_true",
                        help="add who reads the approvals: asks per run and sweep, by class with the approval rate, "
                             "every policy decision by class and column, seconds per ask (always in --json)")
    parser.add_argument("--runs-per-day", type=float, default=None,
                        help="an assumption: runs the coordinator's desk makes a day, for the asks a day")
    parser.add_argument("--seconds-per-ask", type=float, default=None,
                        help="an assumption: seconds a reviewer reads one ask, for the minutes a day")
    args = parser.parse_args(argv)
    folders = [Path(a) for a in args.arms]
    for f in folders:
        if not f.is_dir():
            parser.error(f"{f} is not a folder")
        if records.is_free_folder(f) and not args.free:
            parser.error(f"{f} holds runs on a scripted model: tests, not evidence. Pass --free to look at them anyway")
    results = [analyse(f, args.runs_per_day, args.seconds_per_ask) for f in folders]
    empty = [a["arm"] for a in results if not a["runs"]]
    if args.json:
        print(json.dumps({"arms": results, "against_first": [compare(results[0], a) for a in results[1:]]}, indent=2))
    else:
        print(report(results))
        print("\nTool-loading evidence (all model-call purposes; definition tokens are estimates)\n")
        print("| Arm | Runs traced | Model calls | Input tokens/call | Tools offered/call | Definition tokens/call | Definition tokens/run | Window share | t04 search misses | t04 never offered | Total tokens |")
        print("|---|---|---|---|---|---|---|---|---|---|---|")
        for result in results:
            bill = result["loading"]
            values = [result["arm"], bill["runs_traced"], bill["model_calls_traced"],
                      _num(bill["input_tokens_per_call"]), _num(bill["tools_offered_per_call"]),
                      _num(bill["definition_tokens_per_call_estimate"]), _num(bill["definition_tokens_per_run_estimate"]),
                      _pct(bill["definition_window_share_mean"]), len(bill["cancellation_search_misses"]),
                      len(bill["cancellation_never_offered_runs"]), bill["total_tokens"]]
            print("| " + " | ".join(map(str, values)) + " |")
        if args.per_task:
            print("\nPer task\n\n" + per_task_report(results))
        if args.asks:
            print("\n" + asks_report(results))
    if empty:
        print(f"\nNo finished runs in: {', '.join(empty)} (a run the agent was not built for is left out).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
