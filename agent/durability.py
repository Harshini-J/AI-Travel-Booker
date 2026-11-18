"""Durable snapshots and a journal at the actual side-effect boundary.

Unlike agent.checkpoints (plan assertions), these records survive process death.
Only synchronous persistence is implemented here. The service must still save
its continuation before a write; a call journal alone cannot resume an agent loop.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import sqlite3
from pathlib import Path

from harness.paths import state_dir
from sandbox.errors import SandboxError

FILENAME = "agent-state.sqlite3"
SCHEMA_VERSION = 1


class Conflict(RuntimeError):
    """A stale snapshot or different arguments tried to replace saved work."""


class RecoveryRequired(SandboxError):
    code = "recovery_required"


def _json(value):
    # Reject NaN, handles and non-string dictionary keys rather than silently
    # storing a value that cannot round-trip to the same execution arguments.
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if json.loads(encoded) != value:
        raise ValueError("checkpoint data must round-trip as JSON")
    return encoded


@contextlib.contextmanager
def execution_lock(identity: str, *, blocking=True):
    """One writer across threads AND processes. Stop intake uses a separate path.

    Do not unlink lock files while another process may have them open: recreating
    a pathname would give concurrent processes different lock inodes.
    """
    folder = state_dir() / "agent-locks"
    folder.mkdir(exist_ok=True)
    name = hashlib.sha256(identity.encode()).hexdigest() + ".lock"
    with (folder / name).open("a+b") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


class Store:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else state_dir() / FILENAME

    @contextlib.contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA synchronous=FULL")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, SCHEMA_VERSION):
                raise ValueError(f"unsupported durable-state version {version}")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS snapshots (
                    run_key TEXT PRIMARY KEY, revision INTEGER NOT NULL,
                    body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS calls (
                    run_key TEXT NOT NULL, call_id TEXT NOT NULL,
                    tool TEXT NOT NULL, arguments TEXT NOT NULL,
                    effect_key TEXT NOT NULL, owner TEXT NOT NULL,
                    status TEXT NOT NULL, result TEXT, reason TEXT,
                    PRIMARY KEY (run_key, call_id));
            """)
            conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            conn.commit()
            with conn:
                yield conn
        finally:
            conn.close()

    def load(self, run_key):
        with self.connect() as conn:
            row = conn.execute("SELECT revision,body FROM snapshots WHERE run_key=?", (run_key,)).fetchone()
        return None if row is None else {"revision": row["revision"], "state": json.loads(row["body"])}

    def save(self, run_key, state, *, expected_revision):
        body = _json(state)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT revision FROM snapshots WHERE run_key=?", (run_key,)).fetchone()
            current = row[0] if row else 0
            if current != expected_revision:
                raise Conflict(f"snapshot revision changed: expected {expected_revision}, found {current}")
            revision = current + 1
            conn.execute("INSERT INTO snapshots VALUES (?,?,?) ON CONFLICT(run_key) "
                         "DO UPDATE SET revision=excluded.revision,body=excluded.body",
                         (run_key, revision, body))
        return revision

    def prepare(self, run_key, call_id, tool, arguments, effect_key, owner):
        if not all(isinstance(x, str) and x.strip() for x in (run_key, call_id, tool, effect_key, owner)):
            raise ValueError("durable calls require nonempty identities")
        encoded = _json(arguments)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM calls WHERE run_key=? AND call_id=?", (run_key, call_id)).fetchone()
            if row:
                if (row["tool"], row["arguments"], row["effect_key"], row["owner"]) != (tool, encoded, effect_key, owner):
                    raise Conflict("saved call identity/arguments cannot change on replay")
            else:
                conn.execute("INSERT INTO calls VALUES (?,?,?,?,?,?, 'pending',NULL,NULL)",
                             (run_key, call_id, tool, encoded, effect_key, owner))
        return self.call(run_key, call_id)

    def call(self, run_key, call_id):
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM calls WHERE run_key=? AND call_id=?", (run_key, call_id)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["arguments"] = json.loads(result["arguments"])
        result["result"] = json.loads(result["result"]) if result["result"] is not None else None
        return result

    def pending(self, run_key):
        with self.connect() as conn:
            ids = [r[0] for r in conn.execute("SELECT call_id FROM calls WHERE run_key=? "
                                            "AND status IN ('pending','uncertain') ORDER BY rowid", (run_key,))]
        return [self.call(run_key, ident) for ident in ids]

    def mark(self, run_key, call_id, status, *, result=None, reason=None):
        if status not in {"completed", "uncertain", "rejected"}:
            raise ValueError("invalid call status")
        encoded = _json(result) if result is not None else None
        with self.connect() as conn:
            changed = conn.execute("UPDATE calls SET status=?,result=?,reason=? WHERE run_key=? AND call_id=?",
                                   (status, encoded, reason, run_key, call_id)).rowcount
            if changed != 1:
                raise KeyError(call_id)


def execute_write(*, run_key, call_id, tool, arguments, key, owner, invoke,
                  recover, trace=None, store=None):
    """Save final arguments, reconcile, then execute at most one new attempt.

    recover(key) returns {happened: False} or {happened: True, tool, stamp,
    result}. It must be authoritative. invoke receives the SAVED arguments and
    key. Every exception after invoking is reconciled, including a broken result.
    A missing effect is retriable on the next authorized call; an unreadable or
    ambiguous outcome is held. No blind retries or model-generated replacements.
    """
    store = store or Store()

    def event(exit_name):
        if trace:
            trace.event("write_recovery", tool=tool, key=key, call_id=call_id, exit=exit_name)

    def uncertain(reason):
        store.mark(run_key, call_id, "uncertain", reason=reason)
        event("escalate")
        raise RecoveryRequired(reason, "Hold the run; reconcile the saved call before another write.")

    def lookup():
        try:
            found = recover(key)
            if not isinstance(found, dict) or type(found.get("happened")) is not bool:
                return uncertain("Recovery read returned no authoritative outcome.")
            if found["happened"]:
                if found.get("tool") != tool or found.get("stamp") != owner or "result" not in found:
                    return uncertain("Recovery evidence does not match the saved tool and owner.")
                _json(found["result"])
            return found
        except RecoveryRequired:
            raise
        except Exception:
            return uncertain("The write outcome cannot be read.")

    with execution_lock("write:" + run_key + ":" + call_id):
        saved = store.prepare(run_key, call_id, tool, arguments, key, owner)
        if saved["status"] == "completed":
            event("recorded")
            return saved["result"]
        if saved["status"] == "rejected":
            raise RecoveryRequired("The saved call was rejected.", "Review its arguments before creating a new call.")
        found = lookup()
        if found["happened"]:
            store.mark(run_key, call_id, "completed", result=found["result"])
            event("carry_on")
            return found["result"]
        event("retry_same_key")
        try:
            result = invoke(saved["arguments"], saved["effect_key"])
            _json(result)
        except Exception as exc:
            found = lookup()
            if found["happened"]:
                store.mark(run_key, call_id, "completed", result=found["result"])
                event("carry_on")
                return found["result"]
            if isinstance(exc, SandboxError):
                store.mark(run_key, call_id, "rejected", reason=exc.code)
                raise
            store.mark(run_key, call_id, "uncertain",
                       reason="Authoritative read found no effect after failure; saved call may be retried.")
            if isinstance(exc, (TimeoutError, ConnectionError, sqlite3.OperationalError)):
                # Registry retries are bounded. This retry is justified by a
                # successful read proving absence, never by timeout alone.
                raise
            raise RecoveryRequired("The write failed; an authoritative read found no effect.",
                                   "Retry this saved call with the same key, after operator review.") from exc
        store.mark(run_key, call_id, "completed", result=result)
        return result


def reset():
    """Called only with sandbox reset, never by make serve."""
    for suffix in ("", "-journal", "-wal", "-shm"):
        (state_dir() / (FILENAME + suffix)).unlink(missing_ok=True)
