import json
from unittest import TestCase
from unittest.mock import Mock
from agent.router import extract
from harness.client import ModelResponse, Usage
from tests.support import ScratchTest

class RouterTest(TestCase):
    def model(self, origin, flight_id=None, intent="trip", depart="2026-11-12"):
        args = dict(intent=intent,thread_id="thread",flight_id=flight_id,origin=origin,
                    destination="ORD",depart_date=depart,return_date="2026-11-14",purpose="Trip")
        response = ModelResponse([{"type":"tool_use","id":"route","name":"route_request","input":args}],
                                 "tool_use","fake",Usage(),0,0)
        return Mock(create=Mock(return_value=response))
    def test_same_airport_guess_is_rejected(self):
        self.assertIsNone(extract("Handle trip",[{"thread_id":"thread"}],"2026-11-02",self.model("ORD"),Mock()))
    def test_existing_trip_facts_are_given_to_extractor(self):
        client=self.model("JFK")
        facts={"thread":{"origin":"JFK","destination":"ORD"}}
        route=extract("Handle trip",[{"thread_id":"thread"}],"2026-11-02",client,Mock(),trip_context=facts)
        self.assertEqual(route["origin"],"JFK")
        payload=json.loads(client.create.call_args.kwargs["messages"][0]["content"])
        self.assertEqual(payload["existing_trip_context"],facts)

class FlightCodeTest(ScratchTest):
    def route(self, flight_id, depart="2026-11-10"):
        client = RouterTest().model("JFK", flight_id, "rebook", depart)
        return extract("Rebook",[{"thread_id":"thread"}],"2026-11-02",client,Mock())
    def setUp(self):
        super().setUp()
        import channel
        from sandbox import seed
        with channel.seeding():
            seed.reset()
            seed.seed(None)
    def test_a_flight_code_becomes_the_full_id_even_when_the_flight_is_cancelled(self):
        self.assertEqual(self.route("LH431")["flight_id"], "SYN-FL-LH431-20261110")
    def test_a_full_id_is_left_alone(self):
        self.assertEqual(self.route("SYN-FL-LH431-20261110")["flight_id"], "SYN-FL-LH431-20261110")
    def test_a_code_that_matches_no_flight_becomes_null(self):
        self.assertIsNone(self.route("XX999")["flight_id"])
        self.assertIsNone(self.route("LH431", depart=None)["flight_id"])
