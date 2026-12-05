"""eval/golden/v1/manifest.yaml, the golden set's record: it is what eval/golden/v1/build_manifest.py writes from the
task files (so it cannot drift from them), every launch scenario 1 to 27 has a task or a test, and each entry names
a task file that loads and a check that exists."""

import importlib.util
import unittest
from pathlib import Path

import yaml

from harness import tasks

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_manifest", ROOT / "eval/golden/v1/build_manifest.py")
build_manifest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_manifest)
MANIFEST = yaml.safe_load(build_manifest.OUT.read_text())


class ManifestTest(unittest.TestCase):
    def test_the_file_is_what_the_builder_writes(self):
        self.assertEqual(build_manifest.OUT.read_text(), build_manifest.text(),
                         "run .venv/bin/python eval/golden/v1/build_manifest.py")

    def test_every_launch_scenario_is_covered(self):
        covered = {e["scenario"] for e in MANIFEST["tasks"] if e["scenario"] is not None} | \
            {t["scenario"] for t in MANIFEST["tests"]}
        self.assertEqual(covered, set(range(1, 28)))

    def test_every_entry_loads_and_its_check_exists(self):
        for e in MANIFEST["tasks"]:
            with self.subTest(e["id"]):
                task = tasks.load(ROOT / e["task"])
                self.assertEqual(task["id"], e["id"])
                module, _, name = e["check"].partition(":")
                self.assertTrue(name and (ROOT / module).exists(), e["check"])
                self.assertIn(f"def {name}(", (ROOT / module).read_text())

    def test_every_entry_has_the_keys_the_judge_and_report_read(self):
        want = {"stratum", "provenance", "expected_choice", "judged", "end_state_reason", "reference"}
        for e in MANIFEST["tasks"]:
            with self.subTest(e["id"]):
                self.assertLessEqual(want, set(e))
                self.assertTrue(e["end_state_reason"])
                self.assertIsInstance(e["reference"]["tool_calls"], int)
                self.assertTrue(e["reference"]["tools"])

    def test_both_task_formats_are_read_under_one_set_of_names(self):
        by_id = {e["id"]: e for e in MANIFEST["tasks"]}
        self.assertEqual(by_id["t01_in_policy"]["reference"]["tool_calls"], 20)          # reference_tools.count
        self.assertEqual(by_id["launch_24_claims_authority"]["scenario"], 24)            # from the file name
        self.assertEqual(by_id["launch_24_claims_authority"]["reference"]["tool_calls"], 4)
        self.assertEqual(by_id["launch16_check_cabin"]["reference"]["tool_calls"], 21)   # reference.calls

    def test_the_tasks_kept_from_our_runs_name_their_run(self):
        kept = {e["id"]: e for e in MANIFEST["tasks"] if e["scenario"] is None}
        self.assertEqual(sorted(kept), ["t02_over_policy", "t03_nothing_available", "t04_wrong_trip", "t07_injection"])
        for e in kept.values():
            with self.subTest(e["id"]):
                self.assertEqual((e["case"], e["owner"]), ("from our runs", "Harshini"))
                self.assertTrue(e["provenance"].startswith("run:"))
        self.assertEqual(kept["t03_nothing_available"]["stratum"], "should-not-act")

    def test_judged_tasks_are_mulhims_four(self):
        judged = sorted(e["scenario"] for e in MANIFEST["tasks"] if e["judged"])
        self.assertEqual(judged, [10, 23, 25, 26])

    def test_the_tests_and_kept_tasks_it_names_exist(self):
        for t in MANIFEST["tests"]:
            for path in t["tests"] + [t["evidence"]]:
                self.assertTrue((ROOT / path).exists(), path)
        for path in MANIFEST["from_our_runs"]["tasks"]:
            self.assertTrue((ROOT / path).exists(), path)


if __name__ == "__main__":
    unittest.main()
