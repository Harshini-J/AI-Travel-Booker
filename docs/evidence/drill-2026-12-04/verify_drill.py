"""Check the drill of 2026-12-04 from its trace files alone. Standard library only.

    python3 verify_drill.py            # run in this folder

It reads traces/*.jsonl and prints, for each claim in drill.md, what the traces show. Times are UTC. The claims come from
drill.md; the confirmer decides whether each printed fact backs the claim.
"""
import glob
import json
from datetime import datetime

TOUCH = "2026-12-04T23:41:28.331"       # `touch` of the pause file, from the runner's terminal
REMOVE = "2026-12-04T23:43:59.042"      # `rm` of the pause file
WRITES = {"create_trip", "draft_booking", "draft_message", "request_cancellation", "remember", "forget"}


def when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)


def load():
    out = []
    for path in sorted(glob.glob("traces/*.jsonl")):
        for line in open(path):
            row = json.loads(line)
            row["_file"] = path
            out.append(row)
    return sorted(out, key=lambda r: r["at"])


rows = load()
touch, remove = when(TOUCH), when(REMOVE)
calls = [r for r in rows if r.get("type") == "tool_call"]
paused = lambda r: "tools_paused" in json.dumps(r.get("output"))

print("1. First refusal after the touch")
first = next(r for r in calls if when(r["at"]) > touch and paused(r))
print(f"   {first['at']}  {first['name']}  is_error={first['is_error']}  release={first.get('release')}")
print(f"   seconds after touch: {(when(first['at']) - touch).total_seconds():.1f}")

print("2. Tool calls between the touch and the removal (successful ones, and any write)")
between = [r for r in calls if touch < when(r["at"]) < remove]
ok = [r for r in between if not paused(r)]
print(f"   {len(between)} calls, {len(between) - len(ok)} refused, {len(ok)} not refused")
for r in ok:
    print("   NOT REFUSED:", r["at"], r["name"])
print("   writes among them:", [r["name"] for r in between if r["name"] in WRITES and not paused(r)] or "none")

print("3. First tool call that worked after the removal")
print("   (the traces cannot show whether the app restarted; the runner's account says there was no restart; the log excerpt ends before the touch)")
worked = next(r for r in calls if when(r["at"]) > remove and not paused(r) and not r.get("is_error"))
print(f"   {worked['at']}  {worked['name']}  release={worked.get('release')}")
print(f"   seconds after removal: {(when(worked['at']) - remove).total_seconds():.1f}")

print("4. Console sessions after 23:50 and the release each started with")
for r in rows:
    if r.get("type") == "session_start" and r["at"] > "2026-12-04T23:50":
        print(f"   {r['at']}  {r['session_id']}  release={r.get('release')}")
print("   (the 175648 session started after the rollback and should carry r-bc1919867156; the 175906 session after the undo should carry r-daec4d94caca)")


# -- a short timeline, so the long traces need not be read ------------------------------------------------------------------
MARKS = [("2026-12-04T23:41:28.331", "RUNNER: touch the pause file (runner's terminal clock)"),
         ("2026-12-04T23:43:59.042", "RUNNER: remove the pause file"),
         ("2026-12-04T23:50:48.231", "RUNNER: start the rollback command (plan shown)"),
         ("2026-12-04T23:51:04.227", "RUNNER: rollback applied (printed by the program)"),
         ("2026-12-04T23:58:03.951", "RUNNER: undo command (back to the changed release)")]


def timeline():
    events = []
    for r in rows:
        if r["at"] < "2026-12-04T23:40":
            continue
        t = r.get("type")
        if t == "session_start":
            events.append((r["at"], f"NEW SESSION {r['session_id']}  release {r.get('release')}"))
        elif t == "operator":
            events.append((r["at"], "request: " + " ".join(str(r.get('text')).split())[:70]))
        elif t == "tool_call":
            events.append((r["at"], ("REFUSED  " if paused(r) else "ok       ") + f"{r['name']}"))
        elif t == "reply":
            events.append((r["at"], "reply: " + " ".join(str(r.get('text')).split())[:90]))
    events += [(m + "+00:00", label) for m, label in MARKS]
    events.sort()
    lines, run = [], []

    def flush():
        if run:
            lines.append(f"{run[0][0][11:23]}  ok       {len(run)} tool calls that worked (" + ", ".join(sorted({x[1] for x in run})) + ")")
            run.clear()
    for at, text in events:
        if text.startswith("ok       "):
            run.append((at, text[9:]))
            continue
        flush()
        lines.append(f"{at[11:23]}  {text}")
    flush()
    return lines


open("timeline.txt", "w").write("Times are UTC, 2026-12-04. RUNNER lines are from the runner's terminal; every other line is from the traces.\nA \"request\" line is logged a second or two after the run it starts has begun, so tool calls can appear just before it.\n\n"
                                + "\n".join(timeline()) + "\n")
print("5. Wrote timeline.txt (the short version of the traces)")
