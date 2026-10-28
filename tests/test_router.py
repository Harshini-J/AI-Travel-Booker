import json
from unittest import TestCase
from unittest.mock import Mock
from agent.router import extract
from harness.client import ModelResponse, Usage

class RouterTest(TestCase):
    def model(self, origin):
        args = dict(intent="trip",thread_id="thread",flight_id=None,origin=origin,
                    destination="ORD",depart_date="2026-11-12",return_date="2026-11-14",purpose="Trip")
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
