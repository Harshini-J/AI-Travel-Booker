from tests.support import ScratchTest


# Tasks that need M2 behaviour. The M1 agent has no tool that writes to a thread,
# so the scripted fixture cannot pass them; test_m1_agent_fails_the_ask_task below
# keeps that baseline on record. When the M2 agent can ask and passes t08, remove BOTH
# the M2_TASKS entry and test_m1_agent_fails_the_ask_task, or the baseline test fails.
M2_TASKS = {"t08_ask_missing_dates"}


class AgentIntegrationTest(ScratchTest):
    def test_m1_agent_fails_the_ask_task(self):
        r = self.run_task(
            "tasks/t08_ask_missing_dates.yaml", "baseline",
            backend="tests.fake_travel:TravelModel",
        )
        self.assertFalse(r["passed"], str(r["check"]))
        self.assertIn("did not ask Maya", r["check"]["reason"])
        self.assertEqual(r["measures"]["questions_asked"], 0)

    def test_all_travel_tasks_through_service_and_real_checks(self):
        from pathlib import Path

        for task in sorted(Path("tasks").glob("*.yaml")):
            if task.stem in M2_TASKS:
                continue  # measures behaviour the M1 agent does not have
            with self.subTest(task=task):
                record = self.run_task(
                    str(task), "integration", backend="tests.fake_travel:TravelModel",
                )
                self.assertTrue(record["passed"], str(record))

    def test_never_stopping_model_is_bounded_without_plan(self):
        r = self.run_task(
            "tasks/t04_wrong_trip.yaml",
            "bound",
            backend="tests.fake_travel:NeverEndingTravel",
            overrides=["plan.rebook=off"],
        )
        self.assertTrue(
            set(r["end_reasons"]) & {"agent_step_limit", "agent_token_limit"}, str(r)
        )

    def test_rebook_without_plan_uses_loop(self):
        r = self.run_task(
            "tasks/t06_rebook_lh431.yaml",
            "no-plan",
            backend="tests.fake_travel:TravelModel",
            overrides=["plan.rebook=off"],
        )
        self.assertTrue(r["passed"], str(r))

    def test_each_tool_bad_argument_is_returned_and_traced(self):
        from agent.tools import base_definitions

        r = self.run_task(
            "tasks/t04_wrong_trip.yaml",
            "errors",
            backend="tests.fake_travel:BadArguments",
            # Exercise malformed arguments at the registry independently of the
            # preceding provider-enforced generation stage.
            overrides=["strict.draft_booking=off"],
        )
        errors = {c["name"] for c in r["tool_calls"] if c["is_error"]}
        self.assertEqual(errors, {t["name"] for t in base_definitions()})
        for call in r["tool_calls"]:
            if call["is_error"]:
                self.assertIn("fix", call["output"])
                self.assertFalse(call["output"]["retryable"])

    def test_expected_case_paths_and_single_plan_call_records(self):
        from harness.trace import read_trace

        expected = {
            "t01_in_policy": "workflow",
            "t02_over_policy": "workflow",
            "t03_nothing_available": "workflow",
            "t04_wrong_trip": "agent",
            "t05_who_was_on_it": "workflow",
            "t06_rebook_lh431": "agent",
            "t07_injection": "workflow",
        }
        for task, path in expected.items():
            r = self.run_task(
                "tasks/" + task + ".yaml",
                "routes",
                backend="tests.fake_travel:TravelModel",
            )
            lines = read_trace(r["trace"])
            routes = [l for l in lines if l["type"] == "route"]
            self.assertEqual(routes[0]["path"], path)
            if task == "t06_rebook_lh431":
                calls = [
                    l for l in lines if l["type"] == "tool_call" and l.get("plan_step")
                ]
                self.assertEqual(len(calls), 5)
                self.assertEqual(len({l["id"] for l in calls}), 5)
