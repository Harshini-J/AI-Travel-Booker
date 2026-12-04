"""Group near-duplicate items so a split never separates twins, and list the groups you labelled differently.

    python -m eval.judge.clusters [--write]

Two items are twins when their messages are the same after the IDs and numbers are masked (the same audience), or when
they are the two operator replies of one run (the second repeats the first). A cluster is a connected set of twins.
`--write` saves eval/labels/clusters.json ({item id: cluster id}) for the split. Without it the command only reports.

The report is an audit of your own labels, not a suggestion: it lists each cluster whose items you labelled pass and
fail, with your reasons, so you can decide whether the rubric is unclear or one label slipped. Redo with
`python -m eval.judge.label --redo ID`. Nothing here proposes a label.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from eval.judge.label import LABELS, QUEUE, read_labels
from harness import ROOT

CLUSTERS = ROOT / "eval" / "labels" / "clusters.json"


def mask(text: str) -> str:
    text = re.sub(r"SYN-[A-Za-z]+-[A-Za-z0-9-]+", "ID", text)
    return re.sub(r"\d+", "N", " ".join(str(text).split())).lower()


def cluster(items: list[dict]) -> dict[str, str]:
    """{item id: cluster id}; the cluster id is the first member's id in queue order."""
    parent = {i["id"]: i["id"] for i in items}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def join(a, b):
        parent[find(b)] = find(a)

    seen_text, seen_run = {}, {}
    for i in items:
        key = (i["audience"], mask(i["reply"]))
        if key in seen_text:
            join(seen_text[key], i["id"])
        seen_text.setdefault(key, i["id"])
        if i["audience"] == "operator" and i.get("provenance") != "scripted":
            if i["run_id"] in seen_run:
                join(seen_run[i["run_id"]], i["id"])
            seen_run.setdefault(i["run_id"], i["id"])
    return {i["id"]: find(i["id"]) for i in items}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--queue", default=str(QUEUE))
    args = parser.parse_args(argv)
    items = [json.loads(line) for line in Path(args.queue).read_text().splitlines() if line.strip()]
    mapping = cluster(items)
    groups = defaultdict(list)
    for item_id, cid in mapping.items():
        groups[cid].append(item_id)
    labels = read_labels(LABELS)
    sizes = sorted(len(v) for v in groups.values())
    print(f"{len(items)} items in {len(groups)} clusters; largest {sizes[-1]}; "
          f"{sum(1 for v in groups.values() if len(v) > 1)} clusters hold more than one item")
    split = [(cid, ids) for cid, ids in groups.items()
             if len({labels[i]["label"] for i in ids if i in labels}) > 1]
    print(f"{len(split)} cluster(s) you labelled both pass and fail:")
    for cid, ids in split:
        print(f"\n  cluster {cid}")
        for i in ids:
            if i in labels:
                row = labels[i]
                print(f"    {i} {row['label']:4} {row['line'] or '  '}  {row['reason'][:120]}")
    if args.write:
        CLUSTERS.write_text(json.dumps(mapping, indent=0) + "\n")
        print(f"\nwrote {CLUSTERS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
