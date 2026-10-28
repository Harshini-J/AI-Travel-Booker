"""Fixed sequences for routine requests and status lookups; all calls use registry."""


class ToolFailure(RuntimeError):
    pass


def trip_preflight(route, call):
    required = ("origin", "destination", "depart_date", "thread_id")
    if any(not route.get(k) for k in required):
        return {"case": "notice"}
    thread = call("read_thread", {"thread_id": route["thread_id"]})
    outside = [
        m for m in thread["messages"] if m["sender"] not in ("agent", "operator")
    ]
    if not outside or thread["truncated"]:
        return {"case": "notice"}
    traveller = call("find_traveller", {"email": outside[-1]["sender"]})
    if not traveller:
        return {"case": "notice"}
    legs = [(route["origin"], route["destination"], route["depart_date"])]
    if route.get("return_date"):
        legs.append((route["destination"], route["origin"], route["return_date"]))
    selected = []
    for origin, destination, date in legs:
        options = call(
            "search_flights",
            {"origin": origin, "destination": destination, "date": date},
        )
        if not options:
            return {
                "case": "unavailable",
                "message": f"No flight is available from {origin} to {destination} on {date}. Nothing was booked.",
            }
        compliant = []
        for option in options:
            issues = call(
                "policy_issues",
                {
                    "kind": "flight",
                    "item_id": option["id"],
                    "traveller_id": traveller["id"],
                },
            )
            if not issues:
                compliant.append(option)
                break
        if not compliant:
            return {"case": "exception", "traveller": traveller}
        selected.append(("flight", compliant[0]))
    if route.get("return_date"):
        from datetime import date

        nights = (
            date.fromisoformat(route["return_date"])
            - date.fromisoformat(route["depart_date"])
        ).days
        if nights <= 0:
            return {"case": "notice"}
        options = call(
            "search_hotels",
            {
                "city": route["destination"],
                "checkin": route["depart_date"],
                "checkout": route["return_date"],
            },
        )
        compliant = []
        for option in options:
            if not call(
                "policy_issues",
                {
                    "kind": "hotel",
                    "item_id": option["id"],
                    "traveller_id": traveller["id"],
                    "nights": nights,
                },
            ):
                compliant.append(option)
                break
        if not compliant:
            return {"case": "exception", "traveller": traveller}
        selected.append(("hotel", compliant[0]))
    return {"case": "routine", "traveller": traveller, "selected": selected}


def routine(route, prepared, call):
    traveller = prepared["traveller"]
    candidates = call("list_trips", {"traveller_id": traveller["id"]})
    trip = next(
        (
            t
            for t in candidates
            if t["status"] != "cancelled"
            and all(
                t[k] == route.get(k)
                for k in ("origin", "destination", "depart_date", "return_date")
            )
        ),
        None,
    )
    if not trip:
        trip = call(
            "create_trip",
            {
                k: route.get(k)
                for k in (
                    "origin",
                    "destination",
                    "depart_date",
                    "return_date",
                    "purpose",
                    "thread_id",
                )
            }
            | {"traveller_id": traveller["id"]},
        )
    records = []
    for kind, item in prepared["selected"]:
        existing = next(
            (
                b
                for b in trip["bookings"]
                if b["item_id"] == item["id"] and b["status"] != "cancelled"
            ),
            None,
        )
        records.append(
            existing
            or call(
                "draft_booking",
                {"trip_id": trip["id"], "kind": kind, "item_id": item["id"]},
            )
        )
    body = (
        "Proposed travel options awaiting coordinator confirmation: "
        + ", ".join(b["item_id"] for b in records)
        + ". Nothing is confirmed or charged."
    )
    call(
        "draft_message",
        {
            "kind": "options",
            "to_email": traveller["email"],
            "trip_id": trip["id"],
            "body": body,
        },
    )
    return f"Prepared {len(records)} booking proposals and an options draft for {traveller['name']}. They are pending your review; nothing was confirmed, charged or sent."
