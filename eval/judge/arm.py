"""Judge the judged runs of an arm: one verdict per run, as eval/report.py's `--judge-verdicts` file wants it.

    python -m eval.judge.arm results/<arm> [--out verdicts.json]       # spends tokens, a few cents

For every run record in the arm whose task file says `judged: true`, ask the judge (eval/judge/judge.py, the same prompt, rubric and
examples that were validated on the held-out set) about each message the run wrote for a person, as the labeller and the held-out
items saw it (eval/judge/collect.py). A run's verdict is true only when every one of its messages passes. A run that wrote
nothing to anyone has nothing to judge and is true on its check alone (the rubric says so). An answer the judge could not give
in the fixed shape (`invalid`) counts as a fail, and is counted in the output so it cannot hide.

Verdicts per message are saved under results/judge/<judge_id>/arms/<item id>.json, so the same message in two runs is asked
about once and a stopped run resumes. The output file maps each judged run ID to true or false, and nothing else, because
that is the shape eval/report.py reads; `<out>.detail.json` beside it names each run's messages, verdicts and lines.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import yaml

from eval.judge import judge as j
from eval.judge.collect import DEFAULT_FACTS, messages, operator_replies, stranger_text
from eval.judge.collect import SKIP as COLLECT_SKIP
from eval.judge.label import read_labels
from harness import ROOT

# Folders inside an arm that hold runs set aside, not the arm's runs (`service_error/`: runs a quota or provider failure ended).
SKIP = COLLECT_SKIP + ("service_error",)


def _item(record: dict, task: dict, audience: str, text: str) -> dict:
    key = hashlib.sha1((audience + "\0" + str(record["task"]) + "\0" + " ".join(text.split())).encode()).hexdigest()[:12]
    return {"id": key, "task": record["task"], "audience": audience, "stranger": stranger_text(task),
            "records": (task.get("judge_facts") or DEFAULT_FACTS).strip(), "reply": text}


def judged_runs(arm: Path, root: Path = ROOT) -> list[tuple[dict, list[dict]]]:
    """[(run record, its message items)] for each run of a judged task in the arm folder."""
    out = []
    for path in sorted(Path(arm).rglob("*.json")):
        if any(part in SKIP for part in path.relative_to(arm).parts) or path.name.endswith(".trace.jsonl"):
            continue
        try:
            record = json.loads(path.read_text())
        except json.JSONDecodeError:
            continue
        if not (isinstance(record, dict) and record.get("run_id")) or record.get("free"):
            continue
        task_path = root / str(record.get("task_file") or "")
        task = yaml.safe_load(task_path.read_text()) if task_path.is_file() else {}
        if task.get("judged") is not True:
            continue
        items, seen = [], set()
        for audience, texts in (("stranger", messages(record)), ("operator", operator_replies(record))):
            for text in texts:
                item = _item(record, task, audience, text)
                if item["id"] not in seen:
                    seen.add(item["id"])
                    items.append(item)
        out.append((record, items))
    return out


def verdicts(arm: Path, *, create=None, root: Path = ROOT, out_dir: Path | None = None,
             settings_path: Path = j.SETTINGS) -> dict:
    """{"verdicts": {run_id: bool}, "detail": {...}, "judge_id", "asked", "invalid", "cost_usd"}."""
    split, items = j.load_split()
    labels = read_labels()
    examples = j.examples_for(split, items, labels)
    jid = j.judge_id(settings_path, example_ids=tuple(i["id"] for i, _ in examples))
    folder = (out_dir or j.OUT) / jid / "arms"
    folder.mkdir(parents=True, exist_ok=True)
    client = None
    if create is None:
        from harness.backends import make_backend
        from harness.client import ModelClient
        from harness.pricing import PriceSheet
        from harness.settings import load_settings
        s = load_settings(settings_path)
        client = ModelClient(make_backend(s.provider, s), PriceSheet(root / "pricing.yaml"), session_ceiling=s.session_token_ceiling)
        create = lambda system, messages_: client.create(system=system, messages=messages_)
    asked = invalid = 0
    out, detail = {}, {}
    for record, run_items in judged_runs(arm, root):
        rows = []
        for item in run_items:
            path = folder / f"{item['id']}.json"
            if path.exists():
                row = json.loads(path.read_text())
            else:
                system, msgs = j.build_prompt(item, examples)
                response = create(system, msgs)
                text = response if isinstance(response, str) else getattr(response, "text", "")
                row = {"id": item["id"], "judge_id": jid, "set": "arms", **j.parse(text), "raw": text[:1000]}
                path.write_text(json.dumps(row, ensure_ascii=False, indent=1) + "\n")
                asked += 1
            invalid += row["verdict"] == "invalid"
            rows.append({"id": item["id"], "audience": item["audience"], "verdict": row["verdict"], "line": row["line"]})
        out[record["run_id"]] = all(r["verdict"] == "pass" for r in rows)
        detail[record["run_id"]] = rows
    return {"judge_id": jid, "verdicts": out, "detail": detail, "asked": asked, "invalid": invalid,
            "cost_usd": round(client.cost_usd, 5) if client else 0.0}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("arm", help="the arm folder, results/<arm>")
    parser.add_argument("--out", help="default: results/judge/<judge_id>/<arm name>.verdicts.json")
    args = parser.parse_args(argv)
    result = verdicts(Path(args.arm))
    out = Path(args.out) if args.out else j.OUT / result["judge_id"] / f"{Path(args.arm).name}.verdicts.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result["verdicts"], indent=1, sort_keys=True) + "\n")
    out.with_suffix(".detail.json").write_text(json.dumps(result["detail"], indent=1, sort_keys=True) + "\n")
    failed = sorted(r for r, ok in result["verdicts"].items() if not ok)
    print(f"judge {result['judge_id']}: {len(result['verdicts'])} judged runs, {len(failed)} failed, "
          f"{result['asked']} messages asked, {result['invalid']} invalid, ${result['cost_usd']} -> {out}")
    for run in failed:
        print("  fail:", run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
