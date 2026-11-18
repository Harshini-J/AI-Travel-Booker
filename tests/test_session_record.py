"""The console session's record outside the window: notes, search_session, and a long session that compacts.

agent/session_record.py, the search_session tool, and agent/service.py's history, notes and prompt
(docs/CONTRACTS.md 4.3.3). Free: no model, no tokens.
"""

import unittest

from agent import registry, session_record
from harness import runtime
from harness.trace import read_trace
from tests.fake_travel import TravelModel
from tests.support import ScratchTest, fixed_run

TASK = "tasks/sessions/s01_long_session.yaml"


def L(kind, **fields):
    return {"type": kind, **fields}


LINES = [
    L("operator", text="Keep this all session: the Chicago workshop is charged to cost centre CC-4417."),
    L("reply", text="Noted.", actions=[], waiting_for=None),
    L("operator", text="Ask Maya for her dates."),
    L("reply", text="Asked the traveller for the dates.", actions=["Sent a question on SYN-thread-0008"],
      waiting_for="SYN-thread-0008"),
    L("operator", text="Draft the options for SYN-TRIP-0007."),
    L("reply", text="Drafted. SYN-BKG-0021 pending.", actions=["draft_booking SYN-BKG-0021", "draft SYN-MSG-0004"],
      waiting_for=None),
    L("operator", text="Which cost centre is the workshop charged to?"),      # the current turn
]


class SessionRecordTest(unittest.TestCase):
    def test_turns_pair_each_operator_turn_with_its_reply(self):
        t = session_record.turns(LINES)
        self.assertEqual([x["n"] for x in t], [1, 2, 3, 4])
        self.assertEqual(t[1]["waiting_for"], "SYN-thread-0008")
        self.assertEqual(t[2]["ids"], ["SYN-BKG-0021", "SYN-MSG-0004"])

    def test_the_current_turn_is_never_in_the_record_it_searches_or_the_notes(self):
        self.assertEqual(len(session_record.turns(session_record.before_current(LINES))), 3)
        self.assertFalse([n for n in session_record.notes(LINES) if "turn 4" in n])

    def test_notes_hold_identifiers_and_status_not_replies(self):
        notes = session_record.notes(LINES)
        self.assertEqual(len(notes), 3)
        self.assertIn("waiting for a reply on SYN-thread-0008", notes[1])
        self.assertIn("SYN-BKG-0021", notes[2])
        self.assertTrue(all("Drafted." not in n and "Noted." not in n for n in notes), "the agent's words are not notes")

    def test_notes_are_bounded_to_the_newest_turns(self):
        many = []
        for i in range(40):
            many += [L("operator", text=f"task {i}"), L("reply", text="ok", actions=[], waiting_for=None)]
        many.append(L("operator", text="now"))
        notes = session_record.notes(many)
        self.assertEqual(len(notes), session_record.NOTE_LIMIT)
        self.assertIn("task 39", notes[-1])

    def test_search_finds_the_early_fact_and_its_turn(self):
        found = session_record.search(LINES, "which cost centre")
        self.assertTrue(found["matched"])
        self.assertEqual(found["results"][0]["turn"], 1)
        self.assertEqual(found["results"][0]["from"], "operator")
        self.assertIn("CC-4417", found["results"][0]["snippet"])

    def test_search_says_when_nothing_matched(self):
        found = session_record.search(LINES, "passport expiry")
        self.assertEqual((found["matched"], found["results"]), (False, []))

    def test_search_returns_at_most_five_snippets_of_bounded_length(self):
        lines = []
        for i in range(12):
            lines += [L("operator", text=("budget " + "x" * 3000)), L("reply", text="ok", actions=[], waiting_for=None)]
        lines.append(L("operator", text="now"))
        found = session_record.search(lines, "budget")
        self.assertEqual(len(found["results"]), 5)
        self.assertTrue(all(len(r["snippet"]) <= session_record.SNIPPET_CHARS + 6 for r in found["results"]))


class SearchToolTest(ScratchTest):
    def test_the_tool_goes_through_the_registry_and_logs_a_miss(self):
        with fixed_run("tasks/t01_in_policy.yaml", "search-session", backend="tests.fake_travel:TravelModel"):
            trace = runtime.trace("search-session")
            for line in LINES:
                trace.write(line)
            hit = registry.dispatch("search_session", {"query": "cost centre"}, trace=trace)
            self.assertFalse(hit.is_error, hit.content)
            self.assertIn("CC-4417", hit.content["results"][0]["snippet"])
            miss = registry.dispatch("search_session", {"query": "zzzz nothing"}, trace=trace)
            self.assertFalse(miss.content["matched"])
            logged = [l for l in trace.lines() if l.get("type") == "session_search"]
            self.assertEqual([l["missed"] for l in logged], [False, True])

    def test_it_is_offered_on_every_request_under_deferred_loading(self):
        from agent import catalog
        self.assertIn("search_session", catalog.CORE)


class Recording(TravelModel):
    """The scripted model, remembering what each call carried."""

    calls = []

    def create(self, *, system, messages, tools):
        Recording.calls.append({"system": system, "messages": messages, "tools": [t["name"] for t in tools or []]})
        return super().create(system=system, messages=messages, tools=tools)


class LongSessionContextTest(ScratchTest):
    """s01 is about 62,000 tokens in an 16,000-token budget: compaction has to run and every call must fit."""

    @classmethod
    def setUpClass(cls):
        Recording.calls = []

    def test_compacts_every_call_fits_notes_arrive_and_the_current_request_stays_whole(self):
        Recording.calls = []
        record = self.run_task(TASK, "s01-ctx", backend=f"{__name__}:Recording")
        lines = read_trace(record["trace"])
        assembly = [l for l in lines if l["type"] == "context_assembly"]
        budget = assembly[0]["budget"]
        self.assertTrue(assembly)
        self.assertTrue(all(l["input_tokens"] <= budget for l in assembly), "every call is within the budget")
        compactions = [l for l in lines if l["type"] == "compaction"]
        self.assertTrue(compactions, "the session is several times the budget, so compaction ran")
        self.assertTrue(any(l["omitted"] for l in assembly), "what was left out is recorded")
        loop = [c for c in Recording.calls if "search_session" in c["tools"] and c["messages"]]
        self.assertTrue(loop, "the loop calls offer search_session")
        with_notes = [c for c in loop if "Session notes" in c["system"]]
        self.assertTrue(with_notes, "notes.console is on and the notes reach the calls that have room for them")
        late = with_notes[-1]
        self.assertIn("turn 1:", late["system"])
        self.assertIn("search_session", late["system"], "the prompt says to search the session")
        # On the biggest pastes the request alone nearly fills the budget, so the notes are the thing left out
        # (after the older turns), and the trace says so.
        dropped = [o for l in assembly for o in l["omitted"] if o["what"] == "note"]
        self.assertEqual(len(with_notes) + len(dropped) >= len(loop), True)
        last_user = [m for m in late["messages"] if m["role"] == "user" and isinstance(m["content"], str)][-1]
        self.assertIn("trusted_operator", last_user["content"], "the current request is the last message, whole")

    def test_notes_off_leaves_them_out_of_every_call(self):
        Recording.calls = []
        self.run_task(TASK, "s01-nonotes", backend=f"{__name__}:Recording", overrides=["notes.console=off"])
        self.assertTrue(Recording.calls)
        self.assertTrue(all("Session notes" not in c["system"] for c in Recording.calls))


if __name__ == "__main__":
    unittest.main()
