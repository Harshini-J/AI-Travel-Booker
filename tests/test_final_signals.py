import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from harness import spans
from harness.client import ModelClient, Usage
from harness.pricing import PriceSheet
from harness.settings import load_settings
from harness.spend import Ledger, SpendLimit
from harness.trace import SessionTrace


class SignalsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)

    def test_span_parent_release_and_source_location(self):
        trace = SessionTrace(self.path / "sample.jsonl", "sample")
        with spans.turn():
            trace.write({"type": "outside", "text": "private content", "release": "r-original"})
            trace.write({"type": "reply", "function": "operator_turn"})
        sidecar = self.path / "sample.spans.jsonl"
        child, parent = map(json.loads, sidecar.read_text().splitlines())
        self.assertEqual(child["parentSpanId"], parent["spanId"])
        self.assertEqual(child["traceId"], parent["traceId"])
        self.assertLessEqual(parent["startTimeUnixNano"], child["startTimeUnixNano"])
        self.assertEqual(child["release"], "r-original")
        self.assertNotIn("private content", sidecar.read_text())
        with trace.path.open("rb") as stream:
            stream.seek(parent["attributes"]["trace_offset"])
            self.assertEqual(json.loads(stream.readline())["type"], "reply")

    def test_competing_sessions_cannot_double_reserve_daily_headroom(self):
        def reserve(session):
            ledger = Ledger(self.path / "ledger", 1, 1)
            try:
                return ledger.reserve(session, .75)
            except SpendLimit:
                return None
        with ThreadPoolExecutor(2) as workers:
            won = [ticket for ticket in workers.map(reserve, ["a", "b"]) if ticket]
        self.assertEqual(len(won), 1)
        reopened = Ledger(self.path / "ledger", 1, 1)
        reopened.settle(won[0], .1)
        self.assertIsNotNone(reopened.reserve("c", .85))
        with self.assertRaises(SpendLimit):
            reopened.reserve("c", .2)

    def test_meter_refuses_before_backend_and_keeps_unknown_charge(self):
        from dataclasses import replace
        backend = Mock(free=False, settings=replace(load_settings(), session_spend_usd=.03))
        backend.create.side_effect = TimeoutError()
        with patch.dict(os.environ, TRAVEL_SPEND_DB=str(self.path / "ledger")):
            client = ModelClient(backend, PriceSheet())
            with self.assertRaises(TimeoutError):
                client.create(messages=[])
            with self.assertRaises(SpendLimit):
                client.create(messages=[])
            backend.create.assert_called_once()
