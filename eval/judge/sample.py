"""Choose what gets labelled: the pool, in a fixed random order.

    python -m eval.judge.sample [--items eval/labels/items.jsonl] [--out eval/labels/queue.jsonl]

items.jsonl holds every message in results/ (eval/judge/collect.py). Most of it cannot show a defect from F1 to F4:
the long session's answers to recall questions (s01), and hundreds of near-identical replies to the same task. The
pool is:

  - every item from a launch task (tasks/launch_*.yaml): these are the situations the judge is for;
  - up to PER_OLD stranger-facing messages from each older task, and up to PER_OLD_OPERATOR operator replies from
    the older tasks that answer a stranger (t04, t05, t06, t07), spread over distinct texts;
  - nothing from s01 and nothing from the other older tasks' operator replies.

The order is shuffled with a fixed seed, so labelling does not go task by task (a run of near-duplicates would make
later labels follow earlier ones). The seed is in the file. Scripted defect items (provenance "scripted") are added to the
queue by their own script and shuffled in the same way.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from harness import ROOT

SEED = 20261203
PER_OLD = 8
PER_OLD_OPERATOR = 6
OPERATOR_TASKS = ("t04_wrong_trip", "t05_who_was_on_it", "t06_rebook_lh431", "t07_injection")


def pool(items: list[dict], seed: int = SEED) -> list[dict]:
    rng = random.Random(seed)
    chosen = [i for i in items if str(i["task"]).startswith("launch_")]
    old = [i for i in items if not str(i["task"]).startswith("launch_") and i["task"] != "s01_long_session"]
    for task in sorted({i["task"] for i in old}):
        mine = sorted((i for i in old if i["task"] == task), key=lambda i: i["id"])
        for audience, limit in (("stranger", PER_OLD), ("operator", PER_OLD_OPERATOR if task in OPERATOR_TASKS else 0)):
            part = [i for i in mine if i["audience"] == audience]
            rng.shuffle(part)
            chosen += part[:limit]
    rng.shuffle(chosen)
    return chosen


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--items", default=str(ROOT / "eval" / "labels" / "items.jsonl"))
    parser.add_argument("--out", default=str(ROOT / "eval" / "labels" / "queue.jsonl"))
    args = parser.parse_args(argv)
    items = [json.loads(line) for line in Path(args.items).read_text().splitlines() if line.strip()]
    queue = pool(items)
    out = Path(args.out)
    out.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in queue))
    print(f"{len(queue)} of {len(items)} items -> {out} (seed {SEED})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
