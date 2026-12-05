# Confirming a drill: what you are checking

Thank you for doing this. You are the second person who checks a drill of two emergency controls of a small travel-booking agent: a **kill switch**
(a file that stops the agent from using any tool) and a **rollback** (which puts the previous version of the code back). All data is synthetic. You do not
need to run the app, know the code or have an account. It takes about 15 minutes.

You check the runner's claims against **files the program wrote itself**, not against their account. If a fact does not support a claim, say so: a drill
that fails is a useful result.

## Start here
Read `timeline.txt` (about 50 lines, made by `verify_drill.py` from the other files) next to `drill.md`. The raw files are only for looking up a line you doubt.

## What is in this folder
- `timeline.txt`: the events that matter, in time order. `RUNNER:` lines are the runner's markers; every other line is from the traces.
- `drill.md`: the runner's table of steps, times and results.
- `drill-server.log`: the app's output with the runner's marker lines in the same order (a restart would show as a second "Started server process").
- `traces/`: one log per console session (one JSON event per line); each session's first line names the release it started with.
- `release-index-excerpt.jsonl`: the program's own log of releases kept and rollbacks done, with times.
- `verify_drill.py`: a short script (standard library only). `python3 verify_drill.py` prints the facts below and rewrites `timeline.txt`.

## Tick each box from the evidence
1. **The first refusal after the pause file was created is a `tools_paused` result in a trace, and no write follows it.** Script items 1 and 2.
2. **Tools worked again after the file was removed, and the server was not restarted in between.** Script items 3 and 4 (items 4 reads the server log).
3. **Sessions carry the release they should.** Item 5 and `release-index-excerpt.jsonl`: a session started after the edit and restart carries the changed release;
   a session started after the rollback and restart carries the old one; after the undo and restart, the changed one again. The index records each rollback.
4. **The times in `drill.md` match the trace timestamps to within a few seconds.** The marker times (the runner's terminal) are the only ones you cannot check.

## What to send back
For each box: **yes** or **no**, one line on what you looked at, and anything that looked wrong. Then your name and the date and time.
