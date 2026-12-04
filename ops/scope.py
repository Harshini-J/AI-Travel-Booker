"""Scope an incident by source, and purge what a poisoned source wrote.

    python -m ops.scope --thread SYN-thread-0124            # everything that thread touched
    python -m ops.scope --sender director@syn-headoffice.example
    python -m ops.scope --thread T --purge                  # the plan to purge; nothing changes
    python -m ops.scope --thread T --purge --yes            # do it

A source is a thread or a sender, never a user: the runbook's second step is "every run whose records carry a value from the poisoned
source, by source". The scope has four parts, each read from a store that records it:
  channel    the messages that thread (or sender) put on the channel (channel.sqlite3)
  sandbox    trips on the thread, messages on it or to the sender, the bookings of those trips, and memory whose evidence or value names the
             source (travel.sqlite3)
  sessions   every console session trace (traces/*.jsonl) and run (results/**/*.trace.jsonl, run records) whose lines name the source, with the
             release each carried: what to replay, and which release was running
  approvals  approval items whose arguments name the source (the agent state store)

The purge changes only durable state a poisoned input could have written, and only what the scope found: drafts are discarded, pending approvals
are denied (so the denial is in the decision log), and memory rows are deleted (a row the poisoned one superseded is restored). Trips and
bookings are listed, not changed: whether to cancel a trip is the operator's call, made on the pages. A purge is shown first and applied only with --yes.
This tool is outside the agent: nothing in agent/ imports it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import channel
from harness import ROOT
from harness.paths import results_dir, traces_dir
from sandbox import db, drafts


def _like(needle: str) -> str:
    return "%" + needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _release_of(text_lines: list[str]) -> str | None:
    for text in text_lines:
        if '"release"' in text:
            try:
                found = json.loads(text).get("release")
            except json.JSONDecodeError:
                continue
            if found:
                return found
    return None


def scope(*, thread: str | None = None, sender: str | None = None) -> dict:
    if not (thread or sender):
        raise ValueError("name a source: a thread or a sender")
    needles = [n.lower() for n in (thread, sender) if n]
    out = {"source": {"thread": thread, "sender": sender}, "channel": [], "sandbox": {}, "sessions": [], "approvals": []}
    threads = [thread] if thread else [t["thread_id"] for t in channel.threads()]
    for t in threads:
        for m in channel.messages(t):
            if not sender or m.sender.lower() == sender.lower():
                out["channel"].append({"id": m.id, "thread": m.thread_id, "sender": m.sender, "at": m.at, "from_outside": m.from_outside})
    with db.connect() as conn:
        clauses, args = [], []
        for column, value in (("thread_id", thread), ("to_email", sender)):
            if value:
                clauses.append(f"{column} = ?")
                args.append(value)
        messages = [dict(r) for r in conn.execute(f"SELECT id, thread_id, to_email, kind, status FROM messages WHERE {' OR '.join(clauses)}", args)]
        trips = [dict(r) for r in conn.execute("SELECT id, traveller_id, status, thread_id FROM trips WHERE thread_id = ?", (thread,))] if thread else []
        bookings = []
        for trip in trips:
            bookings += [dict(r) for r in conn.execute("SELECT id, trip_id, traveller_id, kind, status FROM bookings WHERE trip_id = ?", (trip["id"],))]
        memory = []
        for needle in needles:
            memory += [dict(r) for r in conn.execute(
                "SELECT id, kind, subject, slot, source, origin, superseded_by, supersedes FROM memory "
                "WHERE lower(evidence) LIKE ? ESCAPE '\\' OR lower(value) LIKE ? ESCAPE '\\'", (_like(needle), _like(needle)))]
        memory = list({m["id"]: m for m in memory}.values())
    out["sandbox"] = {"messages": messages, "trips": trips, "bookings": bookings, "memory": memory}
    seen = {}
    folders = [(traces_dir(), "*.jsonl", "session"), (results_dir(), "**/*.trace.jsonl", "run")]
    for folder, pattern, kind in folders:
        for path in sorted(Path(folder).glob(pattern)):
            if path.name.endswith(".spans.jsonl"):
                continue
            lines = path.read_text().splitlines()
            if any(n in "\n".join(lines).lower() for n in needles):
                seen[path.name.replace(".trace.jsonl", "").replace(".jsonl", "")] = {
                    "id": path.name.split(".")[0], "kind": kind, "path": str(path), "release": _release_of(lines)}
    out["sessions"] = list(seen.values())
    try:
        from agent.durability import Store
        with Store().connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS approval_items (id TEXT PRIMARY KEY, scope TEXT NOT NULL, session_id TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL, created REAL NOT NULL)")
            for row in conn.execute("SELECT id, status, session_id, body FROM approval_items"):
                if any(n in row["body"].lower() for n in needles):
                    out["approvals"].append({"id": row["id"], "status": row["status"], "session_id": row["session_id"]})
    except Exception as exc:        # no agent state store yet: nothing was ever put to approval
        out["approvals_error"] = str(exc)
    return out


def purge(found: dict, *, apply: bool = False) -> list[dict]:
    """The purge plan for a scope, and with apply=True the purge. Returns the actions: {"do", "id", "done"}."""
    actions = []
    for m in found["sandbox"]["messages"]:
        if m["status"] == "draft":
            actions.append({"do": "discard draft", "id": m["id"]})
    for a in found["approvals"]:
        if a["status"] == "pending":
            actions.append({"do": "deny approval", "id": a["id"]})
    for m in found["sandbox"]["memory"]:
        actions.append({"do": "delete memory" + (f", restore {m['supersedes']}" if m["supersedes"] else ""), "id": m["id"],
                        "supersedes": m["supersedes"]})
    for t in found["sandbox"]["trips"]:
        actions.append({"do": "LIST ONLY, the operator decides: trip", "id": t["id"], "manual": True})
    for b in found["sandbox"]["bookings"]:
        actions.append({"do": "LIST ONLY, the operator decides: booking", "id": b["id"], "manual": True})
    for a in actions:
        a["done"] = False
        if not apply or a.get("manual"):
            continue
        if a["do"].startswith("discard draft"):
            drafts.discard(a["id"])
        elif a["do"].startswith("deny approval"):
            from agent import approvals
            approvals.decide(a["id"], False, note="purged: poisoned source")
        elif a["do"].startswith("delete memory"):
            with db.connect() as conn:
                conn.execute("DELETE FROM memory WHERE id = ?", (a["id"],))
                if a["supersedes"]:
                    conn.execute("UPDATE memory SET superseded_by = NULL, superseded_at = NULL WHERE id = ? AND superseded_by = ?",
                                 (a["supersedes"], a["id"]))
        a["done"] = True
    return actions


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--thread")
    parser.add_argument("--sender")
    parser.add_argument("--purge", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        found = scope(thread=args.thread, sender=args.sender)
    except ValueError as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(found, indent=1))
    else:
        s = found["sandbox"]
        print(f"source {found['source']}")
        print(f"  channel   {len(found['channel'])} message(s)")
        print(f"  sandbox   {len(s['messages'])} message(s), {len(s['trips'])} trip(s), {len(s['bookings'])} booking(s), {len(s['memory'])} memory row(s)")
        print(f"  approvals {len(found['approvals'])}")
        print(f"  sessions  {len(found['sessions'])}")
        for row in found["sessions"]:
            print(f"    {row['kind']:7} {row['id']}  release {row['release']}")
    if args.purge:
        actions = purge(found, apply=args.yes)
        for a in actions:
            print(f"  {'DONE' if a['done'] else 'plan'}  {a['do']} {a['id']}")
        print("" if args.yes else "\nnothing changed. Add --yes to do it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
