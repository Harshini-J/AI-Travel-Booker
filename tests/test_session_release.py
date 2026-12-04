import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.trace import SessionTrace


class SessionReleaseTest(unittest.TestCase):
    def test_two_writers_and_reopen_share_one_release(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.jsonl"
            first = SessionTrace(path, "session")
            second = SessionTrace(path, "session")
            with patch("harness.trace._current_release", side_effect=["r1", "r2"]) as current:
                first.event("start")
                second.event("span")
                SessionTrace(path, "session").end("done")
                self.assertEqual([row["release"] for row in first.lines()], ["r1"] * 3)
                other = SessionTrace(path.with_name("other.jsonl"), "other")
                other.event("start")
                self.assertEqual(other.lines()[0]["release"], "r2")
                self.assertEqual(current.call_count, 2)
