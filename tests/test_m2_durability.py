"""Recovery at real sandbox writes, including SIGKILL in another process."""
import json
import os
import signal
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from agent.durability import Conflict, RecoveryRequired, Store, execute_write
from agent import registry
from harness import runtime
from sandbox import bookings, db, effects, seed, trips
from tests.support import ScratchTest, fixed_run

TASK = "tasks/t01_in_policy.yaml"
TRIP = dict(traveller_id="SYN-TRV-0001", origin="JFK", destination="ORD",
            depart_date="2026-11-12", return_date="2026-11-14",
            purpose="Workshop", thread_id="SYN-thread-0900")


class SnapshotTest(ScratchTest):
    def test_reopen_and_compare_and_set(self):
        store = Store()
        state = {"request": "book", "plan": {"steps": []}, "status": "held"}
        self.assertEqual(store.save("run", state, expected_revision=0), 1)
        self.assertEqual(Store().load("run"), {"revision": 1, "state": state})
        with self.assertRaises(Conflict):
            store.save("run", {"status": "running"}, expected_revision=0)
        self.assertEqual(Store().load("run")["state"], state)

    def test_concurrent_snapshot_update_has_one_winner(self):
        Store().save("run", {}, expected_revision=0)
        def update(n):
            try:
                return Store().save("run", {"n": n}, expected_revision=1)
            except Conflict:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(update, [1, 2]))
        self.assertCountEqual(outcomes, [2, "conflict"])

    def test_nonserializable_data_and_unknown_version_fail_closed(self):
        for state in ({"file": object()}, {1: "changed by JSON"}, {"x": float("nan")}):
            with self.assertRaises((TypeError, ValueError)):
                Store().save("run", state, expected_revision=0)
        self.assertIsNone(Store().load("run"))
        conn = sqlite3.connect(Store().path)
        try:
            conn.execute("PRAGMA user_version=999")
        finally:
            conn.close()
        with self.assertRaises(ValueError):
            Store().load("run")

    def test_seed_resets_checkpoints(self):
        Store().save("run", {"status": "waiting"}, expected_revision=0)
        seed.reset()
        self.assertIsNone(Store().load("run"))

    def test_cannot_change_pending_call_arguments(self):
        store = Store()
        store.prepare("run", "call", "send", {"text": "one"}, "key", "run")
        with self.assertRaises(Conflict):
            store.prepare("run", "call", "send", {"text": "two"}, "key", "run")
        self.assertEqual(store.pending("run")[0]["arguments"], {"text": "one"})


class ThreeExitsTest(ScratchTest):
    def call(self, invoke, recover):
        return execute_write(run_key="run", call_id="call", tool="write",
                             arguments={"fixed": 1}, key="key", owner="run",
                             invoke=invoke, recover=recover)

    def test_absence_executes_saved_arguments_and_completed_call_is_not_repeated(self):
        write = mock.Mock(return_value={"id": "one"})
        read = mock.Mock(return_value={"happened": False})
        self.assertEqual(self.call(write, read), {"id": "one"})
        self.assertEqual(self.call(write, read), {"id": "one"})
        write.assert_called_once_with({"fixed": 1}, "key")

    def test_existing_effect_is_recovered_without_invocation(self):
        write = mock.Mock()
        result = self.call(write, lambda _: {"happened": True, "tool": "write",
                                             "stamp": "run", "result": {"id": "old"}})
        self.assertEqual(result, {"id": "old"})
        write.assert_not_called()

    def test_unreadable_or_wrong_owner_never_invokes(self):
        cases = [mock.Mock(side_effect=sqlite3.OperationalError("unreadable")),
                 lambda _: {"happened": True, "tool": "write", "stamp": "other", "result": {}},
                 lambda _: {"happened": "false"}]
        for read in cases:
            with self.subTest(read=read):
                write = mock.Mock()
                with self.assertRaises(RecoveryRequired):
                    self.call(write, read)
                write.assert_not_called()
                self.assertEqual(Store().pending("run")[0]["status"], "uncertain")

    def test_lost_response_recovers_committed_write(self):
        read = mock.Mock(side_effect=[{"happened": False},
                        {"happened": True, "tool": "write", "stamp": "run", "result": {"id": "ok"}}])
        write = mock.Mock(side_effect=TimeoutError("response lost"))
        self.assertEqual(self.call(write, read), {"id": "ok"})
        write.assert_called_once()

    def test_failed_write_with_no_effect_retains_same_retry_intent(self):
        with self.assertRaises(TimeoutError):
            self.call(mock.Mock(side_effect=TimeoutError()), lambda _: {"happened": False})
        saved = Store().pending("run")[0]
        self.assertEqual((saved["effect_key"], saved["arguments"]), ("key", {"fixed": 1}))
        self.assertEqual(self.call(lambda args, key: {"id": "retry"},
                                   lambda _: {"happened": False}), {"id": "retry"})


def approve_cancellation_fixture(name, args):
    """Low-level crash tests have no routed request, so explicitly approve the flag."""
    if name == "request_cancellation":
        from agent import approvals, control
        from policy.hook import load
        control.read()  # initialize the operator-control table
        ident, status = approvals.proposal(name, args, "request_cancellation/unresolved_scope", load()[1])
        if status == "pending":
            approvals.decide(ident, True)


CHILD = r'''
import json, os, signal, sys
from unittest import mock
from agent import registry
from harness import runtime
from sandbox import bookings, drafts, trips
from tests.support import fixed_run
from tests.test_m2_durability import approve_cancellation_fixture
name, arguments, point = sys.argv[1:]
args = json.loads(arguments)
module = {"create_trip": trips, "draft_booking": bookings,
          "request_cancellation": bookings, "draft_message": drafts}[name]
original = getattr(module, name)
def interrupted(*a, **kw):
    from agent.durability import Store
    # Approval previews simulate the write inside a rollback transaction.
    # Crash only at the journaled effect boundary, never during that preview.
    if not Store().pending("crash-run"):
        return original(*a, **kw)
    if point == "before":
        os.kill(os.getpid(), signal.SIGKILL)
    value = original(*a, **kw)
    os.kill(os.getpid(), signal.SIGKILL)
with fixed_run("tasks/t01_in_policy.yaml", "crash-run", fresh=False):
    with mock.patch.object(module, name, interrupted):
        approve_cancellation_fixture(name, args)
        result = registry.dispatch(name, args, trace=runtime.trace("crash-run"),
                                   switch=lambda _: "off")
    raise RuntimeError(str(result))
'''


class ProcessKillTest(ScratchTest):
    def arguments(self, name):
        if name == "create_trip":
            return TRIP
        trip = trips.create_trip(**TRIP, key="fixture-trip")
        if name == "draft_booking":
            return {"trip_id": trip["id"], "kind": "flight", "item_id": "SYN-FL-UA200-20261112"}
        if name == "draft_message":
            return {"kind": "options", "to_email": "maya.chen@syn-corp.example",
                    "body": "Options", "trip_id": trip["id"], "thread_id": TRIP["thread_id"]}
        booking = bookings.draft_booking(trip["id"], "flight", "SYN-FL-UA200-20261112", "fixture-booking")
        return {"booking_id": booking["id"], "reason": "changed plans"}

    def test_each_write_survives_kill_before_or_after_its_effect(self):
        for name in sorted(registry.WRITES - {"send"}):
            for point in ("before", "after"):
                with self.subTest(tool=name, point=point):
                    with fixed_run(TASK, "crash-run"):
                        args = self.arguments(name)
                    killed = subprocess.run([sys.executable, "-c", CHILD, name, json.dumps(args), point],
                                            capture_output=True, text=True, timeout=20)
                    self.assertEqual(killed.returncode, -signal.SIGKILL, killed.stderr)
                    key = registry.effect_key(name, args, "crash-run")
                    pending = Store().pending("crash-run")
                    self.assertEqual(len(pending), 1)
                    self.assertEqual(pending[0]["effect_key"], key)
                    with fixed_run(TASK, "crash-run", fresh=False):
                        self.assertEqual(effects.effect_for_key(key)["happened"], point == "after")
                        result = registry.dispatch(name, args, trace=runtime.trace("crash-run"),
                                                   switch=lambda _: "off")
                        self.assertFalse(result.is_error, result)
                        recovered = registry.dispatch(name, args, trace=runtime.trace("crash-run"),
                                                      switch=lambda _: "off")
                        self.assertFalse(recovered.is_error, recovered)
                        self.assertEqual(result.content["id"], recovered.content["id"])
                        self.assertTrue(effects.effect_for_key(key)["happened"])
                        self.assertEqual(Store().pending("crash-run"), [])
                        table, column = {"create_trip": ("trips", "key"),
                                         "draft_booking": ("bookings", "key"),
                                         "draft_message": ("messages", "key"),
                                         "request_cancellation": ("bookings", "cancel_key")}[name]
                        with db.connect() as conn:
                            self.assertEqual(conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {column}=?",
                                                          (key,)).fetchone()[0], 1)

    def test_registry_hook_still_precedes_recovered_write(self):
        with fixed_run(TASK, "crash-run"):
            args = TRIP
            trace = runtime.trace("crash-run")
            self.assertFalse(registry.dispatch("create_trip", args, trace=trace).is_error)
            denied = registry.dispatch("create_trip", args, trace=trace, hook=lambda *_: False)
            self.assertTrue(denied.is_error)
            self.assertEqual(denied.content["code"], "denied")


class UnresolvedWriteGuardTest(ScratchTest):
    def test_unreadable_previous_write_blocks_a_different_effect_and_queues_hold(self):
        from sandbox import queue
        with fixed_run(TASK, "crash-run"):
            first_key = registry.effect_key("create_trip", TRIP, "crash-run")
            Store().prepare("crash-run", first_key, "create_trip", TRIP, first_key, "crash-run")
            different = {**TRIP, "depart_date": "2026-11-13"}
            with mock.patch.object(registry.trips, "create_trip") as write:
                result = registry.dispatch("create_trip", different, trace=runtime.trace("crash-run"))
            self.assertTrue(result.is_error)
            self.assertEqual(result.content["code"], "recovery_required")
            write.assert_not_called()
            self.assertEqual(queue.held("crash-run")["status"], "held")
            self.assertEqual(Store().pending("crash-run")[0]["arguments"], TRIP)
