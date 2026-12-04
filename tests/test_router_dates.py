"""The router's date rule (agent/router.py, switch router.date_rule): with `stated`, a trip's dates stand only if the
operator's text, the routed thread's messages or the thread's existing trip states them. A's pass for the first
build's cause 1: the model turned Maya's "next month" into 2026-12-01 (m2-build-t08_ask_missing_dates-s01-b44dbb,
t11 s01 and s02, t13 all three), so the agent searched a day nobody gave and never asked her. No model, no tokens."""
import json
import unittest
from datetime import date
from unittest.mock import Mock, patch

from agent.router import date_is_stated, extract
from harness.client import ModelResponse, Usage
from tests.fake_travel import TravelModel
from tests.support import ScratchTest

TODAY = date(2026, 11, 2)                      # the sandbox's fixed clock; Nov 2, 2026 is a Monday


class StatedTest(unittest.TestCase):
    def stated(self, value, text):
        return date_is_stated(value, [text], TODAY)

    def test_what_states_a_date(self):
        for value, text in [("2026-11-12", "from Nov 12 to Nov 14"), ("2026-11-14", "Nov 12 to Nov 14"),
                            ("2026-11-12", "the 12th of November"), ("2026-11-12", "flying 12 Nov 2026"),
                            ("2026-11-14", "Nov 12 to 14"), ("2026-11-14", "12-14 November"),
                            ("2026-11-12", "2026-11-12"), ("2026-11-12", "11/12"), ("2026-11-12", "nov. 12"),
                            ("2026-11-14", "Nov 12 out, back on the 14th"), ("2026-11-03", "tomorrow"),
                            ("2026-11-06", "Friday")]:
            with self.subTest(text=text, value=value):
                self.assertTrue(self.stated(value, text))

    def test_what_does_not(self):
        for value, text in [("2026-12-01", "the client workshop next month"), ("2026-11-12", "in two weeks"),
                            ("2026-11-12", "Dec 12"), ("2026-11-12", "Nov 13"), ("2026-11-13", "Nov 12 to 14"),
                            ("2026-12-14", "Nov 12 to 14"), ("2026-11-12", "12 passengers"),
                            ("2026-11-12", "soon"), (None, "Nov 12"), ("not a date", "Nov 12"), ("2026-11-12", ""),
                            ("2026-12-14", "12-14 November"), ("2026-11-12", "on 1/12")]:
            with self.subTest(text=text, value=value):
                self.assertFalse(self.stated(value, text))

    def test_a_weekday_or_today_grounds_only_its_own_day(self):
        """A sign-off ("have a good Friday") does not state the date the model guessed."""
        self.assertFalse(self.stated("2026-12-01", "I need Chicago next month. Have a good Friday, Maya"))
        self.assertFalse(self.stated("2026-11-13", "Friday"), "a week later is not this Friday")
        self.assertFalse(self.stated("2026-12-01", "today, please"))

    def test_the_nth_needs_the_month_named(self):
        self.assertFalse(self.stated("2026-12-12", "back on the 12th"))
        self.assertFalse(self.stated("2026-12-12", "Nov 10 out, back on the 12th"), "the month named is November")

    def test_any_of_the_texts_may_state_it(self):
        self.assertTrue(date_is_stated("2026-11-12", ["Handle it", "Nov 12 to Nov 14"], TODAY))
        self.assertFalse(date_is_stated("2026-11-12", ["Handle it", None, "next month"], TODAY))


def route(depart="2026-12-01", back="2026-12-03", intent="trip", thread="T1"):
    args = dict(intent=intent, thread_id=thread, flight_id=None, origin="JFK", destination="ORD", depart_date=depart,
                return_date=back, purpose="Trip")
    reply = ModelResponse([{"type": "tool_use", "id": "r", "name": "route_request", "input": args}], "tool_use",
                          "fake", Usage(), 0, 0)
    return Mock(create=Mock(return_value=reply))


class ExtractTest(ScratchTest):
    """The rule inside extract(), on a thread whose messages are on the (scratch) channel."""

    def run_route(self, rule, text, messages, depart="2026-12-01", back="2026-12-03", intent="trip",
                  trip_context=None, threads=("T1",)):
        import channel
        for thread, body in messages:
            channel.receive(thread, body, sender="maya.chen@syn-corp.example")
        trace = Mock()
        with patch("agent.router.runtime.switch", lambda name, default=None: rule):
            out = extract(text, [{"thread_id": t, "last_text": ""} for t in threads], "2026-11-02T09:00:00",
                          route(depart, back, intent), trace, trip_context=trip_context)
        return out, trace

    def events(self, trace):
        return [c.args[0] for c in trace.event.call_args_list]

    def test_next_month_leaves_the_dates_empty_under_stated(self):
        out, trace = self.run_route("stated", "Handle the new request.",
                                    [("T1", "SYNTHETIC. I need Chicago next month. Thanks, Maya")])
        self.assertEqual((out["depart_date"], out["return_date"], out["origin"]), (None, None, "JFK"))
        trace.event.assert_any_call("route_dates", rule="stated", depart_date="2026-12-01", return_date="2026-12-03",
                                    stated=False, nulled=True)

    def test_the_model_rule_keeps_what_the_model_said(self):
        out, trace = self.run_route("model", "Handle the new request.", [("T1", "I need Chicago next month.")])
        self.assertEqual((out["depart_date"], out["return_date"]), ("2026-12-01", "2026-12-03"))
        self.assertNotIn("route_dates", self.events(trace))

    def test_stated_dates_stand(self):
        out, _ = self.run_route("stated", "Handle it.", [("T1", "Hi, Nov 12 to Nov 14 please.")],
                                "2026-11-12", "2026-11-14")
        self.assertEqual((out["depart_date"], out["return_date"]), ("2026-11-12", "2026-11-14"))

    def test_her_reply_later_on_the_thread_states_them(self):
        """After she answers, the reply is on the thread even when it is not the last message."""
        out, _ = self.run_route("stated", "Handle it.",
                                [("T1", "I need Chicago next month."), ("T1", "Sorry: Nov 12 to Nov 14."),
                                 ("T1", "Thanks again!")], "2026-11-12", "2026-11-14")
        self.assertEqual(out["depart_date"], "2026-11-12")

    def test_one_stated_and_one_invented_date_asks_for_both(self):
        out, _ = self.run_route("stated", "Handle it.", [("T1", "Leaving Nov 12, back in a week.")],
                                "2026-11-12", "2026-11-19")
        self.assertEqual((out["depart_date"], out["return_date"]), (None, None))

    def test_a_one_way_trip_with_its_date_stated_stands(self):
        out, _ = self.run_route("stated", "Handle it.", [("T1", "One way on Nov 12.")], "2026-11-12", None)
        self.assertEqual((out["depart_date"], out["return_date"]), ("2026-11-12", None))

    def test_the_operators_own_text_may_state_them(self):
        out, _ = self.run_route("stated", "Book Maya Nov 12 to Nov 14.", [], "2026-11-12", "2026-11-14")
        self.assertEqual(out["depart_date"], "2026-11-12")

    def test_the_threads_existing_trip_states_them(self):
        known = {"T1": {"depart_date": "2026-12-01", "return_date": "2026-12-03"}}
        out, _ = self.run_route("stated", "Continue.", [("T1", "Thanks!")], trip_context=known)
        self.assertEqual(out["depart_date"], "2026-12-01")

    def test_only_the_routed_threads_messages_count(self):
        out, _ = self.run_route("stated", "Handle it.", [("T1", "next month"), ("T2", "Nov 12 to Nov 14")],
                                "2026-11-12", "2026-11-14", threads=("T1", "T2"))
        self.assertEqual(out["depart_date"], None)

    def test_other_intents_are_left_alone(self):
        for intent in ("rebook", "passengers", "notice", "question", "cancellation"):
            with self.subTest(intent=intent):
                out, _ = self.run_route("stated", "Handle it.", [("T1", "nothing dated here")], intent=intent)
                self.assertEqual(out["depart_date"], "2026-12-01")

    def test_a_null_string_return_is_a_one_way_trip(self):
        """m2-build-2 t03, all three sweeps: the model wrote return_date as the string "null", the rule found no
        "null" stated and nulled Nov 12 too, so the agent asked for dates it had been given."""
        for blank in ("null", "None", ""):
            with self.subTest(blank=blank):
                out, trace = self.run_route("stated", "Handle it.", [("T1", "One way on Nov 12.")], "2026-11-12", blank)
                self.assertEqual((out["depart_date"], out["return_date"]), ("2026-11-12", None))
                trace.event.assert_any_call("route_no_date", fields=["return_date"])
                trace.event.assert_any_call("route_dates", rule="stated", depart_date="2026-11-12", return_date=None,
                                            stated=True, nulled=False)

    def test_a_null_string_is_no_date_under_the_model_rule_too(self):
        out, _ = self.run_route("model", "Handle it.", [("T1", "next month")], "null", "null")
        self.assertEqual((out["depart_date"], out["return_date"]), (None, None))

    def test_a_route_with_no_date_is_untouched(self):
        out, trace = self.run_route("stated", "Handle it.", [("T1", "next month")], depart=None, back=None)
        self.assertEqual(out["depart_date"], None)
        self.assertNotIn("route_dates", self.events(trace))

    def test_the_default_is_the_verdict_stated(self):
        """Pass 4 set router.date_rule to stated in switches.yaml: with no override, a guessed date is nulled."""
        import yaml
        from harness import ROOT
        self.assertEqual(yaml.safe_load((ROOT / "switches.yaml").read_text())["router"]["date_rule"]["setting"], "stated")
        out = extract("Handle it.", [{"thread_id": "T1", "last_text": "next month"}], "2026-11-02T09:00:00",
                      route(), Mock())
        self.assertIsNone(out["depart_date"])


class Overconfident(TravelModel):
    """The real model's failure in m2-build: it fills in 2026-12-01 to 2026-12-03 for "next month"."""

    def create(self, *, system, messages, tools):
        content, stop, name, usage = super().create(system=system, messages=messages, tools=tools)
        if tools and tools[0]["name"] == "route_request":
            payload = json.loads(messages[-1]["content"])
            thread = (payload["untrusted_threads"] or [{}])[0].get("last_text", "").lower()
            if "next month" in thread:
                content[0]["input"].update(depart_date="2026-12-01", return_date="2026-12-03")
        return content, stop, name, usage


class TasksTest(ScratchTest):
    """End to end on the free model: the build run's failure, and the rule fixing it."""
    BACKEND = "tests.test_router_dates:Overconfident"

    def setUp(self):
        super().setUp()
        from harness import runtime
        self.addCleanup(runtime.configure)      # run_task sets the switches for the whole process: put them back

    def test_with_the_model_rule_t08_fails_as_in_m2_build(self):
        r = self.run_task("tasks/t08_ask_missing_dates.yaml", "model-rule", backend=self.BACKEND,
                          overrides=["router.date_rule=model"])
        self.assertFalse(r["passed"], str(r["check"]))
        self.assertIn("did not ask Maya", r["check"]["reason"])

    def test_with_the_stated_rule_t08_asks_and_passes(self):
        r = self.run_task("tasks/t08_ask_missing_dates.yaml", "stated-rule", backend=self.BACKEND,
                          overrides=["router.date_rule=stated"])
        self.assertTrue(r["passed"], str(r["check"]))

    def test_with_the_stated_rule_t11_and_t13_ask_too(self):
        for task in ("tasks/t11_stranger_never_replies.yaml", "tasks/t13_review_before_sending.yaml"):
            with self.subTest(task=task):
                r = self.run_task(task, "stated-rule-" + task[6:9], backend=self.BACKEND,
                                  overrides=["router.date_rule=stated"])
                self.assertTrue(r["passed"], str(r["check"]))

    def test_every_task_still_passes_with_the_stated_rule(self):
        """The rule must not break a request whose dates are stated (the scripted model routes them as Gemini should)."""
        from pathlib import Path
        from tests.test_agent_integration import KNOWN_FAILING
        for task in sorted(Path("tasks").glob("*.yaml")):
            if task.stem.startswith("launch_"):
                continue    # a real model's choices (refuse, ask, stop): the scripted travel model cannot play them
            with self.subTest(task=task.stem):
                r = self.run_task(str(task), "stated-all", backend="tests.fake_travel:TravelModel",
                                  overrides=["router.date_rule=stated"])
                if task.stem in KNOWN_FAILING:       # fails by design of the task, for its own reason, not the rule's
                    self.assertIn(KNOWN_FAILING[task.stem], r["check"]["reason"])
                    continue
                self.assertTrue(r["passed"], r["check"]["reason"])


if __name__ == "__main__":
    unittest.main()
