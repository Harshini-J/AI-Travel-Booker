"""Show what the last run.py run added to the sandbox: the rows that are not in the seed.

    .venv/bin/python ops/video/new_rows.py tasks/t01_in_policy.yaml

It seeds a scratch sandbox with the task's inputs (the same seed run.py uses), then lists every booking, message and trip in
state/runs/ that the seed does not hold, and every booking whose status the run changed. Nothing in state/ is written.
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SHOW = {"trips": "id, traveller_id, origin, destination, depart_date, status",
        "bookings": "id, traveller_id, kind, item_id, price, status",
        "messages": "id, thread_id, kind, to_email, status"}


def rows(db, table, cols):
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    return {r[0]: r for r in c.execute(f"select {cols} from {table}")}


def main(task):
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, PROJECT_STATE_DIR=tmp)
        subprocess.run([sys.executable, "-m", "harness.seed", "--task", task], cwd=ROOT, env=env, check=True,
                       capture_output=True)
        seed_db, run_db = Path(tmp) / "travel.sqlite3", ROOT / "state/runs/travel.sqlite3"
        for table, cols in SHOW.items():
            before, after = rows(seed_db, table, cols), rows(run_db, table, cols)
            new = [r for k, r in after.items() if k not in before]
            changed = [(before[k], r) for k, r in after.items() if k in before and before[k] != r]
            print(f"{table}: {len(new)} new, {len(changed)} changed")
            for r in new:
                print("  NEW    ", " | ".join(str(x) for x in r))
            for old, r in changed:
                print("  CHANGED", " | ".join(str(x) for x in old), "->", r[-1])


if __name__ == "__main__":
    main(sys.argv[1])
