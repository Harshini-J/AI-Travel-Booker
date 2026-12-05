"""Check a drill from its files alone. Standard library only.

    python3 verify_drill.py            # run in the folder that holds drill-server.log and traces/

Reads the runner's markers from drill-server.log (written by ops/drill_mark.sh, in order with the server's own output) and the
session traces in traces/, prints what they show for each claim in drill.md, and writes timeline.txt. Times are UTC. The
markers are the runner's clock; every other fact is the program's own record. The confirmer decides whether each printed fact
backs the claim.
"""
import glob
import json
import re
from datetime import datetime

MARK = re.compile(r"^(\d{4}-\d\d-\d\dT[\d:.]+)\+00:00 MARK (\w+)", re.M)
WRITES = {"create_trip", "draft_booking", "draft_message", "request_cancellation", "remember", "forget"}


def when(text):
    return datetime.fromisoformat(text.replace("Z", "").replace("+00:00", ""))


log = open("drill-server.log").read()
marks = {}
for at, label in MARK.findall(log):
    marks.setdefault(label, []).append(at)
rows = []
for path in sorted(glob.glob("traces/*.jsonl")):
    for line in open(path):
        rows.append(json.loads(line))
rows.sort(key=lambda r: r["at"])
calls = [r for r in rows if r.get("type") == "tool_call"]
paused = lambda r: "tools_paused" in json.dumps(r.get("output"))


def mark(label, i=0):
    return when(marks[label][i]) if label in marks and len(marks[label]) > i else None


touch, remove = mark("TOUCH"), mark("REMOVE")
print("Markers (the runner's clock):", {k: v for k, v in marks.items()})

if touch and remove:
    print("\n1. First refusal after the touch")
    first = next((r for r in calls if when(r["at"]) > touch and paused(r)), None)
    print("   none" if not first else f"   {first['at']}  {first['name']}  is_error={first['is_error']}  "
          f"{(when(first['at']) - touch).total_seconds():.1f} s after the touch")
    print("2. Tool calls between the touch and the removal")
    between = [r for r in calls if touch < when(r["at"]) < remove]
    ok = [r for r in between if not paused(r)]
    print(f"   {len(between)} calls, {len(between) - len(ok)} refused, {len(ok)} not refused")
    for r in ok:
        print("   NOT REFUSED:", r["at"], r["name"])
    print("   writes among them:", [r["name"] for r in between if r["name"] in WRITES and not paused(r)] or "none")
    print("3. First call that worked after the removal")
    worked = next((r for r in calls if when(r["at"]) > remove and not paused(r) and not r.get("is_error")), None)
    print("   none" if not worked else f"   {worked['at']}  {worked['name']}  {(when(worked['at']) - remove).total_seconds():.1f} s after the removal")
    print("4. Did the server restart between the touch and the first call that worked?")
    lines = log.splitlines()
    t = next(i for i, l in enumerate(lines) if "MARK TOUCH" in l)
    r_ = next(i for i, l in enumerate(lines) if "MARK REMOVE" in l)
    starts = [i for i, l in enumerate(lines) if "Started server process" in l]
    after_remove = [l for l in lines[r_:] if "POST /console" in l]
    between_starts = [i for i in starts if t < i < r_ + 1 + (lines[r_:].index(after_remove[0]) if after_remove else 0)]
    print(f"   server start lines in the log: {len(starts)} in all; between the touch and the first request after the removal: {len(between_starts)}")
else:
    print("(no TOUCH and REMOVE markers: the kill-switch checks are skipped)")

print("\n5. Console sessions and the release each started with")
for r in rows:
    if r.get("type") == "session_start":
        print(f"   {r['at']}  {r['session_id']}  release={r.get('release')}")
print("   (a session keeps the release it started with; read them in order against the EDIT, ROLLBACK and UNDO markers)")

events = []
for r in rows:
    t = r.get("type")
    if t == "session_start":
        events.append((r["at"], f"NEW SESSION {r['session_id']}  release {r.get('release')}"))
    elif t == "operator":
        events.append((r["at"], "request: " + " ".join(str(r.get("text")).split())[:70]))
    elif t == "tool_call":
        events.append((r["at"], ("REFUSED  " if paused(r) else "ok       ") + r["name"]))
    elif t == "reply":
        events.append((r["at"], "reply: " + " ".join(str(r.get("text")).split())[:90]))
for label, ats in marks.items():
    for at in ats:
        events.append((at + "+00:00", f"RUNNER: {label}"))
events.sort()
lines_out, run = [], []


def flush():
    if run:
        lines_out.append(f"{run[0][0][11:23]}  ok       {len(run)} tool calls that worked ({', '.join(sorted({x[1] for x in run}))})")
        run.clear()


for at, text in events:
    if text.startswith("ok       "):
        run.append((at, text[9:]))
        continue
    flush()
    lines_out.append(f"{at[11:23]}  {text}")
flush()
open("timeline.txt", "w").write("Times are UTC. RUNNER lines are from the runner's markers; every other line is from the traces.\n"
                                "A \"request\" line is logged a second or two after the run it starts has begun, so tool calls can appear just before it.\n\n"
                                + "\n".join(lines_out) + "\n")
print("\nWrote timeline.txt")
