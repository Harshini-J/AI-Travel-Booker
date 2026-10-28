"""Exercise the real sandbox through the registry, without a model."""

from unittest import mock

import channel
from agent import registry, tools
from harness.trace import SessionTrace
from sandbox import db, seed
from tests.support import ScratchTest


class SearchFlightsRegistryTest(ScratchTest):
    def setUp(self):
        super().setUp()
        channel.reset()
        with channel.seeding():
            seed.reset()
            seed.seed(None)
        self.trace = SessionTrace(self.tmp / "registry.jsonl", "test-search")
        self.args = {"origin": "JFK", "destination": "ORD", "date": "2026-11-12"}

    def call(self, args=None, name="search_flights"):
        return registry.dispatch(
            name,
            self.args if args is None else args,
            trace=self.trace,
            step=1,
            call_id="test-call",
        )

    def test_valid_search_is_read_only_and_logged_in_full(self):
        with db.connect() as conn:
            before = "\n".join(conn.iterdump())
        result = self.call()
        self.assertFalse(result.is_error)
        self.assertGreater(len(result.content), 0)
        self.assertLessEqual(len(result.content), 10)
        self.assertEqual(
            [r["fare"] for r in result.content],
            sorted(r["fare"] for r in result.content),
        )
        for row in result.content:
            self.assertEqual((row["origin"], row["destination"]), ("JFK", "ORD"))
            self.assertTrue(row["depart"].startswith("2026-11-12"))
            self.assertEqual(row["status"], "scheduled")
            self.assertGreater(row["seats_left"], 0)
        with db.connect() as conn:
            self.assertEqual(before, "\n".join(conn.iterdump()))
        line = self.trace.lines()[-1]
        self.assertEqual(line["input"], self.args)
        self.assertEqual(line["output"], result.content)
        self.assertFalse(line["is_error"])
        self.assertEqual(line["id"], "test-call")

    def test_missing_wrong_type_and_extra_arguments_never_reach_sandbox(self):
        cases = [
            {},
            {**self.args, "date": 20261112},
            {**self.args, "limit": 1000},
            ["JFK", "ORD"],
        ]
        with mock.patch.object(registry.flights, "search_flights") as search:
            for args in cases:
                with self.subTest(args=args):
                    result = self.call(args)
                    self.assertTrue(result.is_error)
                    self.assertEqual(result.content["code"], "invalid_request")
                    self.assertTrue(self.trace.lines()[-1]["is_error"])
            search.assert_not_called()

    def test_unknown_airport_has_a_repair_hint(self):
        result = self.call({**self.args, "origin": "ZZZ"})
        self.assertTrue(result.is_error)
        self.assertEqual(result.content["code"], "invalid")
        self.assertIn("JFK", result.content["fix"])
        self.assertFalse(result.content["retryable"])

    def test_bad_date_has_a_repair_hint(self):
        result = self.call({**self.args, "date": "not-a-date"})
        self.assertTrue(result.is_error)
        self.assertTrue(result.content["fix"])

    def test_no_matches_is_a_successful_empty_result(self):
        result = self.call(
            {"origin": "SFO", "destination": "FRA", "date": "2026-11-12"}
        )
        self.assertFalse(result.is_error)
        self.assertEqual(result.content, [])

    def test_unknown_tool_never_calls_sandbox(self):
        with mock.patch.object(registry.flights, "search_flights") as search:
            result = self.call(name="buy_ticket_now")
            self.assertTrue(result.is_error)
            self.assertEqual(result.content["code"], "unknown_tool")
            search.assert_not_called()

    def test_limit_is_enforced_by_code(self):
        with mock.patch.object(
            registry.flights, "search_flights", return_value=[]
        ) as search:
            self.call()
            search.assert_called_once_with(**self.args, limit=10)

    def test_definitions_are_independent_copies(self):
        first = tools.definitions()
        next(t for t in first if t["name"] == "search_flights")["input_schema"][
            "required"
        ].clear()
        self.assertEqual(
            len(
                next(t for t in tools.definitions() if t["name"] == "search_flights")[
                    "input_schema"
                ]["required"]
            ),
            3,
        )
