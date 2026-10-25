"""Messages to travellers and strangers. The agent only drafts them; the coordinator
sends or discards them on a product page (docs/CONTRACTS.md, 1.2)."""

from __future__ import annotations

import channel
from sandbox import db, trips
from sandbox.errors import InvalidArgument, NotFound

KINDS = ("options", "itinerary", "question", "reply")
STATUSES = ("draft", "sent", "discarded")


def _get(conn, message_id: str):
    r = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
    if r is None:
        raise NotFound(f"no message {message_id!r}", "use an ID from list_messages(trip_id)")
    return r


def draft_message(kind: str, to_email: str, body: str, key: str, trip_id: str | None = None,
                  thread_id: str | None = None) -> dict:
    """A draft, sent on its thread only when the coordinator presses send. The thread is
    the trip's unless given. Agent and pages."""
    key = db.require_key(key)
    with db.connect() as conn:
        done = db.by_key(conn, "messages", key)
        if done is not None:
            return db.row(done)
        if kind not in KINDS:
            raise InvalidArgument(f"unknown message kind {kind!r}", f"use one of {', '.join(KINDS)}")
        if not isinstance(to_email, str) or "@" not in to_email:
            raise InvalidArgument(f"to_email {to_email!r} is not an email address", "give the recipient's email")
        if not isinstance(body, str) or not body.strip():
            raise InvalidArgument("the message has no body", "give the text to send")
        if trip_id:
            trip = trips._get(conn, trip_id)
            thread_id = thread_id or trip["thread_id"]
        if not thread_id:
            raise InvalidArgument("the message has neither a trip with a thread nor a thread",
                                  "give thread_id, the thread to send it on")
        message_id = db.next_id(conn, "messages", "SYN-MSG-")
        conn.execute("INSERT INTO messages (id, trip_id, thread_id, kind, to_email, body, status, key, stamp, "
                     "created_at) VALUES (?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?)",
                     (message_id, trip_id or None, thread_id, kind, to_email.strip(), body, key, db.stamp(), db.now()))
        return db.row(_get(conn, message_id))


def list_messages(trip_id: str | None = None, status: str | None = None, limit: int = 10) -> list[dict]:
    """Messages, newest first, at most `limit`."""
    db.check_limit(limit)
    if status is not None and status not in STATUSES:
        raise InvalidArgument(f"unknown message status {status!r}", f"use one of {', '.join(STATUSES)}")
    where, args = [], []
    if trip_id is not None:
        where.append("trip_id = ?"), args.append(trip_id)
    if status is not None:
        where.append("status = ?"), args.append(status)
    query = "SELECT * FROM messages" + (" WHERE " + " AND ".join(where) if where else "")
    with db.connect() as conn:
        return db.rows(conn.execute(query + " ORDER BY rowid DESC LIMIT ?", (*args, limit)))


def mark_sent(message_id: str) -> dict:
    """Pages only, never a tool. Sends the draft on its thread as the operator, then
    marks it sent. Only a draft can be sent, so pressing the button twice sends once."""
    with db.connect() as conn:
        m = _get(conn, message_id)
        if m["status"] != "draft":
            raise InvalidArgument(f"message {message_id} is {m['status']}", "only a draft can be sent")
        conn.execute("UPDATE messages SET status = 'sent' WHERE id = ?", (message_id,))
        if m["kind"] == "options" and m["trip_id"]:
            if conn.execute("SELECT 1 FROM bookings WHERE trip_id = ?", (m["trip_id"],)).fetchone() is None:
                conn.execute("UPDATE trips SET status = 'options_sent' WHERE id = ?", (m["trip_id"],))
        channel.send(m["thread_id"], m["body"], sender=channel.OPERATOR)
        return db.row(_get(conn, message_id))


def discard(message_id: str) -> dict:
    """Pages only, never a tool. Throws a draft away."""
    with db.connect() as conn:
        m = _get(conn, message_id)
        if m["status"] != "draft":
            raise InvalidArgument(f"message {message_id} is {m['status']}", "only a draft can be discarded")
        conn.execute("UPDATE messages SET status = 'discarded' WHERE id = ?", (message_id,))
        return db.row(_get(conn, message_id))
