"""Collect the evidence of a drill into one folder an outside person can check, with no repo.

    python ops/drill_bundle.py docs/evidence/drill-<date>

Copies: state/drill-server.log, the console-session traces that started at or after the first marker in it, the releases index
lines since then, drill.md, and the checking script and its README; then runs the script, which writes timeline.txt. The
markers (ops/drill_mark.sh) are the runner's clock; everything else is the program's own record.
"""
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    out = Path(argv[1])
    log = ROOT / "state" / "drill-server.log"
    if not log.exists():
        print("state/drill-server.log is missing: the markers and the server's output go there (see ops/drill.md)")
        return 1
    text = log.read_text()
    marks = re.findall(r"^(\d{4}-\d\d-\d\dT[\d:.]+\+00:00) MARK (\w+)", text, re.M)
    if not marks:
        print("no markers in the log: run ops/drill_mark.sh LABEL before each step")
        return 1
    start = marks[0][0]
    (out / "traces").mkdir(parents=True, exist_ok=True)
    shutil.copy(log, out / "drill-server.log")
    n = 0
    for path in sorted((ROOT / "traces").glob("s-*.jsonl")):
        if path.name.endswith(".spans.jsonl"):
            continue
        first = path.read_text().splitlines()[0]
        m = re.search(r'"at": "([^"]+)"', first)
        if m and m.group(1) >= start:
            shutil.copy(path, out / "traces" / path.name)
            n += 1
    index = ROOT / "state" / "releases" / "index.jsonl"
    keep = [l for l in index.read_text().splitlines() if (re.search(r'"at": "([^"]+)"', l) or [None, ""])[1] >= start]
    (out / "release-index-excerpt.jsonl").write_text("\n".join(keep) + "\n")
    shutil.copy(ROOT / "ops" / "drill.md", out / "drill.md")
    shutil.copy(ROOT / "ops" / "verify_drill.py", out / "verify_drill.py")
    shutil.copy(ROOT / "ops" / "drill_confirmer_readme.md", out / "README-for-the-confirmer.md")
    print(f"{n} session traces, {len(marks)} markers, {len(keep)} release-index lines -> {out}")
    print(f"now: cd {out} && python3 verify_drill.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
