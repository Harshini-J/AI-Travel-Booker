"""The console session's own record, outside the context window (docs/CONTRACTS.md 4.3.3).

Compaction throws information away, so what the session said and did also lives here, read from the
session's trace (the operator's turns and the agent's replies, written by the harness), never only in a
summary (Lecture 4, slides 31 to 33). Two things come from it:

    notes(lines)           identifiers and status per earlier turn, built by code. No model writes them
                           and no stranger's words reach them: they hold the operator's request in a few
                           words, the end of the turn, IDs, and the thread a turn waits on.
    search(lines, query)   the event log the agent can query (the search_session tool): the operator's and
                           the agent's own turns, matched by words, a snippet each with its turn number.

Both take the trace's lines for the session before the current turn.
"""

from __future__ import annotations

import re

LABEL_CHARS = 60
SNIPPET_CHARS = 240
NOTE_LIMIT = 20                  # newest turns only; older ones are in the log
_ID = re.compile(r"\bSYN-[A-Z]+-[A-Z0-9-]+\b")
_STOP = frozenset("the and for are was what which who when where how that this with from have has had you your "
                  "any all not but can did does its our out too one about into than then them they".split())


def flat(text) -> str:
    return " ".join(str(text or "").split())


def turns(lines):
    """[{n, operator, reply, waiting_for, actions, ids}] one per operator turn, oldest first.

    The reply is the last agent reply before the next operator turn."""
    out = []
    for line in lines:
        kind = line.get("type")
        if kind == "operator":
            out.append({"n": len(out) + 1, "operator": line.get("text") or "", "reply": "", "waiting_for": None,
                        "actions": [], "ids": []})
        elif kind == "reply" and out:
            current = out[-1]
            current["reply"] = line.get("text") or ""
            current["waiting_for"] = line.get("waiting_for")
            current["actions"] = [str(a) for a in (line.get("actions") or [])]
            current["ids"] = sorted(set(_ID.findall(" ".join(current["actions"]))))
    return out


def before_current(lines):
    """The lines before the current operator turn: the last operator line and what follows it are dropped."""
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].get("type") == "operator":
            return list(lines[:i])
    return list(lines)


def notes(lines):
    """Per-turn status for the turns before the current one, newest NOTE_LIMIT, as short strings."""
    out = []
    for t in turns(before_current(lines))[-NOTE_LIMIT:]:
        bits = [f"turn {t['n']}: {flat(t['operator'])[:LABEL_CHARS]}"]
        if t["waiting_for"]:
            bits.append(f"waiting for a reply on {t['waiting_for']}")
        elif t["reply"]:
            bits.append("answered")
        else:
            bits.append("no reply recorded")
        if t["ids"]:
            bits.append("records: " + ", ".join(t["ids"]))
        out.append("; ".join(bits))
    return out


def _stem(word):
    """A crude stem, enough that "approves" finds "approved" and "landing" finds "lands"."""
    for suffix in ("ing", "ed", "es", "s", "e"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[:-len(suffix)]
    return word


def _terms(query):
    words = re.findall(r"[a-z0-9][a-z0-9:.@-]*", str(query or "").lower())
    return [_stem(w.strip(".-:")) for w in words if len(w.strip(".-:")) >= 3 and w not in _STOP]


def _stems_of(text):
    return {_stem(w.strip(".-:")) for w in re.findall(r"[a-z0-9][a-z0-9:.@-]*", text.lower())}


def _snippet(text, terms):
    low = text.lower()
    hits = [m.start() for m in re.finditer(r"[a-z0-9][a-z0-9:.@-]*", low) if _stem(m.group().strip(".-:")) in terms]
    start = max(min(hits) - SNIPPET_CHARS // 3, 0) if hits else 0
    piece = flat(text[start:start + SNIPPET_CHARS])
    return ("..." if start else "") + piece + ("..." if start + SNIPPET_CHARS < len(text) else "")


def search(lines, query, limit=5):
    """The agent's query of the session's turns: {query, matched, results:[{turn, from, snippet}]}.

    A turn scores by how many of the query's words it contains; ties go to the newest turn. The current
    turn is not searched (it is already in the call). Nothing matched says so."""
    terms = _terms(query)
    found = []
    for t in turns(before_current(lines)):
        for who in ("operator", "reply"):
            text = t[who]
            have = _stems_of(text)
            score = sum(1 for term in terms if term in have)
            if score:
                found.append((score, t["n"], "operator" if who == "operator" else "agent", text))
    found.sort(key=lambda x: (-x[0], -x[1]))
    results = [{"turn": n, "from": who, "snippet": _snippet(text, terms)} for _, n, who, text in found[:limit]]
    return {"query": str(query), "matched": bool(results), "results": results}
