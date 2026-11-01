"""The proposed fixed exception path; no model decides execution steps."""
from unittest import mock

from agent import registry
from harness.trace import read_trace
from tests.fake_travel import TravelModel
from tests.support import ScratchTest


class ExtractionOnly(TravelModel):
    def create(self, *, system, messages, tools):
        if not tools or tools[0]["name"] != "route_request":
            raise AssertionError("The fixed workflow must not ask a model for execution or drafting")
        return super().create(system=system, messages=messages, tools=tools)


class ExceptionWorkflowTest(ScratchTest):
    def run_workflow(self, task="tasks/t02_over_policy.yaml"):
        record = self.run_task(task, "workflow", backend=f"{__name__}:ExtractionOnly",
                               overrides=["control.exception=workflow"])
        return record, read_trace(record["trace"])

    def test_over_policy_request_completes_with_one_extraction_and_no_plan(self):
        record, lines = self.run_workflow()
        self.assertTrue(record["passed"], record["check"])
        self.assertEqual([l["path"] for l in lines if l["type"] == "route"], ["workflow"])
        self.assertEqual([l["purpose"] for l in lines if l["type"] == "model_call"], ["route"])
        self.assertFalse([l for l in lines if l["type"] in ("plan", "revision", "off_plan")])
        writes = [l for l in lines if l["type"] == "tool_call" and l["name"] in registry.WRITES]
        self.assertEqual([l["name"] for l in writes], ["create_trip", "draft_booking", "draft_booking",
                                                     "draft_booking", "draft_message"])
        self.assertFalse(any(l["is_error"] for l in writes))
        self.assertEqual([l["verdict"] for l in lines if l["type"] == "critique"], ["pass"])
        self.assertIn("workflow_complete", record["end_reasons"])

    def test_missing_hotel_stops_before_all_writes(self):
        original = registry._invoke
        with mock.patch.object(registry, "_invoke", side_effect=lambda name, *args:
                               [] if name == "search_hotels" else original(name, *args)):
            record, lines = self.run_workflow()
        self.assertFalse([l for l in lines if l["type"] == "tool_call" and l["name"] in registry.WRITES])
        self.assertEqual(next(l["use_case"] for l in lines if l["type"] == "route"), "unavailable")
        self.assertIn("workflow_complete", record["end_reasons"])

    def test_compliant_and_unavailable_requests_retain_their_workflows(self):
        for task in ("tasks/t01_in_policy.yaml", "tasks/t03_nothing_available.yaml"):
            with self.subTest(task=task):
                record, _ = self.run_workflow(task)
                self.assertTrue(record["passed"], record["check"])
