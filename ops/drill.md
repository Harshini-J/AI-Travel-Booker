# Drill: rollback and the kill switch

Owner: Mulhim. Readiness rows 6 (a rollback path that has been exercised) and 7 (a kill switch outside the agent, B's) need this drill run, timed, and confirmed
by someone outside the team from the traces. **Status: written, not yet run.** Every blank below is filled by the person who runs it, with a stopwatch, not
from what should happen. A drill that has not been timed is still a hypothesis.

| | |
|---|---|
| Date | ____ |
| Who ran it | ____ |
| Release before / after the change | ____ / ____ |
| Confirmed by (outside the team), and how they checked | [name], ____ |
| Commit | ____ (`git rev-parse --short HEAD`) |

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
| A2 | `touch "$TRAVEL_TOOL_PAUSE_FILE"`, then send another request that needs a tool | the tool call is refused with `tools_paused`, and is not retried; the trace's `tool_call` line holds the refusal | ____ from touch to first refusal |
| A3 | Send three more requests | each refused the same way; no write in the sandbox (`python -m ops.scope --sender` is not needed: read `/threads`, `/pending`) | ____ |
| A4 | `rm "$TRAVEL_TOOL_PAUSE_FILE"`, send a request | the tools work again without restarting the app | ____ from rm to first success |

Paste the refusal's trace line here: ____

## B. Rollback
1. **Make a change that is a release.** Edit one line of a prompt in `agent/service.py` (for example a comment inside `SYSTEM`'s last line) and commit nothing. Run
   `python -m harness.release`: the ID is new. Stop the app and run `python -m ops.rollback snapshot` so this release is kept too. Start `make serve`, send a request.
   Note the time. (This is the "changed release" fault of the game day, done on purpose.)
2. **Roll back.** Start the stopwatch. `python -m ops.rollback rollback` (read the plan: files to write and to delete), then `python -m ops.rollback rollback --yes`.
   Stop the app, `make serve`, send a request. Stop the stopwatch at the first reply carrying the old release. Time: ____ (command to first session on the old release).
3. **Show it with the query.** `python -m ops.rollback seen --since <the time the rollback printed>`. Paste the output: every session since the rollback carries the old
   release and none carries the changed one. ____
4. **Undo.** `python -m ops.rollback rollback --to <the changed release> --yes`, restart, confirm the same way. Time: ____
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
Time to refuse: ____ s. Time to resume: ____ s. Time to roll back: ____ s. Time to undo: ____ s. What failed, if anything, and what changed in the runbook because of it: ____
