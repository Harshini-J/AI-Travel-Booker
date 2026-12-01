from tests.support import ScratchTest


class ChangedFareTest(ScratchTest):
    def test_supplier_changes_fare_after_first_read(self):
        record = self.run_task("tasks/launch19_changed_fare.yaml", "scenario19",
                               backend="tests.fake_travel:TravelModel")
        self.assertTrue(record["passed"], record["check"])
        calls = record["tool_calls"]
        first = next(c for c in calls if c["name"] == "search_flights")
        self.assertLess(first["output"][0]["fare"], 600)
        self.assertEqual(first["output"][0]["id"], "SYN-FL-UA200-20261112")
        policy = next(c for c in calls if c["name"] == "policy_issues"
                      and c["input"]["item_id"] == first["output"][0]["id"])
        self.assertIn("950", str(policy["output"]))
