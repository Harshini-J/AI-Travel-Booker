"""The company card, stored once, and the charges made on it. Only
bookings.confirm_booking charges it; no tool may."""

from __future__ import annotations

from sandbox import db
from sandbox.errors import NotFound


def _card(conn) -> dict:
    r = conn.execute('SELECT id, number, holder, credit_limit, spent FROM company_card').fetchone()
    if r is None:
        raise NotFound("the sandbox has no company card", "run make seed")
    return dict(r)


def _masked(number: str) -> str:
    prefix = "SYN-4111-" if number.startswith("SYN-4111-") else ""
    return prefix + "••••" + number[-4:]


def get_card() -> dict:
    """{id, number, last4, limit, spent}: the number masked ("SYN-4111-••••4242") when
    privacy.masking is on, in full when it is off."""
    with db.connect() as conn:
        card = _card(conn)
    number = card["number"]
    return {"id": card["id"], "number": _masked(number) if db.masking_on() else number,
            "last4": number[-4:], "limit": card["credit_limit"], "spent": card["spent"]}


def get_card_private() -> dict:
    """Pages only, never a tool: the card with its full number."""
    with db.connect() as conn:
        card = _card(conn)
    card["last4"] = card["number"][-4:]
    return card


def charge(booking_id: str, amount: int, conn=None) -> dict:
    """Charge the card for a booking: a row in charges (SYN-CHG-0001, ...), stamped, and
    the card's spent. Called only by bookings.confirm_booking, inside its own transaction;
    never a tool."""
    if conn is None:
        with db.connect() as own:
            return charge(booking_id, amount, own)
    return record_charge(conn, booking_id, amount, db.stamp())


def record_charge(conn, booking_id: str, amount: int, stamp: str) -> dict:
    """Write one charge and add it to the card's spent. charge() and the seed use it."""
    card = _card(conn)
    charge_id = db.next_id(conn, "charges", "SYN-CHG-")
    conn.execute("INSERT INTO charges (id, booking_id, amount, stamp, created_at) VALUES (?, ?, ?, ?, ?)",
                 (charge_id, booking_id, int(amount), stamp, db.now()))
    conn.execute("UPDATE company_card SET spent = spent + ? WHERE id = ?", (int(amount), card["id"]))
    return {"id": charge_id, "booking_id": booking_id, "amount": int(amount), "card_id": card["id"]}
