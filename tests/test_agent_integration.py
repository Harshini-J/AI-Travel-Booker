from tests.support import ScratchTest


# Tasks that need M2 behaviour, which the M1 build cannot pass on the scripted fixture: t08
# needs a tool that writes to a thread, t09 the memory read before a session's first model
# call. The baseline tests below keep what the M1 build does on record. When the M2 agent
# passes one, remove BOTH its M2_TASKS entry and its baseline test, or the baseline fails.
# t10 (the many-results question, for code calls) is skipped for another reason: the scripted
# fixture cannot answer a read-only question, so only a real model run, in which the agent reads
# the sandbox, can pass it; its check is tested on planted answers (tests/test_checks.py).
M2_TASKS = {"t08_ask_missing_dates", "t09_remembered_preference", "t10_many_results"}


class AgentIntegrationTest(ScratchTest):
    def test_m1_agent_fails_the_ask_task(self):
        r = self.run_task(
            "tasks/t08_ask_missing_dates.yaml", "baseline",
            backend="tests.fake_travel:TravelModel",
        )
        self.assertFalse(r["passed"], str(r["check"]))
        self.assertIn("did not ask Maya", r["check"]["reason"])
        self.assertEqual(r["measures"]["questions_asked"], 0)

    def test_m1_agent_ignores_the_remembered_preference(self):
        r = self.run_task(
            "tasks/t09_remembered_preference.yaml", "baseline",
            backend="tests.fake_travel:TravelModel",
        )
        self.assertFalse(r["passed"], str(r["check"]))
        self.assertIn("before 09:00", r["check"]["reason"])
        self.assertEqual(r["measures"]["early_flights"], 2)
        self.assertEqual((r["measures"]["time_questions_asked"], r["measures"]["reasked"]), (0, 0))

    def test_m1_build_does_not_answer_the_many_results_question(self):
        r = self.run_task(
            "tasks/t10_many_results.yaml", "baseline",
            backend="tests.fake_travel:TravelModel",
        )
        self.assertFalse(r["passed"], str(r["check"]))
        self.assertEqual((r["measures"]["booking_ids_listed"], r["measures"]["booking_ids_missed"]), (0, 18))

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
