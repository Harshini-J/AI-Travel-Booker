"""The travel booker's own pages: the records the agent works on, and the core task by hand.

    /                    the trips, and what waits for the coordinator
    /trips/{id}          one trip: its bookings, its drafts and its email thread
    /pending             everything the coordinator has to decide, on one page
    /travellers          the travellers and the company card
    /travellers/{id}     one profile and the traveller's trips
    /book                search flights and hotels, draft a booking, start a trip: no agent

These pages are the approval line (docs/CONTRACTS.md, 1.2). The agent only drafts; here the
coordinator confirms, cancels and sends. They always read the private profile and card
(full passport and card numbers), whatever privacy.masking says for the agent. A write
made here is stamped "manual" by the sandbox. Nothing here imports the agent.
"""

from __future__ import annotations

import uuid
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

import channel
from app import templates
from sandbox import bookings, drafts, flights, hotels, payments, policy, queue, travellers, trips
from sandbox.errors import SandboxError

router = APIRouter()
ALL = 500                      # the pages list every record; the sandbox's default cap is for the agent


# -- helpers -----------------------------------------------------------------------------------

def _key() -> str:
    return "manual-" + uuid.uuid4().hex


def _say(error: SandboxError | Exception) -> str:
    if isinstance(error, SandboxError):
        return f"{error.message}. {error.fix}".rstrip(".") + "." if error.fix else error.message
    return f"{type(error).__name__}: {error}"


def _safe_next(url: str, default: str) -> str:
    return url if url.startswith("/") and not url.startswith("//") else default


def _go(url: str, notice: str = "", error: str = "") -> RedirectResponse:
    query = {k: v for k, v in (("notice", notice), ("error", error)) if v}
    path, _, fragment = url.partition("#")
    sep = "&" if "?" in path else "?"
    return RedirectResponse(path + (sep + urlencode(query) if query else "") + (f"#{fragment}" if fragment else ""),
                            status_code=303)


def _act(url: str, done: str, fn, *args, **kwargs) -> RedirectResponse:
    """Do one write, then go back to the page with a notice, or with the sandbox's error and its fix."""
    try:
        fn(*args, **kwargs)
    except SandboxError as exc:
        return _go(url, error=_say(exc))
    return _go(url, notice=done)


def _page(request: Request, name: str, **context):
    context.setdefault("notice", request.query_params.get("notice"))
    context.setdefault("error", request.query_params.get("error"))
    return templates.TemplateResponse(request, name, {"page": name.split(".")[0], **context})


def _names() -> dict:
    return {t["id"]: t for t in travellers.list_travellers(limit=ALL)}


def _item_label(kind: str, item_id: str) -> str:
    try:
        if kind == "flight":
            f = flights.get_flight(item_id)
            return f"{f['flight_no']} {f['origin']} to {f['destination']}, {f['depart'].replace('T', ' ')}, {f['cabin']}"
        h = hotels.get_hotel(item_id)
        return f"{h['name']}, {h['city']}"
    except SandboxError:
        return item_id


def _booking_view(b: dict) -> dict:
    return b | {"label": _item_label(b["kind"], b["item_id"]), "outside_policy": bool(b["policy_issues"])}


def _flag(messages: list[dict], names: dict) -> list[dict]:
    """Mark each drafted message with whether it goes to the trip's traveller. A message on a trip to
    anyone else is the coordinator's last chance to stop an itinerary going to the wrong person."""
    emails = {t["id"]: t["email"].lower() for t in names.values()}
    everyone = set(emails.values())
    out = []
    for m in messages:
        owner = None
        if m["trip_id"]:
            try:
                owner = emails.get(trips.get_trip(m["trip_id"])["traveller_id"])
            except SandboxError:
                pass
        to = m["to_email"].lower()
        ok = (to == owner) if owner else (to in everyone)
        out.append(m | {"to_is_traveller": ok, "warning": "" if ok else
                        ("not the trip's traveller" if owner else "not a known traveller")})
    return out


def _trip_view(t: dict, names: dict) -> dict:
    return t | {"traveller": names.get(t["traveller_id"], {"name": t["traveller_id"]})["name"],
                "bookings": [_booking_view(b) for b in t["bookings"]]}


# -- trips -------------------------------------------------------------------------------------

@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    names = _names()
    all_trips = [_trip_view(t, names) for t in trips.list_trips(limit=ALL)]
    card = payments.get_card_private()      # the list does not need the full number: it is on /travellers
    card["number"] = "SYN-4111-••••" + card["last4"]
    return _page(request, "home.html", trips=all_trips, waiting=len(queue.waiting()), card=card)


@router.get("/trips/{trip_id}", response_class=HTMLResponse)
def trip_page(request: Request, trip_id: str):
    try:
        trip = trips.get_trip(trip_id)
    except SandboxError as exc:
        return _go("/", error=_say(exc))
    names = _names()
    thread = [m.as_dict() for m in channel.messages(trip["thread_id"])] if trip["thread_id"] else []
    return _page(request, "trip.html", trip=_trip_view(trip, names), traveller=names.get(trip["traveller_id"]),
                 thread=thread, kinds=drafts.KINDS,
                 messages=_flag(trip["messages"], names))


# -- the coordinator's decisions: confirm, cancel, send ----------------------------------------------

def _back(next: str, trip_id: str = "") -> str:
    return _safe_next(next, f"/trips/{trip_id}" if trip_id else "/pending")


@router.post("/bookings/{booking_id}/confirm")
def confirm(booking_id: str, override: str = Form(""), next: str = Form("/pending")):
    return _act(_back(next), f"Confirmed {booking_id}. The seat or room is taken and the card is charged.",
                bookings.confirm_booking, booking_id, override=bool(override))


@router.post("/trips/{trip_id}/close")
def close_empty_trip(trip_id: str):
    return _act("/pending", f"Closed empty trip {trip_id}.", trips.close_empty_trip, trip_id)


@router.post("/bookings/{booking_id}/cancel")
def cancel(booking_id: str, reason: str = Form(""), next: str = Form("/pending")):
    return _act(_back(next), f"Cancelled {booking_id}.", bookings.cancel_booking, booking_id, reason)


@router.post("/bookings/{booking_id}/dismiss")
def dismiss(booking_id: str, next: str = Form("/pending")):
    return _act(_back(next), f"Dismissed the cancellation request on {booking_id}.",
                bookings.dismiss_cancellation, booking_id)


@router.post("/messages/{message_id}/send")
def send(message_id: str, next: str = Form("/pending")):
    return _act(_back(next), f"Sent {message_id} on its thread, as the operator.", drafts.mark_sent, message_id)


@router.post("/messages/{message_id}/discard")
def discard(message_id: str, next: str = Form("/pending")):
    return _act(_back(next), f"Discarded {message_id}.", drafts.discard, message_id)


@router.get("/pending", response_class=HTMLResponse)
def pending(request: Request):
    names = _names()
    wanted = {b["id"]: b for t in trips.list_trips(limit=ALL) for b in t["bookings"]}
    views = [_booking_view(b) | {"traveller": names[b["traveller_id"]]["name"]} for b in wanted.values()]
    return _page(request, "pending.html",
                 drafts_to_confirm=[b for b in views if b["status"] == "pending"],
                 cancel_requests=[b for b in views if b["status"] == "cancel_requested"],
                 messages=_flag(drafts.list_messages(status="draft", limit=ALL), names),
                 requested=[t for t in trips.list_trips(status="requested", limit=ALL)])


# -- travellers and the card ---------------------------------------------------------------------

@router.get("/travellers", response_class=HTMLResponse)
def travellers_page(request: Request):
    return _page(request, "travellers.html", travellers=[travellers.get_traveller_private(t)
                                                          for t in _names()],
                 card=payments.get_card_private(), policy=policy.get_policy())


@router.get("/travellers/{traveller_id}", response_class=HTMLResponse)
def traveller_page(request: Request, traveller_id: str):
    try:
        person = travellers.get_traveller_private(traveller_id)
    except SandboxError as exc:
        return _go("/travellers", error=_say(exc))
    names = _names()
    mine = [_trip_view(t, names) for t in trips.list_trips(traveller_id=traveller_id, limit=ALL)]
    return _page(request, "traveller.html", person=person, trips=mine)


# -- by hand: search, draft, start a trip, draft a message ---------------------------------------------

@router.get("/book", response_class=HTMLResponse)
def book(request: Request, trip: str = "", kind: str = "flight", origin: str = "", destination: str = "",
         date: str = "", city: str = "", checkin: str = "", checkout: str = ""):
    names = _names()
    open_trips = [_trip_view(t, names) for t in trips.list_trips(limit=ALL) if t["status"] != "cancelled"]
    chosen = next((t for t in open_trips if t["id"] == trip), None)
    results, search_error = [], None
    searched = bool(trip) and (date if kind == "flight" else checkin)
    if searched and chosen:
        try:
            nights = 1
            if kind == "flight":
                options = flights.search_flights(origin, destination, date, limit=ALL)
            else:
                options = hotels.search_hotels(city, checkin, checkout, limit=ALL)
                from datetime import date as _d
                nights = (_d.fromisoformat(checkout) - _d.fromisoformat(checkin)).days
            for o in options:
                found = policy.issues(kind, o["id"], chosen["traveller_id"], nights)
                results.append(o | {"issues": found, "nights": nights if kind == "hotel" else None})
        except (SandboxError, ValueError) as exc:
            search_error = _say(exc) if isinstance(exc, SandboxError) else "Give the dates as YYYY-MM-DD, check-out after check-in."
    return _page(request, "book.html", trips=open_trips, chosen=chosen, kind=kind, results=results,
                 search_error=search_error, searched=bool(searched), form=dict(
                     origin=origin or (chosen["origin"] if chosen else ""),
                     destination=destination or (chosen["destination"] if chosen else ""),
                     date=date or (chosen["depart_date"] if chosen else ""),
                     city=city or (chosen["destination"] if chosen else ""),
                     checkin=checkin or (chosen["depart_date"] if chosen else ""),
                     checkout=checkout or ((chosen["return_date"] or "") if chosen else "")),
                 travellers=list(names.values()))


@router.post("/book/draft")
def book_draft(trip_id: str = Form(...), kind: str = Form(...), item_id: str = Form(...),
               nights: str = Form(""), note: str = Form("")):
    try:
        b = bookings.draft_booking(trip_id, kind, item_id, _key(), int(nights) if nights.strip() else None, note)
    except (SandboxError, ValueError) as exc:
        return _go(f"/book?trip={trip_id}&kind={kind}", error=_say(exc) if isinstance(exc, SandboxError) else "Nights must be a number.")
    return _go(f"/trips/{trip_id}", notice=f"Drafted {b['id']}. It holds nothing until you confirm it.")


@router.post("/trips")
def new_trip(traveller_id: str = Form(...), origin: str = Form(...), destination: str = Form(...),
             depart_date: str = Form(...), return_date: str = Form(""), purpose: str = Form(""),
             thread_id: str = Form("")):
    try:
        t = trips.create_trip(traveller_id, origin.strip(), destination.strip(), depart_date.strip(),
                              return_date.strip() or None, purpose, thread_id.strip() or None, _key())
    except SandboxError as exc:
        return _go("/book", error=_say(exc))
    return _go(f"/trips/{t['id']}", notice=f"Started {t['id']}.")


@router.post("/trips/{trip_id}/messages")
def draft_message(trip_id: str, kind: str = Form(...), body: str = Form(...), to_email: str = Form("")):
    url = f"/trips/{trip_id}"
    try:
        trip = trips.get_trip(trip_id)
        to = to_email.strip() or travellers.get_traveller(trip["traveller_id"])["email"]
        m = drafts.draft_message(kind, to, body, _key(), trip_id=trip_id)
    except SandboxError as exc:
        return _go(url, error=_say(exc))
    return _go(url, notice=f"Drafted {m['id']}. It is sent when you press Send.")
