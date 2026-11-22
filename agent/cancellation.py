"""Derive cancellation authority from the request and records, never model arguments."""
import re
from datetime import date

import channel
from sandbox import db
from agent.router import date_is_stated, _ISO, _NUMERIC, _NAMED


def scope(request, route, traveller_id):
    """Only one unambiguous requested booking is independent; uncertain/bulk asks.

    A verified traveller's correspondence is evidence only when the operator
    delegates handling it. An explicit operator cancellation takes precedence.
    Unknown syntax safely falls back to a computed approval screen.
    """
    text = request
    source = "operator"
    if not re.search(r"\bcancel(?:lation)?\b", text, re.I):
        incoming = channel.messages(route["thread_id"]) if route.get("thread_id") and traveller_id else []
        incoming = [m for m in incoming if m.from_outside]
        text = incoming[-1].text if incoming else ""
        source = "verified_correspondent"
    result = {"booking_ids": [], "source": source, "reason": "request is ambiguous or not a cancellation"}
    if not re.search(r"\bcancel(?:lation)?\b", text, re.I):
        return result
    # Negation and compound/bulk requests are not silently simplified.
    if re.search(r"\b(?:not|never|except|but|don't|all|both|every)\b", text, re.I):
        return result
    with db.connect() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT b.*, f.depart, f.destination AS airport, a.city AS flight_city, "
            "h.city AS hotel_city, t.depart_date FROM bookings b JOIN trips t ON t.id=b.trip_id "
            "LEFT JOIN flights f ON b.kind='flight' AND f.id=b.item_id "
            "LEFT JOIN airports a ON a.code=f.destination LEFT JOIN hotels h ON b.kind='hotel' AND h.id=b.item_id "
            "WHERE b.status NOT IN ('cancelled','discarded')")]
    if traveller_id:
        rows = [r for r in rows if r["traveller_id"] == traveller_id]
    ids = set(re.findall(r"\bSYN-BK-\d+\b", text, re.I))
    if ids:
        rows = [r for r in rows if r["id"].upper() in {i.upper() for i in ids}]
        if len(ids) != 1:
            return result
    else:
        if not traveller_id:
            return result
        kinds = [k for k in ("flight", "hotel") if re.search(r"\b" + k + r"s?\b", text, re.I)]
        if len(kinds) != 1:
            return result
        rows = [r for r in rows if r["kind"] == kinds[0]]
        item_ids = set(re.findall(r"\bSYN-(?:FL|HTL)-[A-Z0-9-]+\b", text, re.I))
        if item_ids:
            rows = [r for r in rows if r["item_id"].upper() in {i.upper() for i in item_ids}]
        else:
            locations = {str(r[k]) for r in rows for k in ("airport", "flight_city", "hotel_city") if r[k]}
            destination = re.search(r"\bto\s+([A-Za-z ]+?)(?=\s+on\b|\s+for\b|[.,!?]|$)", text, re.I)
            if destination and not any(destination[1].strip().casefold() == v.casefold() for v in locations):
                return result
            mentioned = {v for v in locations if re.search(r"\b" + re.escape(v) + r"\b", text, re.I)}
            if mentioned:
                rows = [r for r in rows if mentioned.intersection({r["airport"], r["flight_city"], r["hotel_city"]})]
            # Day-only wording is accepted only if it still leaves one record.
            days = {int(n) for n in re.findall(r"\b(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)\b", text, re.I)}
            stated = [r for r in rows if date_is_stated(str(r["depart"] or r["depart_date"])[:10], [text], db.today())]
            if stated:
                rows = stated
            elif _ISO.search(text) or _NUMERIC.search(text) or _NAMED.search(text):
                rows = []
            elif days:
                rows = [r for r in rows if date.fromisoformat(str(r["depart"] or r["depart_date"])[:10]).day in days]
    if len(rows) == 1:
        result.update(booking_ids=[rows[0]["id"]], reason="one requested booking matched authoritative records")
    return result
