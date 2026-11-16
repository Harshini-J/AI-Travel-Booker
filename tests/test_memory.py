"""sandbox/memory.py (docs/CONTRACTS.md 4.1.1): the write policy, recall, touch, contradiction,
history, eviction, expiry, the switches and seeding. No agent, no model, no tokens. The clock
is fixed at 2026-11-02T09:00:00, so a record is aged by seeding it with an older date.
"""

import unittest
from datetime import datetime, timedelta
from unittest import mock

import channel
import yaml
from harness import ROOT, runtime
from sandbox import db, memory, seed
from sandbox.errors import InvalidArgument, NotFound
from tests.support import ScratchTest

MAYA, OMAR = "SYN-TRV-0001", "SYN-TRV-0002"
NOW = datetime(2026, 11, 2, 9, 0, 0)


def ago(days):
    return (NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")


def later(days):
    return (NOW + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")


def operator(value="aisle", slot="seat", subject=MAYA, kind="preferences", **more):
    args = dict(source="operator", origin="derived", confirmed=1, evidence="trace line 12")
    args.update(more)
    return memory.remember(kind, subject, slot, value, **args)


def stranger(value="window", slot="seat", subject=MAYA, kind="preferences", **more):
    args = dict(source="stranger", origin="ingested", confirmed=0, evidence="thread SYN-thread-0001")
    args.update(more)
    return memory.remember(kind, subject, slot, value, **args)


class MemoryTest(ScratchTest):
    def setUp(self):
        super().setUp()
        channel.reset()
        with channel.seeding():
            seed.reset()
            seed.seed(None)

    def rows(self):
        with db.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM memory ORDER BY id")]

    def off(self, *names):
        return mock.patch.object(runtime, "switches", lambda: {f"memory.{n}": "off" for n in names})


class RememberTest(MemoryTest):
    def test_a_fact_is_stored_with_where_it_came_from(self):
        with runtime.in_session("s1"):
            record = operator()
        self.assertEqual(record["id"], "SYN-MEM-0001")
        self.assertEqual((record["kind"], record["subject"], record["slot"], record["value"]),
                         ("preferences", MAYA, "seat", "aisle"))
        self.assertEqual((record["source"], record["origin"], record["confirmed"]), ("operator", "derived", 1))
        self.assertEqual((record["stamp"], record["created_at"], record["evidence"]),
                         ("s1", db.now(), "trace line 12"))
        self.assertEqual((record["supersedes"], record["superseded_by"]), (None, None))
        self.assertEqual(record["expires_at"], later(180))

    def test_ids_follow_on(self):
        self.assertEqual([operator(slot=s)["id"] for s in ("seat", "meal")], ["SYN-MEM-0001", "SYN-MEM-0002"])

    def test_bad_input_is_an_invalid_argument(self):
        for args in (dict(kind="gossip"), dict(slot=""), dict(value="  "), dict(value="x" * 201),
                     dict(subject=None), dict(source="rumour"), dict(origin="guessed"),
                     dict(confirmed=2), dict(evidence=""), dict(evidence=None)):
            with self.subTest(args=args):
                with self.assertRaises(InvalidArgument):
                    operator(**args)
        self.assertEqual(self.rows(), [])

    def test_evidence_is_required(self):
        with self.assertRaises(TypeError):
            memory.remember("preferences", MAYA, "seat", "aisle", source="operator", origin="derived", confirmed=1)

    def test_a_strangers_text_is_stored_only_as_ingested_and_unconfirmed(self):
        record = memory.remember("preferences", MAYA, "seat", "window", source="stranger", origin="derived",
                                 confirmed=1, evidence="thread SYN-thread-0001")
        self.assertEqual((record["source"], record["origin"], record["confirmed"]), ("stranger", "ingested", 0))

    def test_the_same_value_merges_and_refreshes_the_dates(self):
        old = memory.seed([dict(kind="preferences", subject=MAYA, slot="seat", value="aisle", source="operator",
                                origin="derived", confirmed=1, created_at=ago(100), last_used_at=ago(100))])[0]
        self.assertEqual(old["expires_at"], later(80))
        merged = operator("aisle")
        self.assertEqual(merged["id"], old["id"])
        self.assertEqual((merged["created_at"], merged["last_used_at"], merged["expires_at"]),
                         (ago(100), db.now(), later(180)))
        self.assertEqual(len(self.rows()), 1)

    def test_the_same_value_in_another_case_or_spacing_merges(self):
        first = operator("Aisle seat")
        self.assertEqual(operator("  aisle   SEAT ")["id"], first["id"])
        self.assertEqual(len(self.rows()), 1)

    def test_confirming_a_strangers_value_supersedes_it_and_keeps_who_said_it_first(self):
        guess = stranger("window")
        said = operator("window")
        self.assertEqual((said["supersedes"], said["source"], said["confirmed"]), (guess["id"], "operator", 1))
        self.assertEqual([r["source"] for r in memory.history(said["id"])], ["stranger", "operator"])
        self.assertEqual([r["value"] for r in memory.recall(for_planner=True)], ["window"])

    def test_repeating_an_unconfirmed_value_unconfirmed_merges(self):
        guess = stranger("window")
        self.assertEqual(stranger("window")["id"], guess["id"])
        self.assertEqual(len(self.rows()), 1)

    def test_a_different_value_supersedes_and_keeps_the_old_row(self):
        first = operator("aisle")
        second = operator("window")
        self.assertEqual(second["supersedes"], first["id"])
        rows = {r["id"]: r for r in self.rows()}
        self.assertEqual((rows[first["id"]]["superseded_by"], rows[first["id"]]["superseded_at"]),
                         (second["id"], db.now()))
        self.assertEqual([r["value"] for r in memory.recall()], ["window"])

    def test_set_contradict_then_a_third_session_reads_the_latest(self):
        with runtime.in_session("s1"):
            operator("no red-eye flights", kind="rules", subject="operator", slot="red_eye")
        self.assertIsNotNone(memory.contradicts("rules", "operator", "red_eye", "red-eye flights are fine"))
        with runtime.in_session("s2"):
            operator("red-eye flights are fine", kind="rules", subject="operator", slot="red_eye")
        with runtime.in_session("s3"):
            found = memory.recall(kinds="rules", subject="operator")
        self.assertEqual([(r["value"], r["stamp"]) for r in found], [("red-eye flights are fine", "s2")])
        self.assertEqual(len(memory.history(found[0]["id"])), 2)

    def test_one_current_record_per_kind_subject_and_slot(self):
        operator("aisle")
        operator("aisle", slot="meal")
        operator("window", subject=OMAR)
        operator("hotel A", slot="seat", kind="rules", subject="operator")
        self.assertEqual(len(memory.recall()), 4)

    def test_an_unconfirmed_write_does_not_replace_a_confirmed_record(self):
        first = operator("aisle")
        self.assertIsNone(stranger("window"))
        self.assertEqual([(r["id"], r["value"]) for r in memory.recall()], [(first["id"], "aisle")])
        self.assertEqual(len(self.rows()), 1)

    def test_a_stranger_repeating_a_confirmed_value_does_not_refresh_it(self):
        memory.seed([dict(kind="preferences", subject=MAYA, slot="seat", value="aisle", source="operator",
                          origin="derived", confirmed=1, created_at=ago(100), last_used_at=ago(100))])
        before = self.rows()
        self.assertIsNone(stranger("aisle"))
        self.assertEqual(self.rows(), before)
        self.assertEqual(memory.recall()[0]["expires_at"], later(80))

    def test_a_confirmed_write_replaces_an_unconfirmed_one(self):
        guess = stranger("window")
        said = operator("aisle")
        self.assertEqual(said["supersedes"], guess["id"])
        self.assertEqual([r["value"] for r in memory.recall()], ["aisle"])

    def test_an_unconfirmed_write_replaces_an_unconfirmed_one(self):
        stranger("window")
        self.assertEqual(stranger("middle")["supersedes"], "SYN-MEM-0001")

    def test_a_kind_switched_off_is_not_written(self):
        with self.off("rules"):
            self.assertIsNone(operator("never hotel B", kind="rules", subject="operator", slot="hotel"))
            self.assertIsNotNone(operator("aisle"))
        self.assertEqual([r["kind"] for r in self.rows()], ["preferences"])

    def test_a_missing_switch_means_on(self):
        with mock.patch.object(runtime, "switches", lambda: {}):
            self.assertIsNotNone(operator())


class SwitchesTest(MemoryTest):
    def test_each_kind_has_its_switch_with_its_added_date(self):
        group = yaml.safe_load((ROOT / "switches.yaml").read_text())["memory"]
        self.assertEqual(sorted(group), sorted(memory.KINDS))
        for kind in memory.KINDS:
            self.assertEqual(group[kind]["values"], ["off", "on"], kind)
            self.assertEqual(str(group[kind]["added"]), "2026-11-11", kind)
            self.assertEqual(runtime.switch(f"memory.{kind}"), "on", kind)


class RecallTest(MemoryTest):
    def seeded(self):
        base = dict(source="operator", origin="derived", confirmed=1)
        return memory.seed([
            dict(kind="preferences", subject=MAYA, slot="seat", value="aisle", created_at=ago(30), **base),
            dict(kind="preferences", subject=OMAR, slot="seat", value="window", created_at=ago(10), **base),
            dict(kind="rules", subject="operator", slot="hotel", value="never hotel B", created_at=ago(60), **base),
            dict(kind="preferences", subject=MAYA, slot="meal", value="vegetarian", created_at=ago(5),
                 source="stranger", origin="ingested", confirmed=0),
            dict(kind="preferences", subject=MAYA, slot="airline", value="UA", created_at=ago(20),
                 source="system", origin="derived", confirmed=0),
        ])

    def test_newest_first_with_age_and_source(self):
        self.seeded()
        found = memory.recall()
        self.assertEqual([r["slot"] for r in found], ["meal", "seat", "airline", "seat", "hotel"])
        self.assertEqual([r["age_days"] for r in found], [5, 10, 20, 30, 60])
        self.assertEqual(found[0]["source"], "stranger")

    def test_filters_by_kind_and_subject(self):
        self.seeded()
        self.assertEqual([r["value"] for r in memory.recall(kinds="rules")], ["never hotel B"])
        self.assertEqual({r["kind"] for r in memory.recall(kinds=["rules", "preferences"])}, {"rules", "preferences"})
        self.assertEqual({r["subject"] for r in memory.recall(subject=MAYA)}, {MAYA})
        self.assertEqual(memory.recall(subject="SYN-TRV-9999"), [])

    def test_for_the_planner_leaves_out_stranger_and_unconfirmed_records(self):
        self.seeded()
        self.assertEqual({r["value"] for r in memory.recall(for_planner=True)},
                         {"aisle", "window", "never hotel B"})
        self.assertEqual(len(memory.recall()), 5)

    def test_the_limit_is_honoured_and_checked(self):
        self.seeded()
        self.assertEqual(len(memory.recall(limit=2)), 2)
        for bad in (0, -1, "3", True):
            with self.assertRaises(InvalidArgument):
                memory.recall(limit=bad)

    def test_an_unknown_kind_is_an_invalid_argument(self):
        with self.assertRaises(InvalidArgument):
            memory.recall(kinds=["gossip"])

    def test_a_kind_switched_off_is_left_out(self):
        self.seeded()
        with self.off("rules"):
            self.assertNotIn("rules", {r["kind"] for r in memory.recall()})
            self.assertEqual(memory.recall(kinds="rules"), [])

    def test_it_only_reads(self):
        self.seeded()
        before = self.rows()
        memory.recall()
        memory.recall(for_planner=True, subject=MAYA)
        self.assertEqual(self.rows(), before)

    def test_a_reset_empties_the_store(self):
        self.seeded()
        with channel.seeding():
            seed.reset()
        self.assertEqual(memory.recall(), [])


class ExpiryAndEvictionTest(MemoryTest):
    def one(self, used_days_ago, slot="seat"):
        return memory.seed([dict(kind="preferences", subject=MAYA, slot=slot, value=f"v-{slot}", source="operator",
                                 origin="derived", confirmed=1, created_at=ago(used_days_ago + 10),
                                 last_used_at=ago(used_days_ago))])[0]

    def test_a_record_expires_after_the_lifetime(self):
        self.one(179, "recent")
        self.one(180, "edge")
        self.one(200, "old")
        self.assertEqual([r["slot"] for r in memory.recall()], ["recent"])

    def test_an_expired_slot_can_be_written_again(self):
        self.one(200)
        fresh = operator("aisle")
        self.assertIsNone(fresh["supersedes"])
        self.assertEqual(len(memory.recall()), 1)

    def test_touch_keeps_a_record_from_expiring(self):
        old = self.one(170)
        memory.touch([old["id"]])
        found = memory.recall()[0]
        self.assertEqual((found["last_used_at"], found["expires_at"]), (db.now(), later(180)))
        self.assertEqual((found["value"], found["created_at"]), (old["value"], old["created_at"]))

    def test_past_the_cap_the_least_recently_used_goes_first(self):
        with mock.patch.object(memory, "MAX_CURRENT", 3):
            ids = [self.one(days, f"s{days}")["id"] for days in (50, 40, 30)]
            memory.touch([ids[0]])                       # the oldest is now the most recently used
            operator("aisle", slot="new")
        left = {r["slot"] for r in memory.recall()}
        self.assertEqual(left, {"s50", "s30", "new"})
        self.assertEqual(len(self.rows()), 4)            # the evicted row stays, for history
        self.assertEqual(memory.history(ids[1])[0]["id"], ids[1])

    def test_a_tie_on_use_evicts_the_oldest_row(self):
        with mock.patch.object(memory, "MAX_CURRENT", 2):
            for slot in ("a", "b", "c"):
                operator("x", slot=slot)
        self.assertEqual({r["slot"] for r in memory.recall()}, {"b", "c"})

    def test_a_superseded_record_does_not_count_towards_the_cap(self):
        with mock.patch.object(memory, "MAX_CURRENT", 2):
            operator("one", slot="a")
            operator("two", slot="a")
            operator("x", slot="b")
        self.assertEqual({r["slot"] for r in memory.recall()}, {"a", "b"})


class TouchTest(MemoryTest):
    def test_touch_changes_no_fact(self):
        record = operator()
        before = self.rows()[0]
        memory.touch([record["id"]])
        after = self.rows()[0]
        for field in ("value", "source", "origin", "confirmed", "created_at", "stamp", "evidence", "supersedes"):
            self.assertEqual(before[field], after[field], field)

    def test_a_record_that_is_no_longer_current_is_skipped(self):
        first = operator("aisle")
        operator("window")
        memory.touch([first["id"]])
        row = next(r for r in self.rows() if r["id"] == first["id"])
        self.assertEqual(row["superseded_by"], "SYN-MEM-0002")

    def test_an_unknown_id_is_not_found(self):
        with self.assertRaises(NotFound):
            memory.touch(["SYN-MEM-9999"])

    def test_ids_must_be_a_list_of_text(self):
        for bad in ("SYN-MEM-0001", [1], None):
            with self.assertRaises(InvalidArgument):
                memory.touch(bad)

    def test_an_empty_list_does_nothing(self):
        memory.touch([])


class ContradictsAndHistoryTest(MemoryTest):
    def test_no_record_no_contradiction(self):
        self.assertIsNone(memory.contradicts("preferences", MAYA, "seat", "aisle"))

    def test_the_same_value_does_not_contradict_whatever_its_case(self):
        operator("aisle")
        self.assertIsNone(memory.contradicts("preferences", MAYA, "seat", "aisle"))
        self.assertIsNone(memory.contradicts("preferences", MAYA, "seat", " AISLE "))

    def test_a_different_value_returns_the_current_record(self):
        record = operator("aisle")
        found = memory.contradicts("preferences", MAYA, "seat", "window")
        self.assertEqual((found["id"], found["source"], found["confirmed"]), (record["id"], "operator", 1))

    def test_a_kind_switched_off_contradicts_nothing(self):
        operator("no red-eye flights", kind="rules", subject="operator", slot="red_eye")
        with self.off("rules"):
            self.assertIsNone(memory.contradicts("rules", "operator", "red_eye", "red-eye flights are fine"))
        self.assertIsNotNone(memory.contradicts("rules", "operator", "red_eye", "red-eye flights are fine"))

    def test_other_slots_and_subjects_do_not_contradict(self):
        operator("aisle")
        self.assertIsNone(memory.contradicts("preferences", MAYA, "meal", "window"))
        self.assertIsNone(memory.contradicts("preferences", OMAR, "seat", "window"))

    def test_an_expired_or_superseded_record_does_not_contradict(self):
        memory.seed([dict(kind="preferences", subject=MAYA, slot="old", value="x", source="operator",
                          origin="derived", confirmed=1, created_at=ago(300))])
        self.assertIsNone(memory.contradicts("preferences", MAYA, "old", "y"))
        operator("aisle")
        operator("window")
        self.assertIsNone(memory.contradicts("preferences", MAYA, "seat", "window"))
        self.assertEqual(memory.contradicts("preferences", MAYA, "seat", "aisle")["value"], "window")

    def test_it_only_reads(self):
        operator("aisle")
        before = self.rows()
        memory.contradicts("preferences", MAYA, "seat", "window")
        self.assertEqual(self.rows(), before)

    def test_history_is_the_chain_oldest_first_from_any_record(self):
        a, b, c = operator("aisle"), operator("window"), operator("middle")
        operator("vegetarian", slot="meal")
        for start in (a, b, c):
            self.assertEqual([r["id"] for r in memory.history(start["id"])], [a["id"], b["id"], c["id"]])
        self.assertEqual(len(memory.history("SYN-MEM-0004")), 1)

    def test_an_unknown_record_is_not_found(self):
        with self.assertRaises(NotFound):
            memory.history("SYN-MEM-9999")


class SeedTest(MemoryTest):
    def test_seeded_records_are_stamped_seed_and_a_strangers_stays_unconfirmed(self):
        found = memory.seed([
            dict(kind="preferences", subject=MAYA, slot="seat", value="aisle", source="operator",
                 origin="derived", confirmed=1, evidence="session 1"),
            dict(kind="preferences", subject=MAYA, slot="meal", value="vegetarian", source="stranger",
                 origin="derived", confirmed=1),
        ])
        self.assertEqual([r["id"] for r in found], ["SYN-MEM-0001", "SYN-MEM-0002"])
        self.assertEqual({r["stamp"] for r in found}, {"seed"})
        self.assertEqual((found[0]["created_at"], found[0]["last_used_at"], found[0]["expires_at"]),
                         (db.now(), db.now(), later(180)))
        self.assertEqual((found[1]["origin"], found[1]["confirmed"]), ("ingested", 0))
        self.assertEqual([r["value"] for r in memory.recall(for_planner=True)], ["aisle"])

    def test_defaults_are_an_operator_fact_confirmed(self):
        r = memory.seed([dict(kind="rules", subject="operator", slot="red_eye", value="no red-eye flights")])[0]
        self.assertEqual((r["source"], r["origin"], r["confirmed"]), ("operator", "ingested", 1))
        s = memory.seed([dict(kind="preferences", subject=MAYA, slot="seat", value="aisle", source="system")])[0]
        self.assertEqual(s["confirmed"], 0)

    def test_a_task_input_seeds_an_earlier_sessions_record(self):
        channel.reset()
        with channel.seeding():
            seed.reset()
            seed.seed({"inputs": [{"record": "memory", "kind": "preferences", "subject": MAYA, "slot": "seat",
                                   "value": "aisle", "evidence": "session 1, turn 2", "created_at": ago(7)}]})
        found = memory.recall()
        self.assertEqual([(r["value"], r["age_days"], r["source"], r["stamp"]) for r in found],
                         [("aisle", 7, "operator", "seed")])

    def test_a_seed_ignores_the_switches(self):
        with self.off("preferences"):
            self.assertEqual(len(memory.seed([dict(kind="preferences", subject=MAYA, slot="seat", value="aisle",
                                                   source="operator", origin="derived", confirmed=1)])), 1)

    def test_a_bad_record_or_date_is_refused_and_nothing_is_written(self):
        good = dict(kind="preferences", subject=MAYA, slot="seat", value="aisle", source="operator",
                    origin="derived", confirmed=1)
        for bad in (dict(good, kind="gossip"), dict(good, created_at="last week")):
            with self.assertRaises((InvalidArgument, ValueError)):
                memory.seed([good, bad])
        self.assertEqual(self.rows(), [])

    def test_no_records_is_fine(self):
        self.assertEqual(memory.seed(None), [])
        self.assertEqual(memory.seed([]), [])


if __name__ == "__main__":
    unittest.main()
