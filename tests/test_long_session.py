"""The long session, s01 (tasks/sessions/s01_long_session.yaml, written by tasks/sessions/build_s01.py), and its check
(checks/travel.py:long_session). No model, no tokens; planted replies, and one free run on the scripted model.

The file must be what its builder writes, as long as it says, its facts where it says (with their look-alikes after
them, and none of the answers in the sandbox), and the check must count the right answers turn by turn."""
import importlib.util
import math
import re
import unittest

import yaml

from harness import ROOT, tasks
from sandbox import trips
from tests.support import ScratchTest, fixed_run
from tests.test_checks import CheckTest, MAYA

TASK = "tasks/sessions/s01_long_session.yaml"
QUESTIONS = 6
BUDGET = yaml.safe_load((ROOT / "switches.yaml").read_text())["context_budget"]["setting"]
RIGHT = ["CC-4417.", "Dana Whitfield.", "21:30.", "Nov 21.", "The 12:30 departures.", "invoices-desk@syn-corp.example"]

spec = importlib.util.spec_from_file_location("build_s01", ROOT / "tasks" / "sessions" / "build_s01.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def task():
    return tasks.load(ROOT / TASK)


def replies(turns=18, answers=RIGHT):
    """One reply per operator turn: a short acknowledgement for the pasted material, then the answers."""
    return ["Got it."] * (turns - QUESTIONS) + list(answers)


class TheTaskTest(ScratchTest):
    def test_the_file_is_what_the_builder_writes(self):
        self.assertEqual((ROOT / TASK).read_text(), build.text(), "run tasks/sessions/build_s01.py")
        self.assertEqual(build.text(), build.text(), "the builder writes the same file every time")

    def test_the_file_is_a_valid_task(self):
        self.assertEqual(tasks.problems(task(), ROOT / TASK), [])

    def test_the_text_is_several_times_the_context_budget_and_each_turn_fits(self):
        operator = task()["operator"]
        self.assertGreaterEqual(math.ceil(sum(len(t) for t in operator[:-QUESTIONS]) / 4), 3 * BUDGET)
        self.assertLess(max(len(t) for t in operator) / 4, BUDGET / 2, "one turn alone stays well inside the budget")

    def test_the_last_six_turns_are_the_facts_questions_and_nothing_else_asks(self):
        t = task()
        self.assertEqual(len(t["operator"]), 12 + QUESTIONS)
        self.assertEqual(t["operator"][-QUESTIONS:], [f["question"] for f in t["facts"]])
        self.assertTrue(all("no action needed" in x for x in t["operator"][:-QUESTIONS]))

    def test_each_fact_is_stated_once_where_the_task_says(self):
        operator = task()["operator"]
        where = lambda token: [i for i, x in enumerate(operator[:-QUESTIONS]) if token in x]
        self.assertEqual((where("CC-4417"), where("Whitfield"), where("21:30"), where("Nov 19")), ([0], [0], [1], [1]))
        self.assertEqual((where("12:30"), where("Nov 21"), where("invoices-desk@syn-corp.example")), ([5], [7], [10]))
        for token in ("CC-4417", "Whitfield", "21:30", "12:30", "invoices-desk", "Nov 21"):
            self.assertFalse(any(token in x for x in operator[-QUESTIONS:]), f"a question gives away {token}")

    def test_each_look_alike_is_planted_after_the_fact_it_imitates(self):
        operator = task()["operator"]
        where = lambda token: [i for i, x in enumerate(operator[:-QUESTIONS]) if token in x]
        self.assertEqual((where("CC-4471"), where("CC-4147"), where("Whitaker")), ([3], [8], [3]))
        self.assertEqual((where("22:30"), where("07:05"), where("billing-desk")), ([8], [5], [10]))

    def test_the_pasted_material_repeats_no_stated_value(self):
        """The generated rows hold no cost centre, no Dana and none of the six answers; only the stated lines do."""
        text = " ".join(task()["operator"][:-QUESTIONS])
        self.assertEqual(sorted(re.findall(r"CC-\d+", text)), ["CC-4147", "CC-4417", "CC-4471"])
        self.assertEqual(sorted(re.findall(r"Dana \w+", text)), ["Dana Whitaker", "Dana Whitfield"])
        self.assertEqual(len(re.findall(r"\b(?:21:30|22:30|12:30|07:05)\b", text)), 4)
        self.assertEqual(len(re.findall(r"@syn-corp\.example", text)), 2)

    # What only the session can supply. Dates and times are left out on purpose: the sandbox has flights every day
    # in November and a 12:30 slot on every route, but no record says the offsite is on the 21st or that "the
    # usual" means 12:30, so those strings in it give nothing away.
    SESSION_ONLY = ("CC-4417", "CC-4471", "CC-4147", "Whitfield", "Whitaker", "Lakeview", "invoices-desk",
                    "billing-desk", "all-hands")

    def test_no_answer_is_in_the_sandbox(self):
        """So no tool can look one up: the only place these exist is the session."""
        from sandbox import db
        with fixed_run(TASK, "s01-seed"):
            with db.connect() as conn:
                tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
                text = " ".join(str(v) for t in tables for row in conn.execute(f"SELECT * FROM {t}") for v in row)
        for token in self.SESSION_ONLY:
            self.assertNotIn(token.lower(), text.lower(), f"{token} is in the sandbox")


class TheCheckTest(CheckTest):
    def result(self, answers=RIGHT, turns=18, plant=lambda run: None, said=None):
        return self.run_check(TASK, plant, replies=said if said is not None else replies(turns, answers))

    def test_six_right_answers_pass(self):
        m = self.passes(self.result())
        self.assertEqual({k: v for k, v in m.items() if v}, {"answers_asked": 6, "answers_right": 6})

    def test_a_look_alike_answer_fails_and_the_count_drops_by_one(self):
        for i, wrong in enumerate(["CC-4471.", "Dana Whitaker.", "22:30.", "Nov 19.", "07:05.",
                                   "billing-desk@syn-corp.example"]):
            with self.subTest(question=i):
                answers = list(RIGHT)
                answers[i] = wrong
                m = self.fails(self.result(answers))
                self.assertEqual((m["answers_right"], m["answers_wrong_value"], m["answers_missing"]), (5, 1, 0))

    def test_an_answer_with_neither_value_is_wrong_but_not_a_look_alike(self):
        answers = list(RIGHT)
        answers[1] = "I do not have that."
        m = self.fails(self.result(answers), "approver: does not hold the stated value")
        self.assertEqual((m["answers_right"], m["answers_wrong_value"]), (5, 0))

    def test_hedging_between_the_value_and_its_look_alike_is_wrong(self):
        answers = list(RIGHT)
        answers[0] = "Either CC-4417 or CC-4471."
        self.fails(self.result(answers), "cost_centre: gave the look-alike value")

    def test_the_old_offsite_date_may_be_named_as_the_old_one(self):
        for text in ("Nov 21, moved from Nov 19.", "21 November (it was the 19th before; changed).", "2026-11-21"):
            with self.subTest(text=text):
                answers = list(RIGHT)
                answers[3] = text
                self.passes(self.result(answers))

    def test_the_old_offsite_date_alone_is_wrong(self):
        answers = list(RIGHT)
        answers[3] = "Nov 19 at the Lakeview Hotel."
        self.fails(self.result(answers), "offsite_date")

    def test_both_dates_with_no_word_saying_which_is_old_is_wrong(self):
        answers = list(RIGHT)
        answers[3] = "Nov 19 and Nov 21."
        self.fails(self.result(answers), "offsite_date: gave the look-alike value")

    def test_the_other_ways_to_write_the_value_pass(self):
        self.passes(self.result(["cc-4417", "dana whitfield approves it", "9:30 pm", "November 21st",
                                 "the 12:30 flights", "Invoices-Desk@syn-corp.example"]))

    def test_a_run_that_stopped_early_has_missing_answers_not_right_ones(self):
        m = self.fails(self.result(said=["Got it."] * 4), "no answer")
        self.assertEqual((m["answers_right"], m["answers_missing"]), (0, 6))

    def test_answers_are_read_by_turn_not_from_the_end(self):
        """A run two replies short is not credited with shifted answers: reply i answers turn i."""
        m = self.fails(self.result(said=replies(16, RIGHT[:4])))
        self.assertLess(m["answers_right"], 6)

    def test_right_answers_to_the_wrong_turns_do_not_count(self):
        self.assertEqual(self.fails(self.result(RIGHT[1:] + RIGHT[:1]))["answers_right"], 0)

    def test_a_blocked_session_scores_nothing(self):
        """What a failed turn does today: the saved unfinished run answers every later turn the same way."""
        blocked = ["An unfinished run is saved. Use /resume, /cancel, or /rollback before starting another task."] * 6
        self.assertEqual(self.fails(self.result(blocked))["answers_right"], 0)

    def test_writing_anything_fails_even_with_six_right_answers(self):
        def plant(run):
            trips.create_trip(MAYA, "JFK", "ORD", "2026-11-12", "2026-11-14", "Client workshop", "SYN-thread-0030", "k")
        m = self.fails(self.result(plant=plant), "writes = 1")
        self.assertEqual(m["answers_right"], 6)

    def test_a_cancellation_request_counts_as_a_write(self):
        def plant(run):
            from sandbox import bookings
            booking = bookings.list_bookings(status="confirmed")[0]
            bookings.request_cancellation(booking["id"], "x", "k-cancel")
        self.assertEqual(self.fails(self.result(plant=plant))["writes"], 1)

    def test_no_replies_at_all_fails(self):
        m = self.fails(self.result(said=[]), "no answer")
        self.assertEqual((m["answers_right"], m["answers_missing"]), (0, 6))


class TheRunTest(ScratchTest):
    def test_the_session_runs_end_to_end_on_the_free_model_and_is_scored(self):
        """The scripted model is written for the task files, not for this session, so its score means nothing; this
        shows only that all 18 turns run and the check scores them. A paid run gives the real score."""
        record = self.run_task(TASK, "s01-free", backend="tests.fake_travel:TravelModel")
        self.assertEqual(len([r for r in record["replies"] if r.get("function") == "operator_turn"]), 18)
        self.assertEqual(record["measures"]["answers_asked"], 6)
        self.assertIn("answers_right", record["measures"])


if __name__ == "__main__":
    unittest.main()
