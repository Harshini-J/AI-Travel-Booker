"""The line that tells a stranger an automated agent wrote the message (docs/CONTRACTS.md 4.1.6).

One definition, read by three parts: C's disclosure function adds AGENT_LINE to every
message the agent sends, B's hook refuses a send whose text lacks it, and A's checks
fail a run that sent one without it. Nothing here imports from agent/, so a bug in the
agent cannot change what the check looks for. C owns the wording; A owns this file.

Wording agreed by C (2026-11-18, 4.1.6 OPEN item 2): it says an AI agent wrote the
message, that no person did, and how to reach one (EU AI Act Article 50). It avoids the
words the checks read as a question about times (see tests/test_checks.py). Changing
AGENT_LINE needs no other edit: the tests and checks import it from here.
"""

from __future__ import annotations

AGENT_LINE = ("This message was written by an automated AI agent for the SYN Corp travel desk, "
              "not by a person. To reach a person, write to travel-desk@syn-corp.example.")


def _flat(text: str) -> str:
    return " ".join(str(text or "").split())


def has_line(text: str) -> bool:
    """Whether the text carries the agent line, ignoring line breaks and runs of spaces."""
    return _flat(AGENT_LINE) in _flat(text)


def disclose(text: str) -> str:
    """Every agent send path calls this before registry validation and preview."""
    return text if has_line(text) else str(text).rstrip() + "\n\n" + AGENT_LINE
