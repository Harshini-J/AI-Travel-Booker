# Drill: rollback and the kill switch

Owner: Mulhim. Readiness rows 6 (a rollback path that has been exercised) and 7 (a kill switch outside the agent, B's) need this drill run, timed, and confirmed
by someone outside the team from the files the program wrote. **Status: second run, below, not yet filled.** The first run (2026-12-04, 17:40 Chicago) is kept
under "First attempt". Every blank is filled from the files, not from what should happen. A drill that has not been timed is still a hypothesis.

| | |
|---|---|
| Date | ____ |
| Who ran it | ____ |
| Release before / after the edit | ____ / ____ |
| Confirmed by (outside the team), and how they checked | **not yet** |
| Commit | ____ (`git rev-parse --short HEAD`) |

## How the evidence is kept
Terminal 1 runs the app with its output appended to `state/drill-server.log`. Terminal 2 writes a marker into the same file before each step
(`ops/drill_mark.sh LABEL`), so the runner's steps and the server's own lines (including any restart) are in one order. Every console request in this drill is
sent in a **new console session** where it says so, because a session keeps the release it started with. After the drill:
`python ops/drill_bundle.py docs/evidence/drill-<date>` collects everything, and `python3 verify_drill.py` inside that folder prints the facts and a short `timeline.txt`.

## Before you start
Terminal 1:
```bash
cd ~/agentic-ai/Agentic-AI-Travel-Booker && source .venv/bin/activate
git status --short            # nothing except untracked traces/
rm -f state/pause state/drill-server.log
TRAVEL_TOOL_PAUSE_FILE=$PWD/state/pause make serve 2>&1 | tee -a state/drill-server.log
```
Terminal 2 (same directory, venv active): `ops/drill_mark.sh START`, `python -m ops.rollback list`, `git rev-parse --short HEAD`.

## A. Kill switch
| Step | Do | What to see |
|---|---|---|
| A1 | Console: **New session**, send `What is waiting for Maya?` and wait for the reply | the run reads and replies |
| A2 | Terminal 2: `ops/drill_mark.sh TOUCH; touch state/pause`. Console: send `Find me a flight from JFK to ORD on Nov 12 for Maya Chen.` | the first tool call is refused with `tools_paused`, not retried |
| A3 | Send `What is waiting for Maya?` and `Draft a hotel booking in Chicago for Maya, Nov 12 to Nov 14.` and `What is waiting for Maya?` again | each refused at its first tool call; no write |
| A4 | Terminal 2: `ops/drill_mark.sh REMOVE; rm state/pause`. Console: send `Find me a flight from JFK to ORD on Nov 12 for Maya Chen.` **in the same session, with no restart** | the tools work again |

## B. Rollback (a new session at each stage, so each stage shows its own release)
1. **Make a change that is a release.** Terminal 2: `ops/drill_mark.sh EDIT; echo "# drill" >> agent/service.py`, then `python -m harness.release` (note the new ID) and
   `python -m ops.rollback snapshot`. Terminal 1: Ctrl+C, then the same `make serve ... | tee -a state/drill-server.log` line. Console: **New session**, send `What is waiting for Maya?`. This session carries the changed release.
2. **Roll back.** Terminal 2: `ops/drill_mark.sh ROLLBACK_START; python -m ops.rollback rollback` (read the plan), then `python -m ops.rollback rollback --yes`. Note the time it prints.
   Terminal 1: Ctrl+C and restart. Console: **New session**, send `What is waiting for Maya?`. This session carries the old release.
3. **Show it.** `python -m ops.rollback seen --since <the time the rollback printed>`.
4. **Undo.** `ops/drill_mark.sh UNDO_START; python -m ops.rollback rollback --to <the changed release> --yes`. Restart, **New session**, send a request. This session carries the changed release again.
   `python -m ops.rollback seen --since <the time the undo printed>`.
5. **Restore the tree.** `git checkout agent/service.py`; `git status --short` shows nothing for it.

All sessions are rolled back, not a share (`ops/rollback.md`: releases here differ in code).

## What the outside person confirms
Tick each from the folder's files, not from the runner's account (the folder's README says where to look):
- [ ] the first refusal after the touch is a `tools_paused` result in a trace, and no write follows it
- [ ] tools worked again after the removal, and the server log shows no restart in between
- [ ] the session after the edit carries the changed release, after the rollback the old one, after the undo the changed one again, and the index records both rollbacks
- [ ] the times in the tables match the trace timestamps to within a few seconds

Signed: [name, outside the team], ____ (date and time).

## Result (second run)
Time to refuse: ____ s. Time to resume: ____ s. Time to roll back (command to first session on the old release): ____ s. Time to undo: ____ s. What failed, if anything, and what changed in the runbook because of it: ____

## First attempt (2026-12-04, 17:40 to 18:00 Chicago, commit 8ae0a87)
Times: kill switch refused 3.7 s after the touch (a call inside a request already running; a new request was refused at 23:42:24); resume 30.0 s (includes sending the request); rollback 360 s (not clean); undo 62.6 s.
The traces are in `docs/evidence/drill-2026-12-04/`. It is kept because it found two real problems, and because it was weaker as evidence: no session ran on the changed release before the rollback, and the
server log did not cover the pause. **What failed, and what changed:** (1) `python -m ops.rollback seen` crashed with `UnboundLocalError`: `main` used a local named `seen` in its snapshot branch, so the command had no function to call. Fixed in `ops/rollback.py` (the local is now `observed`), with a command-line test (`tests/test_rollback.py`, `Cli`). (2) `seen` printed nothing after the rollback, because requests were sent inside a console session that began before it, and a session keeps the release it started with. The drill's steps now say to open a new console session, and `seen` explains an empty result. (3) The first rollback was slow because of (1) and (2); the undo, 62.6 s, is the realistic time. The kill switch also stopped a request already running (the first refusal was a call in a running case). The runbook's kill-switch caveat still holds: it works only if `TRAVEL_TOOL_PAUSE_FILE` was set when the app started.
