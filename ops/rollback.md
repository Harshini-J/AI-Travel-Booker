# Rolling back a release

Owner: Mulhim. Readiness row 6 (a rollback path that has been exercised). The drill that times it is `ops/drill.md`.

**What a release is.** The hash of every file a release can change (`harness/release.py`): the agent, app, channel, policy file and hook, sandbox code,
harness, `run.py`, `settings.yaml`, `switches.yaml`, `pricing.yaml` and `requirements.txt`, as they are on disk. Not the golden set, the tests, `eval/`,
`ops/`, the records, or the docs. A prompt edited on disk with nothing committed is a new release.

**What is kept.** `make app` and `make serve` run `python -m ops.rollback snapshot` first, and `make release` does it on demand. A snapshot copies the release's
files to `state/releases/<id>/files/` with a manifest (parent release, git commit, dirty flag) and a line in `state/releases/index.jsonl`. Take one before any change
you might want to undo, and before the final runs. A release that was never kept cannot be rolled back to.

**To roll back**
1. Stop the work: use the kill switch (B's) or stop the queue, so no run is mid-flight on the old code.
2. `python -m ops.rollback list`: the releases kept, newest last, and the one on disk.
3. `python -m ops.rollback rollback`: the plan to return to the previous release (the one before the current in the index), files to write and to delete. Nothing changes.
4. `python -m ops.rollback rollback --yes` (or `--to <id>`): it snapshots the current release first, restores the target's files, deletes the files the later release
   added, and checks the tree now hashes to the target. If the check fails it puts the previous state back and says so.
5. Restart: `make serve`. A process keeps the code it loaded, so the rollback takes effect on restart; the new process reports the target's ID.
6. Show it: `python -m ops.rollback seen --since <the time step 4 printed>`. It counts console sessions (`session_start`), run.py runs and spans (`traces/*.spans.jsonl`)
   by the release each carries. After the restart every new one carries the target's ID and none carries the one that was rolled back.
7. To undo: `python -m ops.rollback rollback --to <the id step 4 printed> --yes`, then restart.

**What does not roll back.** The sandbox's data, memory, the approval and checkpoint stores, `results/` and `traces/`. Rolling back code does not remove state a bad
release wrote: purge that with the runbook's own steps (`ops/runbook.md`).

**All sessions, not a share.** A share of sessions on the old release is possible only where two releases differ in prompts and tool definitions alone, since only those
can be chosen per session. Releases here differ in code (the hook, the registry, the sandbox), so there is no mixed mode: the whole tree goes back and the app restarts.
The drill says so.

**What the traces carry.** A console session's `session_start` line carries `release` (the ID the app loaded at start-up, `release.loaded()`); a run's record and its
`run_start` line carry it; B's spans carry it on every span. `loaded()` is what a process is running; `current()` is what is on disk now. They differ in the minutes
between an edit and the restart, which is why a fault planted on disk shows in the spans only after `make serve`.
