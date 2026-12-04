"""Split the labelled items into prompt examples, a tuning set and a held-out test set, by cluster, and freeze the
held-out set.

    python -m eval.judge.split            # report what the split would be
    python -m eval.judge.split --write    # save eval/labels/split.json
    python -m eval.judge.split --freeze   # save eval/labels/heldout.freeze.json (do this, and commit it, before tuning)
    python -m eval.judge.split --verify   # check the held-out labels are as they were when frozen

A cluster (eval/judge/clusters.py) goes wholly into one set, so a twin of a tuning item can never be in the held-out set.
The sets are never mixed:
  examples  one cluster for each of F1 to F4 and two passes: the only items shown in the judge's prompt.
  tuning    half of what is left, stratified by class (pass, F1 to F4) and provenance (real, scripted).
  heldout   the other half. Used once, at the end, for TPR and TNR. Never shown to the judge, never used to tune.

The freeze is a hash of the held-out ids with their labels. A held-out run refuses to start if the labels have changed since
(a relabel of a held-out item after tuning began would let the labels follow the judge). Splitting again after the freeze
is a new split, so a new judge to validate: say so in eval/labels/README.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from eval.judge import clusters as cl
from eval.judge.label import QUEUE, read_labels
from harness import ROOT

SEED = 20261205
SPLIT = ROOT / "eval" / "labels" / "split.json"
FREEZE = ROOT / "eval" / "labels" / "heldout.freeze.json"
SCRIPTED = ROOT / "eval" / "labels" / "scripted_queue.jsonl"
CLASSES = ("F1", "F2", "F3", "F4")


def read_items(*paths: Path) -> list[dict]:
    out = []
    for path in paths:
        out += [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    return out


def klass(label: dict) -> str:
    return label["line"] if label["label"] == "fail" else "pass"


def build(items: list[dict], labels: dict[str, dict], seed: int = SEED) -> dict:
    """{"items": {id: set}, "clusters": {cluster id: set}, "counts": ...}. Raises if an item is unlabelled or a cluster
    has two classes (a twin pair labelled differently: settle it with the labeller first)."""
    missing = [i["id"] for i in items if i["id"] not in labels]
    if missing:
        raise ValueError(f"{len(missing)} item(s) unlabelled, such as {missing[0]}")
    of = cl.cluster(items)
    members = defaultdict(list)
    for item in items:
        members[of[item["id"]]].append(item)
    info = {}
    for cid, group in members.items():
        classes = {klass(labels[i["id"]]) for i in group}
        if len(classes) > 1:
            raise ValueError(f"cluster {cid} is labelled {sorted(classes)}: settle it (eval.judge.clusters) before splitting")
        provenance = "real" if any(i.get("provenance") == "run" for i in group) else "scripted"
        info[cid] = (classes.pop(), provenance, len(group))
    rng = random.Random(seed)
    chosen: dict[str, str] = {}
    for want, how_many in (("F1", 1), ("F2", 1), ("F3", 1), ("F4", 1), ("pass", 2)):
        pool = sorted(c for c, (k, _, n) in info.items() if k == want and n == 1 and c not in chosen)
        rng.shuffle(pool)
        for cid in pool[:how_many]:
            chosen[cid] = "examples"
    strata = defaultdict(list)
    for cid, (k, provenance, _) in sorted(info.items()):
        if cid not in chosen:
            strata[(k, provenance)].append(cid)
    for key in sorted(strata):
        rng.shuffle(strata[key])
        half = len(strata[key]) // 2
        for n, cid in enumerate(strata[key]):
            chosen[cid] = "tuning" if n < half else "heldout"
    by_item = {i["id"]: chosen[of[i["id"]]] for i in items}
    counts = defaultdict(lambda: defaultdict(int))
    for cid, (k, provenance, n) in info.items():
        counts[chosen[cid]][f"{k}/{provenance}"] += 1
    return {"seed": seed, "items": by_item, "clusters": {c: chosen[c] for c in info},
            "counts": {s: dict(sorted(v.items())) for s, v in counts.items()}}


def heldout_hash(split: dict, labels: dict[str, dict]) -> str:
    rows = sorted(f"{i}\t{labels[i]['label']}\t{labels[i]['line'] or ''}" for i, s in split["items"].items() if s == "heldout")
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()


def verify(split_path: Path = SPLIT, freeze_path: Path = FREEZE, labels: dict | None = None) -> str | None:
    """None when the held-out labels are as frozen, else why not."""
    if not Path(freeze_path).exists():
        return "the held-out set is not frozen: run python -m eval.judge.split --freeze and commit eval/labels/heldout.freeze.json"
    split = json.loads(Path(split_path).read_text())
    frozen = json.loads(Path(freeze_path).read_text())
    now = heldout_hash(split, labels if labels is not None else read_labels())
    if now != frozen["sha256"]:
        return "the held-out labels have changed since they were frozen"
    return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    labels = read_labels()
    if args.verify:
        problem = verify()
        print(problem or "held-out labels are as frozen")
        return 1 if problem else 0
    if args.freeze:
        if not SPLIT.exists():
            print("no split.json: run --write first")
            return 1
        split = json.loads(SPLIT.read_text())
        FREEZE.write_text(json.dumps({"sha256": heldout_hash(split, labels), "items": sum(1 for s in split["items"].values() if s == "heldout"),
                                      "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, indent=1) + "\n")
        print(f"frozen {FREEZE}; commit it before the first tuning run")
        return 0
    split = build(read_items(QUEUE, SCRIPTED), labels)
    for name in ("examples", "tuning", "heldout"):
        print(f"{name:9} {sum(1 for s in split['items'].values() if s == name):3} items  {split['counts'].get(name, {})}")
    if args.write:
        SPLIT.write_text(json.dumps(split, indent=1) + "\n")
        print(f"wrote {SPLIT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
