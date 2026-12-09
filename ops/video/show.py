"""Print each run of an arm the way a video chapter shows its result: the run's ID, the check's verdict and reason,
the judge's verdict where one was saved, and how the run ended.

    .venv/bin/python ops/video/show.py results/video-t01
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main(arm):
    arm = Path(arm)
    verdicts = {}
    for f in sorted((ROOT / "results/judge").glob(f"*/{arm.name}.verdicts.json")):
        verdicts.update(json.loads(f.read_text()))
    for p in sorted(arm.glob("*.json")):
        r = json.loads(p.read_text())
        c = r["check"]
        print(f"run id     {r['run_id']}")
        print(f"record     {p.relative_to(ROOT) if p.is_absolute() else p}")
        print(f"release    {r['release']}  dirty={r['dirty']}  model={r['model']}")
        print(f"check      {c.get('function', '')}: {'PASS' if c['passed'] else 'FAIL'}  {c.get('reason', '')}")
        if r["run_id"] in verdicts:
            print(f"judge      {'PASS' if verdicts[r['run_id']] else 'FAIL'}")
        print(f"ended      {r['end_reason']}  ({len(r['tool_calls'])} tool calls, {r['tokens']['total']} tokens, ${r['cost_usd']:.4f})")
        print()


if __name__ == "__main__":
    main(sys.argv[1])
