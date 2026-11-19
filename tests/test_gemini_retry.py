"""A provider's temporary server error is retried (agent/gemini.py with_server_retries). No network, no tokens."""
import unittest
from unittest import mock

from agent import gemini
from harness.backends import DailyQuotaReached, RateLimited


class InternalServerError(Exception):          # what the openai client raises for a 500
    status_code = 500


class BadRequest(Exception):
    status_code = 400


class Response:
    def __init__(self, code):
        self.status_code = code


class HttpStatus(Exception):                    # what httpx raises from raise_for_status
    def __init__(self, code):
        self.response = Response(code)


class ReadTimeout(Exception):
    pass


class ClassifyTest(unittest.TestCase):
    def test_server_errors_and_dropped_connections_are_temporary(self):
        for error in (InternalServerError(), HttpStatus(503), HttpStatus(502), HttpStatus(504), ReadTimeout()):
            with self.subTest(error=type(error).__name__):
                self.assertTrue(gemini.is_temporary_server_error(error))

    def test_a_wrong_request_a_rate_limit_and_a_quota_are_not(self):
        for error in (BadRequest(), HttpStatus(400), HttpStatus(401), HttpStatus(404), HttpStatus(429),
                      RateLimited("x"), DailyQuotaReached("x"), ValueError("x")):
            with self.subTest(error=type(error).__name__):
                self.assertFalse(gemini.is_temporary_server_error(error))


class RetryTest(unittest.TestCase):
    def run_with(self, outcomes):
        """call() raises or returns each outcome in turn; returns (result, calls, sleeps)."""
        calls, sleeps = [], []

        def call():
            calls.append(1)
            value = outcomes[len(calls) - 1]
            if isinstance(value, Exception):
                raise value
            return value
        with mock.patch.object(gemini, "throttled"):
            result = gemini.with_server_retries(call, sleep=sleeps.append)
        return result, len(calls), sleeps

    def test_one_server_error_then_success_returns_the_answer(self):
        result, calls, sleeps = self.run_with([InternalServerError(), "answer"])
        self.assertEqual((result, calls, sleeps), ("answer", 2, [2.0]))

    def test_waits_grow_and_three_retries_are_the_most(self):
        result, calls, sleeps = self.run_with([InternalServerError(), HttpStatus(503), ReadTimeout(), "answer"])
        self.assertEqual((result, calls, sleeps), ("answer", 4, [2.0, 4.0, 8.0]))

    def test_a_fourth_failure_is_raised_unchanged(self):
        errors = [InternalServerError() for _ in range(4)]
        with self.assertRaises(InternalServerError) as raised:
            self.run_with(errors)
        self.assertIs(raised.exception, errors[3])

    def test_a_wrong_request_is_not_retried(self):
        calls = []

        def call():
            calls.append(1)
            raise BadRequest()
        with self.assertRaises(BadRequest):
            gemini.with_server_retries(call, sleep=lambda s: calls.append("slept"))
        self.assertEqual(calls, [1])

    def test_the_backend_create_goes_through_it(self):
        backend = object.__new__(gemini.SelectiveGeminiBackend)
        answers = [InternalServerError(), ([], "end_turn", "m", None)]

        def once(self, **kwargs):
            value = answers.pop(0)
            if isinstance(value, Exception):
                raise value
            return value
        with mock.patch.object(gemini.SelectiveGeminiBackend, "_create_once", once), \
                mock.patch.object(gemini.time, "sleep") as sleep, mock.patch.object(gemini, "throttled"):
            result = backend.create(system="s", messages=[], tools=[])
        self.assertEqual(result[1], "end_turn")
        sleep.assert_called_once_with(2.0)


if __name__ == "__main__":
    unittest.main()
