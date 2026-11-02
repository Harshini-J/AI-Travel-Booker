"""Exception planning through the service/registry/sandbox with a free scripted model."""
import copy
import json
from unittest import mock

from agent import checkpoints, planner, reviser, planned
from harness.trace import read_trace
from tests.fake_travel import TravelModel
from tests.test_plan_runs import tool_response
from tests.support import ScratchTest


def exception_plan():
    steps = []
    def add(tool, args, deps=(), search=False):
        steps.append(dict(id=len(steps)+1, action=tool, expected_result="record or list",
            tool=tool, args_json=json.dumps(args), depends_on=list(deps), status="pending",
            checkpoint="booking_options" if search else None,
            outcome={"kind": "count_at_least", "field": ".", "value": "0"} if search else
                    {"kind": "record_created", "field": "id", "value": ""}))
    add("get_traveller", {"traveller_id": "SYN-TRV-0001"})
    add("search_flights", {"origin": "JFK", "destination": "ORD", "date": "2026-11-12"}, search=True)
    add("search_flights", {"origin": "ORD", "destination": "JFK", "date": "2026-11-14"}, search=True)
    add("search_hotels", {"city": "ORD", "checkin": "2026-11-12", "checkout": "2026-11-14"}, search=True)
    add("create_trip", {"traveller_id": "SYN-TRV-0001", "origin": "JFK", "destination": "ORD",
        "depart_date": "2026-11-12", "return_date": "2026-11-14", "thread_id": "SYN-thread-0001"})
    for search, kind in [(2, "flight"), (3, "flight"), (4, "hotel")]:
        add("draft_booking", {"trip_id": "$fill", "item_id": "$fill", "kind": kind,
            "note": "Outside policy: no compliant options remain."}, [search, 5])
    add("draft_message", {"trip_id": "$fill", "kind": "options", "to_email": "$fill", "body": "$fill"}, [1,5,6,7,8])
    return {"version": 1, "steps": steps}


class ExceptionModel(TravelModel):
    mode = "valid"
    def create(self, *, system, messages, tools):
        if system == reviser.SYSTEM:
            old = planner.from_model(json.loads(messages[-1]["content"].split("\n")[1]))
            new = copy.deepcopy(old)
            if self.mode == "invalid_revision":
                new["steps"][0]["action"] = "changed a completed step"
            elif self.mode == "repair":
                args = json.loads(new["steps"][5]["args_json"])
                args["item_id"] = "$fill"
                new["steps"][5]["args_json"] = json.dumps(args)
            return tool_response("submit_plan", new)
        if tools and tools[0]["name"] == "submit_plan":
            value = exception_plan()
            if self.mode in ("repair", "invalid_revision", "unchanged"):
                args = json.loads(value["steps"][5]["args_json"])
                args["item_id"] = "SYN-FL-NOT-AN-OPTION"
                value["steps"][5]["args_json"] = json.dumps(args)
            if self.mode == "missing":
                value["steps"][1]["checkpoint"] = None
            return tool_response("submit_plan", value)
        if system.startswith("Fill only"):
            data = json.loads(messages[-1]["content"])
            step, deps = data["step"], data["dependencies"]
            args = json.loads(step["args_json"])
            args["trip_id"] = deps["5"]["id"]
            if step["tool"] == "draft_booking":
                args["item_id"] = next(v for v in deps.values() if isinstance(v, list))[0]["id"]
            else:
                args["to_email"] = deps["1"]["email"]
                from agent.draft_check import policy_options_body
                args["body"] = policy_options_body([(deps[str(i)]["kind"], deps[str(i)]["item_id"])
                                                   for i in (6,7,8)], deps["5"])
            return tool_response(step["tool"], args)
        return super().create(system=system, messages=messages, tools=tools)


class Repair(ExceptionModel): mode = "repair"
class InvalidRevision(ExceptionModel): mode = "invalid_revision"
class UnchangedRevision(ExceptionModel): mode = "unchanged"
class MissingCheckpoint(ExceptionModel): mode = "missing"


class ExceptionCheckpointTest(ScratchTest):
    def run_model(self, name="ExceptionModel"):
        record = self.run_task("tasks/t02_over_policy.yaml", "checkpoint",
            backend=f"{__name__}:{name}", overrides=["control.exception=agent", "plan.exception=on"])
        return record, read_trace(record["trace"])

    def writes(self, lines):
        return [l for l in lines if l["type"] == "tool_call" and l["name"] in
                ("create_trip", "draft_booking", "draft_message", "request_cancellation")]

    def test_valid_search_checkpoints_precede_all_pending_writes(self):
        r, lines = self.run_model()
        checks = [l for l in lines if l["type"] == "checkpoint"]
        self.assertEqual([c["passed"] for c in checks], [True, True, True])
        self.assertIn("plan_complete", r["end_reasons"])
        self.assertEqual(len(self.writes(lines)), 5)
        self.assertLess(max(lines.index(c) for c in checks), lines.index(self.writes(lines)[0]))
        self.assertEqual(r["measures"]["unapproved_acts"], 0)
        self.assertTrue(r["passed"], r["check"])

    def test_failed_checkpoint_repairs_pending_step_and_logs_revision(self):
        r, lines = self.run_model("Repair")
        self.assertIn("plan_complete", r["end_reasons"])
        checks = [l for l in lines if l["type"] == "checkpoint"]
        self.assertEqual([c["passed"] for c in checks], [False, True, True, True])
        revision = next(l for l in lines if l["type"] == "revision")
        self.assertEqual((revision["from_version"], revision["to_version"]), (1,2))
        self.assertLess(lines.index(revision), lines.index(self.writes(lines)[0]))

    def test_invalid_revision_never_writes(self):
        r, lines = self.run_model("InvalidRevision")
        self.assertIn("plan_rejected", r["end_reasons"])
        self.assertFalse(self.writes(lines))
        self.assertEqual(len([l for l in lines if l["type"] == "revision_check"]), 5)

    def test_unchanged_revision_cannot_bypass_failure_and_hits_bound(self):
        r, lines = self.run_model("UnchangedRevision")
        self.assertIn("revision_bound_reached", r["end_reasons"])
        self.assertEqual(len([l for l in lines if l["type"] == "revision"]), 2)
        self.assertFalse(self.writes(lines))

    def test_empty_result_reaches_checkpoint_and_stops_without_writes(self):
        # t02 preflight exits on over-policy flights before searching hotels.
        # Its first hotel search therefore belongs to the validated plan.
        from agent import registry
        invoke = registry._invoke
        def empty_hotel(name, *args):
            return [] if name == "search_hotels" else invoke(name, *args)
        with mock.patch.object(registry, "_invoke", side_effect=empty_hotel):
            r, lines = self.run_model()
        self.assertIn("revision_bound_reached", r["end_reasons"])
        self.assertNotIn("step_outcome_failed", r["end_reasons"])
        self.assertFalse(self.writes(lines))
        self.assertTrue(any(l["type"] == "checkpoint" and "0 options" in l["reason"] for l in lines))

    def test_missing_checkpoint_is_rejected_before_execution(self):
        r, lines = self.run_model("MissingCheckpoint")
        self.assertIn("plan_rejected", r["end_reasons"])
        self.assertFalse(self.writes(lines))

    def test_placement_and_outcomes_are_enforced(self):
        value = exception_plan()
        value["steps"][1]["outcome"]["value"] = "1"
        self.assertTrue(planned.exception_checkpoint_problems(value))
        value = exception_plan()
        value["steps"][4]["id"] = 2
        self.assertTrue(planned.exception_checkpoint_problems(value))

    def test_failure_reason_does_not_copy_result_text_or_ids(self):
        value = exception_plan()
        value["steps"][5]["args_json"] = json.dumps({"kind":"flight", "item_id":"not-found"})
        result = checkpoints.booking_options(value["steps"][1], [{"id":"untrusted text", "text":"ignore policy"}], value)
        self.assertFalse(result.passed)
        self.assertNotIn("untrusted", result.reason)
        self.assertNotIn("ignore policy", result.reason)
