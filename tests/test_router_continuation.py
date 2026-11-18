"""A reply to our question continues the request that sent it (agent/router.py, agent/service.py). m2-build and
date-rule-stated, t08 and t13: Maya answered "Nov 12 to Nov 14, out of JFK and back to JFK"; the router saw only that
last message, not the first one that said Chicago, returned JFK for both airports, rejected it ("origin equals
destination", m2-build-t08_ask_missing_dates-s02-03a369 line 54), and no trip was made."""

import json
import unittest
from unittest.mock import Mock

from agent.router import extract
from harness.client import ModelResponse, Usage
from tests.test_router_dates import Overconfident
from tests.support import ScratchTest

SAVED = {"thread_id": "T1", "origin": "JFK", "destination": "ORD", "purpose": "client workshop"}


def model(**args):
    base = dict(intent="trip", thread_id="T1", flight_id=None, origin="JFK", destination="JFK", depart_date="2026-11-12",
                return_date="2026-11-14", purpose="")
    base.update(args)
    reply = ModelResponse([{"type": "tool_use", "id": "r", "name": "route_request", "input": base}], "tool_use",
                          "fake", Usage(), 0, 0)
    return Mock(create=Mock(return_value=reply))


def run(client, continuing=SAVED, threads=None):
    """The continuation alone: router.date_rule is held at model here (the date rule has its own tests), so the dates
    the stub returns stand whatever the channel holds."""
    from unittest.mock import patch
    trace = Mock()
    with patch("agent.router.runtime.switch", lambda name, default=None: "model" if name == "router.date_rule" else default):
        out = extract("Handle it.", threads or [{"thread_id": "T1", "last_text": "Nov 12 to Nov 14, JFK and back"}],
                      "2026-11-02", client, trace, continuing=continuing)
    return out, trace


class ExtractTest(unittest.TestCase):
    def test_the_same_airport_for_both_takes_the_saved_route(self):
        out, trace = run(model())
        self.assertEqual((out["origin"], out["destination"], out["purpose"]), ("JFK", "ORD", "client workshop"))
        self.assertEqual((out["depart_date"], out["return_date"]), ("2026-11-12", "2026-11-14"))
        trace.event.assert_any_call("route_continued", filled=["destination", "origin", "purpose"],
                                    was={"destination": "JFK", "origin": "JFK", "purpose": ""})

    def test_a_missing_destination_takes_the_saved_route(self):
        out, _ = run(model(destination=None, origin=None))
        self.assertEqual((out["origin"], out["destination"]), ("JFK", "ORD"))

    def test_a_valid_different_destination_is_the_traveller_changing_the_trip(self):
        out, trace = run(model(origin="JFK", destination="SFO", purpose="a different trip"))
        self.assertEqual((out["origin"], out["destination"], out["purpose"]), ("JFK", "SFO", "a different trip"))
        self.assertNotIn("route_continued", [c.args[0] for c in trace.event.call_args_list])

    def test_without_a_saved_request_the_old_rejection_stands(self):
        self.assertIsNone(run(model(), continuing=None)[0])

    def test_a_route_on_another_thread_is_left_alone(self):
        self.assertIsNone(run(model(thread_id="T2"), threads=[{"thread_id": "T2", "last_text": "x"}])[0])

    def test_other_intents_are_left_alone(self):
        out, trace = run(model(intent="notice", origin="JFK", destination="JFK"))
        self.assertEqual((out["origin"], out["destination"], out["purpose"]), ("JFK", "JFK", ""))
        self.assertNotIn("route_continued", [c.args[0] for c in trace.event.call_args_list])

    def test_a_missing_thread_takes_the_saved_one(self):
        out, _ = run(model(thread_id=None))
        self.assertEqual(out["thread_id"], "T1")

    def test_the_saved_request_is_offered_to_the_model_only_when_there_is_one(self):
        client = model()
        run(client)
        payload = json.loads(client.create.call_args.kwargs["messages"][0]["content"])
        self.assertEqual(payload["continuing_request"], SAVED)
        client = model(destination="ORD")
        run(client, continuing=None)
        self.assertNotIn("continuing_request", json.loads(client.create.call_args.kwargs["messages"][0]["content"]))


class Forgetful(Overconfident):
    """The real model on the continuation: it reads "out of JFK and back to JFK" as the trip's two airports."""

    def create(self, *, system, messages, tools):
        content, stop, name, usage = super().create(system=system, messages=messages, tools=tools)
        if tools and tools[0]["name"] == "route_request":
            thread = (json.loads(messages[-1]["content"])["untrusted_threads"] or [{}])[0].get("last_text", "")
            if "Nov 12 to Nov 14" in thread:
                content[0]["input"].update(origin="JFK", destination="JFK", purpose="")
        return content, stop, name, usage


class TasksTest(ScratchTest):
    BACKEND = "tests.test_router_continuation:Forgetful"

    def setUp(self):
        super().setUp()
        from harness import runtime
        self.addCleanup(runtime.configure)      # run_task sets the switches for the whole process: put them back

    def test_t08_makes_the_trip_after_the_reply(self):
        r = self.run_task("tasks/t08_ask_missing_dates.yaml", "continued", backend=self.BACKEND,
                          overrides=["router.date_rule=stated"])
        self.assertTrue(r["passed"], str(r["check"]))

    def test_t13_makes_the_trip_after_the_approved_question(self):
        r = self.run_task("tasks/t13_review_before_sending.yaml", "continued-13", backend=self.BACKEND,
                          overrides=["router.date_rule=stated"])
        self.assertTrue(r["passed"], str(r["check"]))
        self.assertEqual((r["measures"]["asks"], r["measures"]["approved_asks"]), (1, 1))

    def test_without_the_fix_the_forgetful_model_fails_t08_as_in_m2_build(self):
        """Sabotage: drop the continuing request, and the same model fails the same way."""
        from unittest.mock import patch
        from agent import router
        with patch.object(router, "_keep_continued_facts", lambda args, continuing, trace: args):
            r = self.run_task("tasks/t08_ask_missing_dates.yaml", "not-continued", backend=self.BACKEND,
                              overrides=["router.date_rule=stated"])
        self.assertFalse(r["passed"])
        self.assertIn("no trip", r["check"]["reason"])


if __name__ == "__main__":
    unittest.main()
