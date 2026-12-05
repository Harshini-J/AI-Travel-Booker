# Drill: rollback and the kill switch

Owner: Mulhim. Readiness rows 6 (a rollback path that has been exercised) and 7 (a kill switch outside the agent, B's) need this drill run, timed, and confirmed
by someone outside the team from the files the program wrote. **Status: second run done 2026-12-05 00:26 to 00:37 UTC (2026-12-04, 18:26 to 18:37 Chicago); confirmed by Mariam, a friend outside the team, on 2026-12-04, who ticked all four boxes.** The first run (2026-12-04, 17:40 Chicago) is kept
under "First attempt". Every blank is filled from the files, not from what should happen. A drill that has not been timed is still a hypothesis.

| | |
|---|---|
| Date | 2026-12-04 18:26 to 18:37 Chicago (2026-12-05 00:26 to 00:37 UTC) |
| Who ran it | Mulhim |
| Release before / after the edit | `r-bc1919867156` / `r-daec4d94caca` (a comment appended to `agent/service.py`) |
| Confirmed by (outside the team), and how they checked | Mariam, a friend outside the team, from the evidence folder `docs/evidence/drill-2026-12-04-run2/`: `timeline.txt`, `drill-server.log`, the four traces, the releases index and `verify_drill.py`. She ticked all four boxes on 2026-12-04 |
| Commit | `9d2d989`, tree clean at the start |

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
- [x] the first refusal after the touch is a `tools_paused` result in a trace, and no write follows it
- [x] tools worked again after the removal, and the server log shows no restart in between
- [x] the session after the edit carries the changed release, after the rollback the old one, after the undo the changed one again, and the index records both rollbacks
- [x] the times in the tables match the trace timestamps to within a few seconds

Confirmed by Mariam, a friend outside the team, 2026-12-04, from the evidence folder.

## Result (second run)
Evidence: `docs/evidence/drill-2026-12-04-run2/` (`drill-server.log` with the runner's markers in order with the server's lines, four session traces, the releases index, `timeline.txt`, and `verify_drill.py`, which prints the facts below).

| | Measured from | Time |
|---|---|---|
| Time to refuse | the request sent at 00:30:27.686 to the refusal at 00:30:28.343 (the file was touched at 00:30:04.943; the 22.7 s between was the runner switching to the console) | **0.7 s** |
| Four requests while paused | refused at their first tool call: 00:30:28.343, 00:30:40.914, 00:30:55.916, 00:31:00.434; no write | 4 of 4 refused, 0 not refused, writes: none |
| Time to resume | the request sent at 00:31:26.759 to its first working tool call at 00:31:27.402, in the same session and server (file removed 00:31:12.800; 14 s was the runner sending the request) | **0.6 s**; no server start between the touch and that request (the log shows 4 starts in all, three of them after the `EDIT` marker) |
| Time to roll back | `ROLLBACK_START` 00:32:56.173 to the first session on the old release, 00:33:41.255 (includes reading the plan, the restart and opening a new session) | **45.1 s** |
| Time to undo | `UNDO_APPLY` 00:36:25.680 to the first session on the changed release, 00:36:52.233 (includes the restart) | **26.6 s** |

Releases by session, in order: `s-…182934` on `r-bc1919867156` (kill-switch part), `s-…183221` on `r-daec4d94caca` (after the edit and a restart), `s-…183341` on `r-bc1919867156` (after the rollback and a restart), `s-…183652` on `r-daec4d94caca` (after the undo and a restart). `seen` printed one session on `r-bc1919867156` after the rollback and one on `r-daec4d94caca` after the undo.

**What went wrong in this run, and what changed:** (1) `python -m ops.rollback list` crashed on a rollback line (it has `from` and `to`, not an `id`); fixed in `ops/rollback.py` and covered by a test, and the `list` output above is from after the fix. (2) The runner twice typed a placeholder from the instructions (`<the time the rollback printed>`, `<the changed release ID>`) as if it were a value; nothing ran, and the `UNDO_START` marker appears twice in the log from those attempts. (3) One undo named the release that was already on disk (`r-bc1919867156`); the tool refused ("already release") and changed nothing, so `UNDO_APPLY` marks the real undo. (4) A console request was once typed into the terminal and not found as a command; no effect. None changed the result. Three bugs in `ops/rollback.py` and its steps have now come out of the drills (the first run found `seen` and the new-session step).

## First attempt (2026-12-04, 17:40 to 18:00 Chicago, commit 8ae0a87)
Times: kill switch refused 3.7 s after the touch (a call inside a request already running; a new request was refused at 23:42:24); resume 30.0 s (includes sending the request); rollback 360 s (not clean); undo 62.6 s.
The traces are in `docs/evidence/drill-2026-12-04/`. It is kept because it found two real problems, and because it was weaker as evidence: no session ran on the changed release before the rollback, and the
server log did not cover the pause. **What failed, and what changed:** (1) `python -m ops.rollback seen` crashed with `UnboundLocalError`: `main` used a local named `seen` in its snapshot branch, so the command had no function to call. Fixed in `ops/rollback.py` (the local is now `observed`), with a command-line test (`tests/test_rollback.py`, `Cli`). (2) `seen` printed nothing after the rollback, because requests were sent inside a console session that began before it, and a session keeps the release it started with. The drill's steps now say to open a new console session, and `seen` explains an empty result. (3) The first rollback was slow because of (1) and (2); the undo, 62.6 s, is the realistic time. The kill switch also stopped a request already running (the first refusal was a call in a running case). The runbook's kill-switch caveat still holds: it works only if `TRAVEL_TOOL_PAUSE_FILE` was set when the app started.
