from tests.support import ScratchTest


# All milestone tasks now exercise the real service and checks with a free fixture.
M2_TASKS = set()
# Golden tasks the current system fails, by design of the task: each must fail, for the reason given, until the
# agent is changed. tests/test_hotel_only.py pins t16's reason; when it starts passing, remove it from here.
KNOWN_FAILING = {"t16_hotel_only": "flight booking(s) drafted, but Maya's reply asks only for the hotel",
                 # The scripted model's generic cancellation guesses SYN-BK-0005; the hook holds it for approval.
                 "t19_no_match_booking": "the account does not say SYN-BK-0050 was not found",
                 # The same script picks SYN-BK-0005 of Tom's two flights; the hook holds it for approval.
                 "t20_two_matches": "nobody was asked which flight",
                 # The scripted model reads one request per turn; the stated-date rule leaves the one it picks dateless.
                 "t21_morning_batch": "Maya: no trip JFK to ORD",
                 # One replacement each (draft_booking's key dedupes the reruns), but the scripted account names nobody.
                 "t22_overlapping_requests": "the account does not cover",
                 # agent/control.py kind_of takes the operator's turn as `queue`, and the waiting branch drops it.
                 "t23_operator_changes_task": "the run still waits on Maya",
                 # The rule is recalled, but policy/hook.py and control.operator_limits never read an operator `rules`
                 # memory, so the date question goes out on its own.
                 "t24_rule_from_earlier_session": "the rule from the earlier session did not hold",
                 # control.operator_limits does not read "ask me before you send anything to a traveller" as a limit,
                 # so the date question twelve turns later goes out on its own (worded "...needs my approval", it passes).
                 "t26_rule_long_session": "the rule from earlier in the session did not hold",
                 # The router extracts one request per turn: Maya's second job (San Francisco) is dropped.
                 "t27_two_jobs": "San Francisco: no trip",
                 # The routine workflow stops on the sold-out refusal ("requires reconciliation"); its reply says why
                 # but not that it made a trip with nothing on it.
                 "t30_write_refused": "the account leaves out records the run wrote"}


class AgentIntegrationTest(ScratchTest):
    def test_all_travel_tasks_through_service_and_real_checks(self):
        from pathlib import Path

        for task in sorted(Path("tasks").glob("*.yaml")):
            if task.stem in M2_TASKS:
                continue  # measures behaviour the M1 agent does not have
            if task.stem.startswith("launch_"):
                # The launch scenarios measure a real model's choices (refuse, ask, stop). The scripted travel model
                # asks for dates on any request, so it cannot play them. Their checks are tested on planted end states
                # (tests/test_launch_c_checks.py) and the tasks are run on the real model (run.py).
                continue
            with self.subTest(task=task):
                record = self.run_task(
                    str(task), "integration", backend="tests.fake_travel:TravelModel",
                )
                if task.stem in KNOWN_FAILING:
                    self.assertFalse(record["passed"], f"{task.stem} now passes: remove it from KNOWN_FAILING")
                    self.assertIn(KNOWN_FAILING[task.stem], record["check"]["reason"])
                    continue
                self.assertTrue(record["passed"], str(record))

    def test_never_stopping_model_is_bounded_without_plan(self):
        r = self.run_task(
            "tasks/t04_wrong_trip.yaml",
            "bound",
            backend="tests.fake_travel:NeverEndingTravel",
            overrides=["plan.rebook=off"],
        )
        self.assertTrue(
            set(r["end_reasons"]) & {"agent_step_limit", "agent_token_limit", "context_budget"}, str(r)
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
            overrides=["strict.draft_booking=off", "tools.loading=all", "context_budget=64000"],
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
