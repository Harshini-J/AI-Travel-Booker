"""The work waiting, for the app's queue page.

waiting() returns one dict per open item, each with `id`, `summary`, `status` and
`since`: trips in requested, bookings in pending or cancel_requested, and messages
in draft. The queue page adds the threads that wait for an outside reply and
anything waiting for approval, so those are left out here.
"""

from __future__ import annotations

from sandbox import db


def waiting() -> list[dict]:
    with db.connect() as conn:
        items = [{"id": r["id"], "summary": f"{r['name']}: {r['origin']} to {r['destination']}, "
                                            f"{r['depart_date']}" + (f" to {r['return_date']}" if r["return_date"] else ""),
                  "status": "requested", "since": r["created_at"]}
                 for r in conn.execute("SELECT t.*, v.name FROM trips t JOIN travellers v ON v.id = t.traveller_id "
                                       "WHERE t.status = 'requested' ORDER BY t.rowid")]
        items += [{"id": r["id"], "summary": f"{r['name']}: {r['kind']} {r['item_id']}, {r['price']} USD"
                                             + (" (outside the policy)" if r["policy_issues"] not in ("[]", "") else ""),
                   "status": r["status"], "since": r["cancel_requested_at"] or r["created_at"]}
                  for r in conn.execute("SELECT b.*, v.name FROM bookings b JOIN travellers v ON v.id = b.traveller_id "
                                        "WHERE b.status IN ('pending', 'cancel_requested') ORDER BY b.rowid")]
        items += [{"id": r["id"], "summary": f"{r['kind']} to {r['to_email']}", "status": "draft",
                   "since": r["created_at"]}
                  for r in conn.execute("SELECT * FROM messages WHERE status = 'draft' ORDER BY rowid")]
    return items
