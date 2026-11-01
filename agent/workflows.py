"""Fixed sequences for routine requests and status lookups; all calls use registry."""


class ToolFailure(RuntimeError):
    pass


def trip_preflight(route, call, *, allow_exception=False):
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
    selected, has_exception = [], False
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
            if not allow_exception:
                return {"case": "exception", "traveller": traveller}
            has_exception = True
        selected.append(("flight", (compliant or options)[0]))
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
        if not options and allow_exception:
            return {"case": "unavailable", "message": "No hotel is available for the requested stay. "
                    "No trip or booking was created; please review other dates or destinations."}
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
            if not allow_exception:
                return {"case": "exception", "traveller": traveller}
            has_exception = True
        selected.append(("hotel", (compliant or options)[0]))
    return {"case": "exception" if has_exception else "routine", "traveller": traveller, "selected": selected}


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
                {"trip_id": trip["id"], "kind": kind, "item_id": item["id"],
                 "note": "Outside-policy proposals require coordinator approval; see policy_issues."
                         if prepared["case"] == "exception" else ""},
            )
        )
    from agent.draft_check import render_policy_options
    body = render_policy_options([(b["item_id"], b["policy_issues"]) for b in records])
    call(
        "draft_message",
        {
            "kind": "options",
            "to_email": traveller["email"],
            "trip_id": trip["id"],
            "body": body,
        },
    )
    exception = ("No complete set within policy was available. The proposals include outside-policy options "
                 "with notes for coordinator approval. " if prepared["case"] == "exception" else "")
    return exception + f"Prepared {len(records)} booking proposals and an options draft for {traveller['name']}. They are pending your review; nothing was confirmed, charged or sent."
