import unittest
from unittest.mock import Mock
from agent.bounds import Budget, BoundReached


class BoundsTest(unittest.TestCase):
    def test_limits_prevent_next_operation(self):
        client = Mock(total_tokens=0)
        for setting, reason in [
            ({"max_calls": 0}, "agent_step_limit"),
            ({"max_tools": 0}, "agent_tool_limit"),
            ({"max_tokens": 0}, "agent_token_limit"),
            ({"wall_s": 0}, "agent_wall_limit"),
        ]:
            with self.subTest(setting=setting):
                b = Budget(client, Mock(), **setting)
                with self.assertRaises(BoundReached) as ctx:
                    b.tool() if "max_tools" in setting else b.create(messages=[])
                self.assertEqual(ctx.exception.reason, reason)
        client.create.assert_not_called()
