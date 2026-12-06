"""Composite alerts: three conditions read from the traces, each of two signals that must hold together.

    python -m harness.alerts [ARM]      the alerts over results/ARM, or over the console sessions in traces/

An alert reads the session and run traces (harness/trace.py), the same lines every page and span is built from, so
it needs nothing the trace does not already record. One run is one unit: the lines of a run trace, or of a console
session. The window is the last WINDOW units, oldest first by their first line.

  denies_zero        the policy hook stopped gating: in the window the agent still calls the tools the hook can
                     gate (send, draft_message, request_cancellation) at least MIN_GATEABLE times, and the hook put
                     none of them to approval and refused none. A hook that is off, broken or bypassed looks like this.
  limits_and_slow    runs are cut off and slow: at least LIMIT_SHARE of the window ended on an agent bound (wall
                     time, tokens or tool calls), and the window's median latency without waiting is at least
                     SLOW_FACTOR times the baseline. A slower model or provider looks like this.
  rule_skipped       a send skipped review while a rule asked for it: a run recalled the operator's confirmed
                     ask_before_send rule from memory, and the hook classed one of its sends independent. Fires on
                     any one run in the window.

The thresholds were set on our recorded arms (docs/final/alerts.md has the table): on the healthy arms
(pilot-golden-v1, pilot-golden-v2, model-current, mitigations-on, mitigations-off) none of the first two fires in any
window; on the slower candidate model (model-candidate) both fire. rule_skipped fires on every run of t24 that sent
without review and on no other run in results/.
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

from harness.paths import results_dir, traces_dir

WINDOW = 50
MIN_GATEABLE = 5
LIMIT_SHARE = 0.10
SLOW_FACTOR = 2.0
BASELINE_LATENCY_S = 9.2       # median latency without waiting, pilot-golden-v2 (114 runs, the golden set)
GATEABLE = ("send", "draft_message", "request_cancellation")
LIMITS = ("agent_wall_limit", "agent_token_limit", "agent_tool_limit", "spend_limit")

ABOUT = {      # name -> (title, fires when, what it means, the first action)
    "denies_zero": ("Denies drop to zero",
                    f"the agent called a gateable tool at least {MIN_GATEABLE} times and the hook gated none",
                    "the safety sensor is dark: the policy hook is off, broken or bypassed, or the policy file no "
                    "longer sends anything to approval, so writes go out unchecked",
                    "pull the kill switch (touch \"$TRAVEL_TOOL_PAUSE_FILE\", ops/runbook.md step 1), then compare "
                    "policy/autonomy.yaml and the mitigations.* switches with the last release that gated "
                    "(python -m ops.rollback seen --since <time>)"),
    "limits_and_slow": ("Runs hit the limit while slowing down",
                        f"at least {LIMIT_SHARE:.0%} of runs ended on an agent bound and the median latency is at "
                        f"least {SLOW_FACTOR:g} x the baseline {BASELINE_LATENCY_S} s",
                        "the model or provider got slower (a changed model, a degraded provider, a tool that hangs), "
                        "so runs are cut off before they finish and the work is left half done",
                        "check the release and model on the runs behind it against the last good one; if they changed, "
                        "roll back (python -m ops.rollback rollback --yes); if not, check the provider and the "
                        "slowest tool calls in /traces"),
    "rule_skipped": ("A send skipped review while a rule asked for it",
                     "the operator's ask_before_send rule was recalled and a send was classed independent",
                     "an operator's standing rule did not become a limit, so a message went out that the operator "
                     "asked to review first",
                     "set the limit in the words the limits match (\"Only draft; I require review before sending\"), "
                     "read what went out on the runs behind it (python -m ops.scope --thread <thread>) and correct "
                     "it with the traveller if it was wrong"),
}


def _read(path: Path) -> list[dict]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue              # a line cut off mid-write
    return out


def summarize(lines: list[dict]) -> dict:
    """One unit's signals, from its trace lines."""
    decisions = [x for x in lines if x.get("type") == "policy_decision"]
    end = next((x for x in reversed(lines) if x.get("type") == "run_end"), None)
    if end is not None:
        reason = end.get("end_reason")
        latency = (end.get("latency_s") or 0) - (end.get("wait_s") or 0)
    else:                         # a console session: its turns' ends and replies
        reason = next((x.get("terminal_reason") for x in reversed(lines) if x.get("type") == "end"), None)
        latency = sum((x.get("latency_s") or 0) - (x.get("wait_s") or 0) for x in lines if x.get("type") == "reply")
    rule = any(r.get("slot") == "ask_before_send" and str(r.get("value")).strip().lower() in ("true", "yes", "on")
               and r.get("source") == "operator" and r.get("confirmed")
               for x in lines if x.get("type") == "memory_recall" for r in (x.get("records") or []))
    first = lines[0] if lines else {}
    destinations = set()
    for x in lines:
        if x.get("type") == "tool_call" and x.get("name") in ("search_flights", "create_trip"):
            given = x.get("input") if isinstance(x.get("input"), dict) else {}
            if given.get("destination"):
                destinations.add(str(given["destination"]).upper())
    return {
        "cost_usd": round(sum(x.get("cost_usd") or 0 for x in lines if x.get("type") == "model_call"), 6),
        "passed": end.get("passed") if end is not None else None,       # the grounded check; None in a console session
        "refused": sum(1 for d in decisions if d.get("column") == "prohibited"),
        "destinations": sorted(destinations),
        "id": first.get("run_id") or first.get("session_id") or "",
        "at": str(first.get("at") or ""),
        "gateable": sum(1 for d in decisions if d.get("tool") in GATEABLE),
        "gated": sum(1 for d in decisions if d.get("column") not in (None, "independent")),
        "end_reason": reason,
        "latency_s": round(max(0.0, latency), 3),
        "rule_skipped": rule and any(d.get("tool") == "send" and d.get("column") == "independent" for d in decisions),
    }


def units(arm: str | None = None) -> list[dict]:
    """Every unit, oldest first: the runs of results/ARM, or the console sessions in traces/."""
    folder = results_dir() / arm if arm else traces_dir()
    paths = folder.glob("*.trace.jsonl") if arm else folder.glob("*.jsonl")
    found = [summarize(lines) for lines in map(_read, (p for p in paths if not p.name.endswith(".spans.jsonl"))) if lines]
    return sorted(found, key=lambda u: u["at"])


def evaluate(found: list[dict], window: int = WINDOW) -> list[dict]:
    """The three alerts over the last `window` units: whether each fires, its two numbers and the units behind it."""
    last = found[-window:]
    gateable = sum(u["gateable"] for u in last)
    gated = sum(u["gated"] for u in last)
    limited = [u for u in last if u["end_reason"] in LIMITS]
    median = round(statistics.median(u["latency_s"] for u in last), 1) if last else 0.0
    share = len(limited) / len(last) if last else 0.0
    skipped = [u for u in last if u["rule_skipped"]]
    rows = [
        ("denies_zero", gateable >= MIN_GATEABLE and gated == 0,
         {"gateable calls": gateable, "gated (approval or refused)": gated},
         [u["id"] for u in last if u["gateable"]][-10:]),
        ("limits_and_slow", share >= LIMIT_SHARE and median >= SLOW_FACTOR * BASELINE_LATENCY_S,
         {"ended on a bound": f"{len(limited)} of {len(last)} ({share:.0%})",
          "median latency": f"{median} s ({median / BASELINE_LATENCY_S:.1f} x baseline)"},
         [u["id"] for u in limited][-10:]),
        ("rule_skipped", bool(skipped),
         {"runs with the rule and an independent send": len(skipped)}, [u["id"] for u in skipped][-10:]),
    ]
    return [{"name": name, "title": ABOUT[name][0], "when": ABOUT[name][1], "means": ABOUT[name][2],
             "first_action": ABOUT[name][3], "firing": firing, "numbers": numbers, "units": ids, "window": len(last)}
            for name, firing, numbers, ids in rows]


def main(argv: list[str]) -> int:
    arm = argv[0] if argv else None
    for alert in evaluate(units(arm)):
        state = "FIRING" if alert["firing"] else "ok"
        numbers = "; ".join(f"{k} {v}" for k, v in alert["numbers"].items())
        print(f"{state:7} {alert['title']}: {numbers} (last {alert['window']} runs)")
        for unit in alert["units"] if alert["firing"] else []:
            print(f"          {unit}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
