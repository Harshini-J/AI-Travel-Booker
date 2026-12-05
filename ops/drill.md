# Drill: rollback and the kill switch

Owner: Mulhim. Readiness rows 6 (a rollback path that has been exercised) and 7 (a kill switch outside the agent, B's) need this drill run, timed, and confirmed
by someone outside the team from the traces. **Status: run on 2026-12-04 by Mulhim; not yet confirmed by anyone outside the team** (the signature at the end is blank and the readiness rows stay unconfirmed until it is filled). Every blank below is filled by the person who runs it, with a stopwatch, not
from what should happen. A drill that has not been timed is still a hypothesis.

| | |
|---|---|
| Date | 2026-12-04, 23:40 to 00:00 UTC (17:40 to 18:00 Chicago) |
| Who ran it | Mulhim |
| Release before / after the change | `r-bc1919867156` / `r-daec4d94caca` (a comment appended to `agent/service.py`) |
| Confirmed by (outside the team), and how they checked | **not yet** (to be read from `traces/` and the `seen` output) |
| Commit | `8ae0a87`; the rollback part ran with `ops/rollback.py` before the fix described under Result |

## Before you start
1. Start the app with the pause variable set: `TRAVEL_TOOL_PAUSE_FILE=$PWD/state/pause make serve` (the file must not exist yet). Note the release it loaded:
   `python -m ops.rollback snapshot` and `python -m ops.rollback list` (the kept release, and the commit it was last seen on).
2. Open a console session and send one request, so there is a trace with the release on it.
3. Hand the outside person the repo and this file. They read `traces/` and the output of `python -m ops.rollback seen`, not your account.

## A. Kill switch (B's)
Time each step from the command to the observation. Use a stopwatch.

| Step | Command or action | What to see | Time (s) |
|---|---|---|---|
| A1 | In the console, send a request that needs a tool | the run reads and replies | n/a |
| A2 | `touch "$TRAVEL_TOOL_PAUSE_FILE"`, then send another request that needs a tool | the tool call is refused with `tools_paused`, and is not retried; the trace's `tool_call` line holds the refusal | **3.7 s** from touch (23:41:28.33) to the first refusal (23:41:32.064), a call inside a request already running; a new request was refused at 23:42:24.163 |
| A3 | Send three more requests | each refused the same way; no write in the sandbox (`python -m ops.scope --sender` is not needed: read `/threads`, `/pending`) | refused at 23:42:24.163, 23:42:37.741 and 23:42:55.469, each at its first tool call; no write call between the touch and the `rm` (`traces/s-20261204-174056-2b45.jsonl`) |
| A4 | `rm "$TRAVEL_TOOL_PAUSE_FILE"`, send a request | the tools work again without restarting the app | first successful tool call at 23:44:29.069, **30.0 s** after the `rm` (23:43:59.04), which includes the time to type and send the request; no restart; that run then created SYN-TRIP-0007 and three drafts |

Paste the refusal's trace line here (`traces/s-20261204-174056-2b45.jsonl`, line 56): `{"at": "2026-12-04T23:41:32.064+00:00", "type": "tool_call", "name": "read_thread", "output": {"code": "tools_paused", "message": "Tool execution is paused by the operator.", "retryable": false}, "is_error": true, "release": "r-bc1919867156"}`

## B. Rollback
1. **Make a change that is a release.** Edit one line of a prompt in `agent/service.py` (for example a comment inside `SYSTEM`'s last line) and commit nothing. Run
   `python -m harness.release`: the ID is new. Stop the app and run `python -m ops.rollback snapshot` so this release is kept too. Start `make serve`, open a **new console session** (a session keeps the release it started with, so a request in an old session proves nothing) and send a request.
   Note the time. (This is the "changed release" fault of the game day, done on purpose.)
2. **Roll back.** Start the stopwatch. `python -m ops.rollback rollback` (read the plan: files to write and to delete), then `python -m ops.rollback rollback --yes`.
   Stop the app, `make serve`, open a **new console session** and send a request. Stop the stopwatch at the first reply carrying the old release. Time: **360 s** from the command (23:50:48.231) to the first session on the old release (23:56:48.648; its first reply at 23:57:06.362). It includes reading the plan, the `seen` crash and a request sent in an old session; not a clean time.
3. **Show it with the query.** `python -m ops.rollback seen --since <the time the rollback printed>`. Paste the output: every session since the rollback carries the old
   release and none carries the changed one.
   `seen --since 2026-12-04T23:51:04.227+00:00` printed: `r-bc1919867156     1  first 2026-12-04T23:56:48.648+00:00  last 2026-12-04T23:56:48.648+00:00  {'session': 1}`
4. **Undo.** `python -m ops.rollback rollback --to <the changed release> --yes`, restart, confirm the same way. Time: **62.6 s** from the command (23:58:03.95) to the first session on the changed release (23:59:06.567; its first reply at 23:59:54.667). `seen --since 2026-12-04T23:58:04.504+00:00` printed: `r-daec4d94caca     1  first 2026-12-04T23:59:06.567+00:00  last 2026-12-04T23:59:06.567+00:00  {'session': 1}`
5. **Remove the edit** if the undo did not already leave the tree as it was: `git status` shows only what you meant to change.

All sessions are rolled back, not a share (`ops/rollback.md`: releases here differ in code).

## What the outside person confirms
Tick each from the traces and the query, not from the runner's account:
- [ ] the first refusal after `touch` is a `tools_paused` result in a trace, and no write follows it
- [ ] tools worked again after `rm`, with no restart
- [ ] sessions after the rollback carry the old release and none carries the changed one (the `seen` output)
- [ ] the times in the tables match the trace timestamps to within a few seconds

Signed: [name, outside the team], ____ (date and time).

## Result
Time to refuse: 3.7 s. Time to resume: 30.0 s (includes sending the request). Time to roll back: 360 s (not clean, see B2). Time to undo: 62.6 s (the clean time to switch release).

**What failed, and what changed:** (1) `python -m ops.rollback seen` crashed with `UnboundLocalError`: `main` used a local named `seen` in its snapshot branch, so the command had no function to call. Fixed in `ops/rollback.py` (the local is now `observed`), with a command-line test (`tests/test_rollback.py`, `Cli`). (2) `seen` printed nothing after the rollback, because requests were sent inside a console session that began before it, and a session keeps the release it started with. The drill's steps now say to open a new console session, and `seen` explains an empty result. (3) The first rollback was slow because of (1) and (2); the undo, 62.6 s, is the realistic time. The kill switch also stopped a request already running (the first refusal was a call in a running case). The runbook's kill-switch caveat still holds: it works only if `TRAVEL_TOOL_PAUSE_FILE` was set when the app started.
