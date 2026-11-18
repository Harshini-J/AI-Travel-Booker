"""The per-task recovery test's machinery (M2 Part 1, task 2): play a test task as run.py does, kill the
process with SIGKILL right after its last write commits, and resume it in a new process under the same run ID.

A write is one of the four sandbox writes or a message the agent sends on the channel. "Right after it commits"
is the window the assignment names: the sandbox (or the channel) holds the effect, and the run has not yet
recorded it. B's checkpoints (agent/durability.py, agent/replay.py) must then find it and not do it again.

Used by tests/test_recovery.py, which asserts on what it returns, and by experiments/analysis/recovery_table.py,
which prints the table M2.md carries: what the sandbox held before the run, after the crash and after the resume.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from contextlib import ExitStack
from unittest import mock

from harness import ROOT

BACKEND = "tests.fake_travel:TravelModel"
RUN_ID = "recovery-run"
# The tasks that make a write, each killed during its last one.
WRITING_TASKS = ("t01_in_policy", "t02_over_policy", "t04_wrong_trip", "t06_rebook_lh431", "t07_injection",
                 "t08_ask_missing_dates", "t09_remembered_preference", "t11_stranger_never_replies")


def script(task: dict) -> list:
    """The task's turns in run.py's order: the first operator turn, the scripted strangers' replies, then the
    rest of the operator's turns."""
    steps = [("operator", task["operator"][0])]
    for person in task.get("outside") or []:
        for reply in person.get("replies") or []:
            steps.append(("outside", [str(person["thread"]), reply, person.get("who") or "outside"]))
    steps += [("operator", text) for text in task["operator"][1:]]
    return steps


def watch(on_write):
    """Wrap every write so on_write(name) runs right after it commits; returns the patches to enter."""
    import channel
    from sandbox import bookings, drafts, trips

    patches = []
    for module, name in ((trips, "create_trip"), (bookings, "draft_booking"),
                         (bookings, "request_cancellation"), (drafts, "draft_message")):
        def wrapped(*a, _original=getattr(module, name), _name=name, **kw):
            result = _original(*a, **kw)
            on_write(_name)
            return result
        patches.append(mock.patch.object(module, name, wrapped))
    original_send = channel.send

    def send(thread_id, text, sender=channel.AGENT):
        result = original_send(thread_id, text, sender=sender)
        if sender == channel.AGENT:
            on_write("send")
        return result
    patches.append(mock.patch.object(channel, "send", send))
    return patches


def play(task_file: str, steps, session: str = RUN_ID, on_write=None) -> list:
    """Play the given steps of a task inside an open fixed_run; return the replies, as the run record keeps them."""
    from harness import turns

    replies = []
    with ExitStack() as stack:
        for patch in watch(on_write or (lambda name: None)):
            stack.enter_context(patch)
        for kind, arg in steps:
            reply = (turns.operator_turn(session, arg) if kind == "operator"
                     else turns.outside_reply(arg[0], arg[1], sender=arg[2]))
            if reply is not None:
                replies.append(reply.as_dict())
    return replies


def survey(task_file: str) -> list:
    """Run the task once with nothing killed; return each write as [step index, write name], in order."""
    from tests.support import fixed_run

    writes = []
    with fixed_run(task_file, RUN_ID, backend=BACKEND) as run:
        steps = script(run.task)
        for index, step in enumerate(steps):
            play(task_file, [step], on_write=lambda name, i=index: writes.append([i, name]))
    return writes


# The child: replay the task from a fresh seed, and SIGKILL itself right after write number N commits.
CHILD = r'''
import os, signal, sys
from tests.recovery_support import RUN_ID, BACKEND, play, script
from tests.support import fixed_run
task_file, n = sys.argv[1], int(sys.argv[2])
count = 0
def on_write(name):
    global count
    count += 1
    if count == n:
        os.kill(os.getpid(), signal.SIGKILL)
with fixed_run(task_file, RUN_ID, backend=BACKEND, fresh=False) as run:
    play(task_file, script(run.task), on_write=on_write)
raise RuntimeError("the run ended before write %d" % n)
'''


def tables(run) -> dict:
    """This run's effects in the sandbox and on the channel, by table and status (checks.helpers.run_effects)."""
    from checks.helpers import run_effects
    return run_effects(run)


def crash_and_resume(task_id: str, lose_checkpoint: bool = False, kill_at: int | None = None) -> dict:
    """The whole procedure for one task. Returns what the test asserts and the table prints:
    the last write, the three snapshots, the child's exit code, the writes made during the resume,
    the duplicates after it, and the task's check. lose_checkpoint deletes B's recovery state before the resume,
    to show that the test notices a recovery that does not have it. kill_at kills after an earlier write instead
    of the last, so the resume has work left: it shows the watch sees the resume's own writes."""
    from harness import turns
    from tests.support import check_run, fixed_run

    task_file = f"tasks/{task_id}.yaml"
    writes = survey(task_file)
    n = len(writes) if kill_at is None else kill_at
    last_step, last_write = writes[n - 1]
    with fixed_run(task_file, RUN_ID, backend=BACKEND) as run:          # a fresh seed for the crash
        before = tables(run)
    child = subprocess.run([sys.executable, "-c", CHILD, task_file, str(n)], cwd=str(ROOT),
                           capture_output=True, text=True, timeout=60, env=dict(os.environ))
    with fixed_run(task_file, RUN_ID, backend=BACKEND, fresh=False) as run:
        after_crash = tables(run)
        saved_after_crash = _saved_status(RUN_ID)
        if lose_checkpoint:
            from agent.durability import FILENAME
            from harness.paths import state_dir
            for suffix in ("", "-journal", "-wal", "-shm"):
                (state_dir() / (FILENAME + suffix)).unlink(missing_ok=True)
        during_resume = []
        replies = play(task_file, [("operator", "/resume")], on_write=during_resume.append)
        right_after_resume = _saved_status(RUN_ID)
        replies += play(task_file, script(run.task)[last_step + 1:], on_write=during_resume.append)
        after_resume = tables(run)
        saved_after_resume = _saved_status(RUN_ID)
    check = check_run(task_file, RUN_ID, replies=replies)
    return {"task": task_id, "writes": [name for _, name in writes], "last_write": last_write,
            "killed": child.returncode == -signal.SIGKILL, "child_stderr": child.stderr[-2000:],
            "before": before, "after_crash": after_crash, "after_resume": after_resume,
            "resumed_writes": during_resume, "check": check,
            "saved_after_crash": saved_after_crash, "right_after_resume": right_after_resume,
            "saved_after_resume": saved_after_resume, "original_request": script(_task(task_file))[0][1]}


def _task(task_file: str) -> dict:
    from harness import tasks
    return tasks.load(ROOT / task_file)


def _saved_status(session: str) -> dict:
    """What B's checkpoints hold for the run: the saved execution's status, the outside wait's status, and how
    many write calls the journal holds as prepared but not yet recorded."""
    from agent import outside, replay
    from agent.durability import Store

    record, wait = replay.saved(session), outside.current(session)
    return {"execution": record["state"]["status"] if record else None,
            "request": record["state"]["request"] if record else None,
            "wait": wait["state"]["status"] if wait else None,
            "pending_writes": len(Store().pending(session))}


def summary(effects: dict) -> str:
    """One snapshot as a table cell: this run's rows by table and status, such as "bookings: 3 pending"."""
    parts = []
    for table, by_status in effects["tables"].items():
        parts.append(f"{table}: " + ", ".join(f"{n} {status}" for status, n in sorted(by_status.items())))
    return "; ".join(parts) or "nothing"
