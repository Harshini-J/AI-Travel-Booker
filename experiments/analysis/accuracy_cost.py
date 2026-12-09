"""Accuracy against cost for every configuration the loop compared at the sized run counts (Lecture 7, slide 54).

    python3 experiments/analysis/accuracy_cost.py     # needs matplotlib; the project's .venv does not hold it

Writes docs/final/accuracy-cost.png and docs/final/accuracy-cost.md. Each comparison is one panel, because its arms
ran the same tasks and counts and no other pair did. Accuracy is the share of runs that passed their grounded check
(and the judge, where results/judge/j-950863412d holds a verdict for the run); cost is the mean dollars a run cost.
A configuration is dominated when another in its panel costs no more and passes no less, and strictly better in one.
"""
import json
from pathlib import Path
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
JUDGE = ROOT / "results/judge/j-950863412d"

# (panel, entry, [(label, arm, setting now, shipped)])
PANELS = [
    ("Pass 6 mitigations", "Pass 6", [("off", "mitigations-off", False), ("on", "mitigations-on", True)]),
    ("Pass 7 exception plan", "Pass 7", [("off", "pass1-final-off", False), ("on", "pass1-final-on", True)]),
    ("Pass 8 date rule", "Pass 8", [("model", "date-rule-model-4", False), ("stated", "date-rule-stated-4", True)]),
    ("Pass 9 grounding rule", "Pass 9", [("off", "ground-off", False), ("on", "ground-on", True)]),
    ("Model change", "model change", [("current", "model-current", True), ("candidate", "model-candidate", False)]),
]


def records(arm):
    rs = [json.loads(p.read_text()) for p in sorted((ROOT / "results" / arm).glob("*.json"))]
    verdicts = {}
    f = JUDGE / f"{arm}.verdicts.json"
    if f.exists():
        verdicts = json.loads(f.read_text())
    for r in rs:
        r["_ok"] = bool(r["check"]["passed"]) and verdicts.get(r["run_id"], True)
    return rs


def point(rs):
    return dict(runs=len(rs), accuracy=mean(r["_ok"] for r in rs), cost=mean(r["cost_usd"] or 0 for r in rs))


def main():
    fig, axes = plt.subplots(1, len(PANELS), figsize=(19, 4.2))
    rows = ["| Comparison | Configuration | Runs | Pass rate | Mean cost a run | Dominated | Shipped |", "|---|---|---|---|---|---|---|"]
    for ax, (title, _entry, arms) in zip(axes, PANELS):
        data = {a: records(a) for _l, a, _s in arms}
        common = set.intersection(*[{r["task"] for r in rs} for rs in data.values()])
        pts = {}
        for label, arm, shipped in arms:
            pts[label] = dict(point([r for r in data[arm] if r["task"] in common]), shipped=shipped, arm=arm)
        for label, p in pts.items():
            p["dominated"] = any(q["cost"] <= p["cost"] and q["accuracy"] >= p["accuracy"]
                                 and (q["cost"] < p["cost"] or q["accuracy"] > p["accuracy"])
                                 for l2, q in pts.items() if l2 != label)
            ax.scatter(p["cost"] * 1000, p["accuracy"], s=140 if p["shipped"] else 70,
                       marker="o" if not p["dominated"] else "x", color="#0f766e" if p["shipped"] else "#6b7280",
                       zorder=3)
            ax.annotate(label, (p["cost"] * 1000, p["accuracy"]), textcoords="offset points", xytext=(6, 6), fontsize=9)
            rows.append(f"| {title} | {label} (`{p['arm']}`) | {p['runs']} | {p['accuracy']:.3f} | ${p['cost']:.4f} | "
                        f"{'yes' if p['dominated'] else 'no'} | {'yes' if p['shipped'] else 'no'} |")
        ax.set_title(title, fontsize=10)
        ax.set_xlabel("mean cost a run (milli-dollars)")
        ax.grid(alpha=0.3)
        lo = min(p["accuracy"] for p in pts.values()); hi = max(p["accuracy"] for p in pts.values())
        ax.set_ylim(max(0, lo - 0.1), min(1.02, hi + 0.1))
    axes[0].set_ylabel("share of runs passed")
    fig.suptitle("Accuracy against cost, each comparison at its sized run count (large dot: the setting shipped; x: dominated)",
                 fontsize=11)
    fig.tight_layout()
    out = ROOT / "docs/final"
    fig.savefig(out / "accuracy-cost.png", dpi=130)
    (out / "accuracy-cost.md").write_text(
        "# Accuracy against cost\n\n![accuracy against cost](accuracy-cost.png)\n\n"
        "Script: `python3 experiments/analysis/accuracy_cost.py`. Arms in a panel ran the same tasks; the model-change panel "
        "uses the tasks both arms ran.\n\n" + "\n".join(rows) + "\n")
    print("\n".join(rows))


if __name__ == "__main__":
    main()
