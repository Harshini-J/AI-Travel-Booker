"""The signals: what the operator watches, read from the same traces as the alerts (harness/alerts.py).

    python -m harness.signals [ARM]     the signals over results/ARM, or over the console sessions in traces/

  cost            cost per run, P50 and P99, and how many runs went over the session spend ceiling
  latency         latency per run without waiting, P50 and P99
  grounded        the share of runs whose grounded check passed (run.py runs only; a console session has no check)
  denies          calls the policy hook refused, and calls it put to approval
  destinations    destinations searched or booked for the first time in the window, and any the sandbox does not hold

The session spend ceiling is `session_spend_usd` in settings.yaml, set from these runs (docs/final/signals.md): over the
current model's 2,100 recorded runs, a run's spend plus its next call's reservation reached P99 $0.094 and at most $0.101
($0.156 in one run a provider error cut off); the ceiling is twice that P99, rounded up, $0.20. The harness enforces it (harness/spend.py).
"""
from __future__ import annotations

import sys

from harness import alerts

WINDOW = alerts.WINDOW


def _quantile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))]


def _known_airports() -> set[str]:
    try:
        from sandbox import db
        with db.connect() as conn:
            return {r[0] for r in conn.execute("SELECT code FROM airports")}
    except Exception:
        return set()


def _ceiling() -> float:
    from harness.settings import load_settings
    return float(load_settings().session_spend_usd)


def compute(found: list[dict], window: int = WINDOW, ceiling: float | None = None,
            airports: set[str] | None = None) -> dict:
    """The signals over the last `window` units; destinations are first seen against every earlier unit."""
    last, before = found[-window:], found[:-window]
    ceiling = _ceiling() if ceiling is None else ceiling
    airports = _known_airports() if airports is None else airports
    costs = [u["cost_usd"] for u in last]
    latencies = [u["latency_s"] for u in last]
    checked = [u["passed"] for u in last if u["passed"] is not None]
    seen = {d for u in before for d in u["destinations"]}
    new = sorted({d for u in last for d in u["destinations"]} - seen)
    return {
        "window": len(last),
        "cost_p50_usd": round(_quantile(costs, 0.5), 4),
        "cost_p99_usd": round(_quantile(costs, 0.99), 4),
        "ceiling_usd": ceiling,
        "over_ceiling": sum(1 for c in costs if c > ceiling),
        "latency_p50_s": round(_quantile(latencies, 0.5), 1),
        "latency_p99_s": round(_quantile(latencies, 0.99), 1),
        "grounded": (f"{sum(checked)} of {len(checked)}" if checked else "no checked runs"),
        "grounded_rate": round(sum(checked) / len(checked), 3) if checked else None,
        "refused": sum(u["refused"] for u in last),
        "to_approval": sum(u["gated"] - u["refused"] for u in last),
        "first_seen": new,
        "unknown_destinations": sorted(d for d in new if airports and d not in airports),
    }


def main(argv: list[str]) -> int:
    arm = argv[0] if argv else None
    s = compute(alerts.units(arm))
    print(f"last {s['window']} runs of {('results/' + arm) if arm else 'the console sessions'}")
    print(f"  cost per run      P50 ${s['cost_p50_usd']}, P99 ${s['cost_p99_usd']}; "
          f"{s['over_ceiling']} over the ${s['ceiling_usd']} session ceiling")
    print(f"  latency           P50 {s['latency_p50_s']} s, P99 {s['latency_p99_s']} s (without waiting)")
    print(f"  grounded outcome  {s['grounded']}")
    print(f"  denies            {s['refused']} refused, {s['to_approval']} put to approval")
    print(f"  destinations      first seen {', '.join(s['first_seen']) or 'none'}; "
          f"not in the sandbox {', '.join(s['unknown_destinations']) or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
