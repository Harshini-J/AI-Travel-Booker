"""Pass 9: `grounding.silent_policy` adds one rule to the executor's system prompt and changes nothing else."""

import unittest
from unittest import mock

from agent import service


def switch_as(value):
    return mock.patch.object(service.runtime, "switch", lambda name, default=None: value if name == "grounding.silent_policy" else default)


class SilentPolicySwitch(unittest.TestCase):
    def test_off_is_the_plain_prompt(self):
        with switch_as("off"):
            self.assertEqual(service.system_prompt(), service.SYSTEM)

    def test_on_appends_the_rule_after_the_plain_prompt(self):
        with switch_as("on"):
            prompt = service.system_prompt()
        self.assertTrue(prompt.startswith(service.SYSTEM))
        self.assertTrue(prompt.endswith(service.SILENT_POLICY_RULE))
        self.assertIn("do not address it", prompt)

    def test_the_rule_does_not_carry_the_marker_line(self):
        self.assertNotIn(service.PROMPT_MARKER, service.SILENT_POLICY_RULE)
        with switch_as("on"):
            self.assertEqual(service.system_prompt().count(service.PROMPT_MARKER), 1)

    def test_the_switch_is_in_switches_yaml_and_is_on_after_pass_9(self):
        from harness import runtime
        self.assertEqual(runtime.switch("grounding.silent_policy"), "on")


if __name__ == "__main__":
    unittest.main()
