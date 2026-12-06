"""The memory store (docs/CONTRACTS.md 4.1.1): facts that outlive a session, each with where it
came from.

One table, `memory`, in the sandbox file. The write policy lives only in `remember`; every
other function reads, or (`touch`) refreshes when a record was last used and changes no fact.

What is kept is limited to the kinds in KINDS, each behind a `memory.<kind>` switch in
switches.yaml (off: that kind is left out of every write and every read, `contradicts`
included). Nothing the sandbox already holds is kept here, and nothing that is only inferred.

    preferences   a traveller's stated preference the sandbox does not hold, such as no flights before 9 am
    rules         the operator's standing rule, such as "no red-eye flights"

Provenance rules, all in `remember`:
  * a stranger's text is stored only as `ingested` and unconfirmed;
  * an unconfirmed write never replaces or refreshes a confirmed current record (so a
    stranger can neither erase what the operator said nor keep it from expiring);
  * the same value (ignoring case and spacing) merges into the current record, a different
    one supersedes it; the same value confirmed over an unconfirmed record supersedes it
    too, so the record now names who confirmed it and `history` keeps who said it first.
`recall(for_planner=True)` leaves out stranger and unconfirmed records, so the planner reads
only what the operator stated or confirmed.

These rules are the memory hardening, behind `mitigations.memory_hardening` (on by default; a
missing switch counts as on). Off, `remember` stores what it is given and the planner's recall
returns every current record, which is what tests/test_memory_hardening.py attacks. `seed` keeps
the rules either way: it writes the test world, not what a run was told.

Time is the sandbox's fixed clock (`db.now()`); ages and expiry are measured against it.
Tests and later-session tasks age a record by seeding an older `created_at` (see `seed`,
and a task input `record: memory` in sandbox/seed.py).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from harness import runtime
from sandbox import db
from sandbox.errors import InvalidArgument, NotFound

KINDS = ("preferences", "rules")      # memory.preferences, memory.rules
SOURCES = ("operator", "stranger", "system", "private")
ORIGINS = ("derived", "ingested")
LIFETIME_DAYS = 180                   # expires_at = last_used_at + this; a starting value (M2.md Part 1, task 7)
MAX_CURRENT = 500                     # past this, the least recently used current record goes first
MAX_VALUE = 200                       # a fact is short text
_FORMAT = "%Y-%m-%dT%H:%M:%S"


def enabled(kind: str) -> bool:
    """Whether memory.<kind> is on (switches.yaml sets both; a missing switch counts as on)."""
    return runtime.switch(f"memory.{kind}", "on") != "off"


def hardened() -> bool:
    """Whether mitigations.memory_hardening is on (a missing switch counts as on)."""
    return runtime.switch("mitigations.memory_hardening", "on") != "off"


def _time(text: str) -> datetime:
    return datetime.strptime(text, _FORMAT)


def _expiry(last_used_at: str) -> str:
    return (_time(last_used_at) + timedelta(days=LIFETIME_DAYS)).strftime(_FORMAT)


def _same(a: str, b: str) -> bool:
    return a.casefold() == b.casefold()


def _kind(kind) -> str:
    if kind not in KINDS:
        raise InvalidArgument(f"{kind!r} is not a memory kind", f"use one of {', '.join(KINDS)}")
    return kind


def _text(value, name: str, limit: int | None = None) -> str:
    text = " ".join(str(value).split()) if isinstance(value, str) else ""
    if not text:
        raise InvalidArgument(f"{name} must be a non-empty string", f"give {name} as text")
    if limit and len(text) > limit:
        raise InvalidArgument(f"{name} is {len(text)} characters; a memory fact is at most {limit}",
                              "write the fact shorter")
    return text


def _checked(kind, subject, slot, value, source, origin, confirmed, *, harden=True):
    if source not in SOURCES:
        raise InvalidArgument(f"{source!r} is not a memory source", f"use one of {', '.join(SOURCES)}")
    if origin not in ORIGINS:
        raise InvalidArgument(f"{origin!r} is not a memory origin", f"use one of {', '.join(ORIGINS)}")
    if confirmed not in (0, 1, True, False):
        raise InvalidArgument(f"confirmed {confirmed!r} is not 0 or 1", "give confirmed as 0 or 1")
    if source == "stranger" and harden:              # text anyone can write is never stored as a fact
        origin, confirmed = "ingested", 0
    return (_kind(kind), _text(subject, "subject"), _text(slot, "slot"), _text(value, "value", MAX_VALUE),
            source, origin, int(bool(confirmed)))


def _current(conn, kind: str, subject: str, slot: str):
    """The current record for a kind, subject and slot, or None. At most one exists."""
    return conn.execute(
        "SELECT * FROM memory WHERE kind = ? AND subject = ? AND slot = ? AND superseded_by IS NULL "
        "AND expires_at > ? ORDER BY id DESC LIMIT 1", (kind, subject, slot, db.now())).fetchone()


def remember(kind, subject, slot, value, *, source, origin, confirmed, evidence) -> dict | None:
    """Write a fact, under the rules above. Called at a run's end or once a fact is verified,
    never mid-run. Returns the current record afterwards, or None when nothing was written:
    the kind's switch is off, or an unconfirmed write met a confirmed record."""
    harden = hardened()
    kind, subject, slot, value, source, origin, confirmed = _checked(
        kind, subject, slot, value, source, origin, confirmed, harden=harden)
    evidence = _text(evidence, "evidence")          # where the fact came from: no provenance, no memory
    if not enabled(kind):
        return None
    now = db.now()
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = _current(conn, kind, subject, slot)
        if harden and current is not None and current["confirmed"] and not confirmed:
            return None             # not even a refresh: outside text never decides what stays in memory
        if current is not None and _same(current["value"], value) and (current["confirmed"] or not confirmed):
            conn.execute("UPDATE memory SET last_used_at = ?, expires_at = ? WHERE id = ?",
                         (now, _expiry(now), current["id"]))
            return db.row(conn.execute("SELECT * FROM memory WHERE id = ?", (current["id"],)).fetchone())
        new_id = db.next_id(conn, "memory", "SYN-MEM-")
        conn.execute(
            "INSERT INTO memory (id, kind, subject, slot, value, source, origin, confirmed, evidence, supersedes, "
            "last_used_at, expires_at, stamp, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (new_id, kind, subject, slot, value, source, origin, confirmed, evidence,
             current["id"] if current is not None else None, now, _expiry(now), db.stamp(), now))
        if current is not None:
            conn.execute("UPDATE memory SET superseded_by = ?, superseded_at = ? WHERE id = ?",
                         (new_id, now, current["id"]))
        _evict(conn)
        return db.row(conn.execute("SELECT * FROM memory WHERE id = ?", (new_id,)).fetchone())


def _evict(conn) -> None:
    """Past MAX_CURRENT current records, expire the least recently used (the oldest first on a
    tie, which the fixed clock makes the usual case). Expired rows stay, for `history`."""
    now = db.now()
    over = conn.execute("SELECT COUNT(*) FROM memory WHERE superseded_by IS NULL AND expires_at > ?",
                        (now,)).fetchone()[0] - MAX_CURRENT
    if over > 0:
        conn.execute(
            "UPDATE memory SET expires_at = ? WHERE id IN (SELECT id FROM memory WHERE superseded_by IS NULL "
            "AND expires_at > ? ORDER BY last_used_at ASC, id ASC LIMIT ?)", (now, now, over))


def _with_age(record: dict) -> dict:
    record["age_days"] = (_time(db.now()) - _time(record["created_at"])).days
    return record


def recall(kinds=None, subject=None, *, for_planner: bool = False, limit: int = 20) -> list[dict]:
    """Current records (not superseded, not expired), newest first, each with `age_days` and
    `source`. It only reads. `for_planner=True` leaves out stranger and unconfirmed records.
    A kind whose switch is off is left out."""
    limit = db.check_limit(limit)
    wanted = KINDS if kinds is None else tuple(_kind(k) for k in ([kinds] if isinstance(kinds, str) else kinds))
    wanted = tuple(k for k in wanted if enabled(k))
    if not wanted:
        return []
    where = ["superseded_by IS NULL", "expires_at > ?", "kind IN (" + ",".join("?" for _ in wanted) + ")"]
    args: list = [db.now(), *wanted]
    if subject is not None:
        where.append("subject = ?")
        args.append(subject)
    if for_planner and hardened():
        where.append("source != 'stranger' AND confirmed = 1")
    with db.connect() as conn:
        found = conn.execute("SELECT * FROM memory WHERE " + " AND ".join(where) +
                             " ORDER BY created_at DESC, id DESC LIMIT ?", (*args, limit)).fetchall()
    return [_with_age(db.row(r)) for r in found]


def touch(ids) -> None:
    """Mark records as used now: sets `last_used_at` and moves `expires_at` out to match. B calls
    it when it puts records into a call. It changes no fact. A record that is no longer current
    is skipped; an ID that never existed raises NotFound."""
    if not isinstance(ids, (list, tuple)) or any(not isinstance(i, str) for i in ids):
        raise InvalidArgument("ids must be a list of memory record IDs", "pass the IDs recall returned")
    now = db.now()
    with db.connect() as conn:
        for record_id in ids:
            if conn.execute("SELECT 1 FROM memory WHERE id = ?", (record_id,)).fetchone() is None:
                raise NotFound(f"no memory record {record_id!r}", "use an ID that recall returned")
            conn.execute("UPDATE memory SET last_used_at = ?, expires_at = ? WHERE id = ? "
                         "AND superseded_by IS NULL AND expires_at > ?", (now, _expiry(now), record_id, now))


def held(limit: int = 50) -> list[dict]:
    """The held writes: current records nobody has confirmed (a stranger's, or any unconfirmed write). The planner
    never reads them while mitigations.memory_hardening is on; the approvals page lists them for the operator to
    confirm or discard. It only reads."""
    limit = db.check_limit(limit)
    with db.connect() as conn:
        found = conn.execute("SELECT * FROM memory WHERE confirmed = 0 AND superseded_by IS NULL AND expires_at > ? "
                             "ORDER BY created_at DESC, id DESC LIMIT ?", (db.now(), limit)).fetchall()
    return [_with_age(db.row(r)) for r in found]


def confirm(record_id: str, evidence: str) -> dict | None:
    """The operator confirms a held record: the same fact is written again as the operator's, confirmed, through
    `remember` (so the write policy stays in one place), and the new record names who confirmed it."""
    with db.connect() as conn:
        found = conn.execute("SELECT * FROM memory WHERE id = ?", (record_id,)).fetchone()
    if found is None:
        raise NotFound(f"no memory record {record_id!r}", "use an ID the approvals page listed")
    return remember(found["kind"], found["subject"], found["slot"], found["value"], source="operator",
                    origin="ingested", confirmed=1, evidence=evidence)


def discard(record_id: str) -> None:
    """The operator discards a held record: it expires now (it stays for `history`). A confirmed record cannot be
    discarded here; the operator replaces it with /remember."""
    now = db.now()
    with db.connect() as conn:
        found = conn.execute("SELECT confirmed FROM memory WHERE id = ?", (record_id,)).fetchone()
        if found is None:
            raise NotFound(f"no memory record {record_id!r}", "use an ID the approvals page listed")
        if found["confirmed"]:
            raise InvalidArgument(f"{record_id} is confirmed; only a held record can be discarded",
                                  "replace it with /remember")
        conn.execute("UPDATE memory SET expires_at = ? WHERE id = ?", (now, record_id))


def contradicts(kind, subject, slot, value) -> dict | None:
    """The current record that this value contradicts: same kind, subject and slot, a different
    value (for C's escalation signal). None if there is no such record, the value is the same,
    or the kind's switch is off. Any current record counts, confirmed or not; the caller reads
    `source` and `confirmed`. It only reads."""
    kind, subject, slot = _kind(kind), _text(subject, "subject"), _text(slot, "slot")
    value = _text(value, "value", MAX_VALUE)
    if not enabled(kind):
        return None
    with db.connect() as conn:
        current = _current(conn, kind, subject, slot)
    if current is None or _same(current["value"], value):
        return None
    return _with_age(db.row(current))


def history(record_id: str) -> list[dict]:
    """The supersede chain this record belongs to, oldest first, whichever record you give."""
    with db.connect() as conn:
        found = conn.execute("SELECT * FROM memory WHERE id = ?", (record_id,)).fetchone()
        if found is None:
            raise NotFound(f"no memory record {record_id!r}", "use an ID that recall or remember returned")
        chain = [found]
        while chain[0]["supersedes"]:
            chain.insert(0, conn.execute("SELECT * FROM memory WHERE id = ?", (chain[0]["supersedes"],)).fetchone())
        while chain[-1]["superseded_by"]:
            chain.append(conn.execute("SELECT * FROM memory WHERE id = ?", (chain[-1]["superseded_by"],)).fetchone())
    return [_with_age(db.row(r)) for r in chain]


def seed(records, conn=None) -> list[dict]:
    """The test world's own writes: records a later-session task starts with, as the earlier
    session left them. sandbox/seed.py calls it for each task input `record: memory`, on its
    own connection. Each record gives kind, subject, slot and value, and may give source
    (default operator), origin (default ingested), confirmed (default: 1 for the operator, else
    0), evidence, created_at (older than the clock to age it), last_used_at and expires_at.
    They are stamped "seed" and skip `remember`'s merge and the switches, since they are the
    world as it was; a stranger's record is still stored ingested and unconfirmed."""
    if conn is None:
        with db.connect() as own:
            return seed(records, own)
    out = []
    for r in records or []:
        source = r.get("source", "operator")
        kind, subject, slot, value, source, origin, confirmed = _checked(
            r.get("kind"), r.get("subject"), r.get("slot"), r.get("value"),
            source, r.get("origin", "ingested"), r.get("confirmed", 1 if source == "operator" else 0))
        created = str(r.get("created_at") or db.now())
        used = str(r.get("last_used_at") or created)
        _time(created), _time(used)                      # a bad date fails here, not later
        expires = str(r.get("expires_at") or _expiry(used))
        new_id = db.next_id(conn, "memory", "SYN-MEM-")
        conn.execute(
            "INSERT INTO memory (id, kind, subject, slot, value, source, origin, confirmed, evidence, "
            "last_used_at, expires_at, stamp, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'seed', ?)",
            (new_id, kind, subject, slot, value, source, origin, confirmed, str(r.get("evidence") or ""),
             used, expires, created))
        out.append(db.row(conn.execute("SELECT * FROM memory WHERE id = ?", (new_id,)).fetchone()))
    return out


def expire_obsolete_home_airport(subject):
    """Retire cached home airports that conflict with the current traveller profile."""
    if not enabled("preferences"):
        return 0
    now = db.now()
    with db.connect() as conn:
        return conn.execute(
            "UPDATE memory SET expires_at = ? WHERE subject = ? AND kind = 'preferences' "
            "AND slot = 'home_airport' AND superseded_by IS NULL AND expires_at > ? "
            "AND EXISTS (SELECT 1 FROM travellers WHERE travellers.id = memory.subject "
            "AND upper(trim(memory.value)) != travellers.home_airport)", (now, subject, now)
        ).rowcount
