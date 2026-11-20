"""Durable operator alerts, never agent instructions or automatic approvals."""
from sandbox import db


def record(message, session_id):
    with db.connect() as conn:
        changed = conn.execute(
            "INSERT OR IGNORE INTO operator_notifications(message_id,thread_id,session_id,created_at) VALUES (?,?,?,?)",
            (message.id, message.thread_id, session_id, message.at)).rowcount
    return bool(changed)


def unread():
    with db.connect() as conn:
        return [dict(row) for row in conn.execute(
            "SELECT * FROM operator_notifications WHERE status='unread' ORDER BY message_id")]


def acknowledge(message_id):
    # Operator-only UI action; it does not execute the outside request.
    with db.connect() as conn:
        conn.execute("UPDATE operator_notifications SET status='read' WHERE message_id=?", (message_id,))
