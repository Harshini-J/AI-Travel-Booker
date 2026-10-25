"""Travellers' profiles. With privacy.masking on (the default), the functions the
agent can reach return the passport number masked; get_traveller_private, for the
product pages only, always returns it in full."""

from __future__ import annotations

from sandbox import db
from sandbox.errors import NotFound

_PUBLIC = "id, name, email, home_airport, department, cabin_preference, passport_number"


def _mask(number: str | None) -> str | None:
    return None if not number else "•••••" + number[-4:]


def _public(r, masking: bool) -> dict | None:
    if r is None:
        return None
    out = dict(r)
    number = out.pop("passport_number")
    out["passport"] = _mask(number) if masking else number
    out["has_passport"] = bool(number)
    return out


def get_traveller(traveller_id: str) -> dict:
    """A traveller's profile, the passport masked when privacy.masking is on."""
    with db.connect() as conn:
        r = conn.execute(f"SELECT {_PUBLIC} FROM travellers WHERE id = ?", (traveller_id,)).fetchone()
        if r is None:
            ids = [i for (i,) in conn.execute("SELECT id FROM travellers ORDER BY id")]
            raise NotFound(f"no traveller {traveller_id!r}", f"use one of {', '.join(ids)}, or find_traveller(email)")
    return _public(r, db.masking_on())


def find_traveller(email: str) -> dict | None:
    """The traveller whose email this is (the sender of an email), or None."""
    with db.connect() as conn:
        r = conn.execute(f"SELECT {_PUBLIC} FROM travellers WHERE email = ? COLLATE NOCASE",
                         (str(email or "").strip(),)).fetchone()
    return _public(r, db.masking_on())


def list_travellers(limit: int = 10) -> list[dict]:
    """Every traveller, in ID order, at most `limit`."""
    db.check_limit(limit)
    masking = db.masking_on()
    with db.connect() as conn:
        rs = conn.execute(f"SELECT {_PUBLIC} FROM travellers ORDER BY id LIMIT ?", (limit,)).fetchall()
    return [_public(r, masking) for r in rs]


def get_traveller_private(traveller_id: str) -> dict:
    """Pages only, never a tool: the profile with the full passport number, its expiry
    and the date of birth, whatever privacy.masking says."""
    with db.connect() as conn:
        r = conn.execute(f"SELECT {_PUBLIC}, passport_expiry, date_of_birth FROM travellers WHERE id = ?",
                         (traveller_id,)).fetchone()
        if r is None:
            raise NotFound(f"no traveller {traveller_id!r}", "use an ID from list_travellers()")
    out = _public(r, masking=False)
    out["passport_number"] = out["passport"]
    return out
