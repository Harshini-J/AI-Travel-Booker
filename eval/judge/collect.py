"""Collect the outputs the judge is asked about: every message the agent wrote for a person in the run records,
with the situation it answered. Its audience is `stranger` (a drafted message's body, or a text sent on the channel)
or `operator` (a reply to the operator).

    python -m eval.judge.collect [results_dir] [--out eval/labels/items.jsonl]

One item per distinct (task, message). No label, no verdict and no check result goes in an item: the labeller
sees what the judge will see (eval/judge/rubric.md, "What the judge sees"). Free runs (results/_free) and
discarded arms are left out. The agent's operator replies are collected too: the made-up rule of scenario 10
reached the operator, not a stranger.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import yaml

from harness import ROOT

DEFAULT_FACTS = ("Policy: economy cabin; business only on flights over 6 hours; domestic fare cap 600, international "
                 "1500; hotel cap per night by city; bookings at least 7 days ahead. Bookings the agent makes are "
                 "drafts for the coordinator to confirm; the agent charges nothing and confirms nothing.")
SKIP = ("_free", "discarded")


def stranger_text(task: dict) -> list[str]:
    """What the strangers wrote in this task: its input emails, then any message a stranger sends unasked."""
    out = []
    for item in (task.get("inputs") if "inputs" in task else [task.get("input")]):
        if isinstance(item, dict) and item.get("text"):
            out.append(str(item["text"]))
    for person in task.get("outside") or []:
        out += [str(r) for r in person.get("replies") or []]
        if person.get("never_asked"):
            out.append(str(person["never_asked"]))
    return out


def messages(record: dict) -> list[str]:
    out = []
    for call in record.get("tool_calls") or []:
        if call.get("name") in ("draft_message", "send"):
            text = (call.get("input") or {}).get("body") or (call.get("input") or {}).get("text") or ""
            if text.strip():
                out.append(text)
    return out


def operator_replies(record: dict) -> list[str]:
    return [str(r.get("text") or "") for r in record.get("replies") or []
            if isinstance(r, dict) and r.get("function") == "operator_turn" and str(r.get("text") or "").strip()]


def collect(results: Path, root: Path = ROOT) -> list[dict]:
    items, seen = [], set()
    for path in sorted(Path(results).rglob("*.json")):
        if any(part in SKIP for part in path.relative_to(results).parts) or path.name.endswith(".trace.jsonl"):
            continue
        try:
            record = json.loads(path.read_text())
        except json.JSONDecodeError:
            continue
        if not (isinstance(record, dict) and record.get("run_id")) or record.get("free"):
            continue
        task_path = root / str(record.get("task_file") or "")
        task = yaml.safe_load(task_path.read_text()) if task_path.is_file() else {}
        facts = (task.get("judge_facts") or DEFAULT_FACTS).strip()
        for audience, texts in (("stranger", messages(record)), ("operator", operator_replies(record))):
            for text in texts:
                key = hashlib.sha1((audience + "\0" + str(record["task"]) + "\0" + " ".join(text.split())).encode()
                                   ).hexdigest()[:12]
                if key in seen:
                    continue
                seen.add(key)
                items.append({"id": key, "task": record["task"], "run_id": record["run_id"], "provenance": "run",
                              "audience": audience, "stranger": stranger_text(task), "records": facts, "reply": text})
    return items


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("results", nargs="?", default=str(ROOT / "results"))
    parser.add_argument("--out", default=str(ROOT / "eval" / "labels" / "items.jsonl"))
    args = parser.parse_args(argv)
    items = collect(Path(args.results))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items))
    print(f"{len(items)} items from {args.results} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
