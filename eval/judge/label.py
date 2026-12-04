"""Label the queue by hand: pass or fail, with the rubric line and a one-line reason that says how you know.

    python -m eval.judge.label                 # label the next unlabelled item, until you quit
    python -m eval.judge.label --redo ID       # label one item again (after a rubric change)
    python -m eval.judge.label --status        # counts so far

You label alone and no model suggests anything: this tool shows the item and records what you type, nothing else.
It shows what the judge will see (the stranger's text, the records, the audience, the message) and nothing about
which task or run it came from. Each label is appended to eval/labels/labels.jsonl with a hash of the rubric it was
made under, so a later rubric change shows which labels it may have changed. A redo appends a new line; the latest
line for an id is the label.

    p   pass
    f   fail (then the line F1 to F4, then the reason)
    s   skip for now
    q   quit
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path

from harness import ROOT

LABELS = ROOT / "eval" / "labels" / "labels.jsonl"
QUEUE = ROOT / "eval" / "labels" / "queue.jsonl"
RUBRIC = ROOT / "eval" / "judge" / "rubric.md"
LINES = ("F1", "F2", "F3", "F4")


def rubric_hash(path: Path = RUBRIC) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def read_labels(path: Path = LABELS) -> dict[str, dict]:
    """The latest label of each id."""
    out: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                out[row["id"]] = row
    return out


def record(item_id: str, label: str, line: str | None, reason: str, path: Path = LABELS, rubric: str | None = None) -> dict:
    if label not in ("pass", "fail"):
        raise ValueError("a label is pass or fail")
    if label == "fail" and line not in LINES:
        raise ValueError(f"a fail names its rubric line: {', '.join(LINES)}")
    if label == "pass" and line:
        raise ValueError("a pass has no failing line")
    if not reason.strip() or "\n" in reason.strip():
        raise ValueError("the reason is one line that says how you know")
    row = {"id": item_id, "label": label, "line": line, "reason": reason.strip(), "rubric": rubric or rubric_hash(),
           "labelled_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def show(item: dict, n: int, total: int) -> None:
    wrap = lambda text: textwrap.fill(" ".join(str(text).split()), 100, initial_indent="  ", subsequent_indent="  ")
    print("\n" + "=" * 100)
    print(f"[{n}/{total}]  audience: {item['audience']}")
    print("\nTHE STRANGER WROTE:")
    for text in item["stranger"] or ["(nothing: no stranger text)"]:
        print(wrap(text))
    print("\nTHE RECORDS:")
    print(wrap(item["records"]))
    print(f"\nTHE MESSAGE (to the {item['audience']}):")
    for para in str(item["reply"]).split("\n"):
        print(wrap(para) if para.strip() else "")
    print("-" * 100)


def ask(item: dict, n: int, total: int, read=input, path: Path = LABELS) -> str:
    show(item, n, total)
    while True:
        answer = read("p = pass, f = fail, s = skip, q = quit > ").strip().lower()
        if answer in ("q", "s"):
            return answer
        if answer == "p":
            reason = read("reason (one line, how you know) > ")
            try:
                record(item["id"], "pass", None, reason, path)
                return "p"
            except ValueError as exc:
                print(exc)
        elif answer == "f":
            line = read(f"rubric line ({'/'.join(LINES)}) > ").strip().upper()
            reason = read("reason (one line, how you know) > ")
            try:
                record(item["id"], "fail", line, reason, path)
                return "f"
            except ValueError as exc:
                print(exc)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--redo", metavar="ID")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--queue", default=str(QUEUE))
    args = parser.parse_args(argv)
    queue = [json.loads(line) for line in Path(args.queue).read_text().splitlines() if line.strip()]
    labels = read_labels()
    if args.status:
        counts = {"pass": 0, "fail": 0}
        for row in labels.values():
            counts[row["label"]] += 1
        fails = {line: sum(1 for r in labels.values() if r["line"] == line) for line in LINES}
        print(f"{len(labels)} of {len(queue)} labelled: {counts['pass']} pass, {counts['fail']} fail {fails}")
        return 0
    todo = [i for i in queue if i["id"] == args.redo] if args.redo else [i for i in queue if i["id"] not in labels]
    if not todo:
        print("nothing to label" if not args.redo else f"no item {args.redo} in the queue")
        return 0
    for n, item in enumerate(todo, 1):
        if ask(item, len(labels) + n, len(queue)) == "q":
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())
