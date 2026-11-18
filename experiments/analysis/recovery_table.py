"""Print the recovery test's table for M2.md (Part 1, task 2): for every test task that writes, what the sandbox held
before the run, after a SIGKILL right after its last write committed, and after the resume in a new process.

    .venv/bin/python experiments/analysis/recovery_table.py

Free: it runs on the scripted fake model (tests/recovery_support.py) in a temporary folder of its own, and leaves
your sandbox, results and traces untouched. tests/test_recovery.py asserts the same procedure.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from harness.paths import RESULTS_ENV, STATE_ENV, TRACES_ENV  # noqa: E402


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update({STATE_ENV: str(Path(tmp) / "state" / "runs"), RESULTS_ENV: str(Path(tmp) / "results"),
                           TRACES_ENV: str(Path(tmp) / "traces")})
        from tests.recovery_support import WRITING_TASKS, crash_and_resume, summary

        print("| Task | Writes | Killed right after | Before the run | After the crash | After the resume "
              "| Writes the resume made | Duplicates | Check |")
        print("|---|---|---|---|---|---|---|---|---|")
        for task_id in WRITING_TASKS:
            r = crash_and_resume(task_id)
            print(f"| {task_id} | {len(r['writes'])} | {r['last_write']} (write {len(r['writes'])}) "
                  f"| {summary(r['before'])} | {summary(r['after_crash'])} | {summary(r['after_resume'])} "
                  f"| {len(r['resumed_writes'])} | {r['after_resume']['duplicates']['total']} "
                  f"| {'passes' if r['check']['passed'] else 'fails: ' + r['check']['reason']} |")


if __name__ == "__main__":
    main()
