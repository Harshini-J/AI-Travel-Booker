"""Local result contracts, never sent as provider tool parameters.

Require the fields consumers use, allow sandbox metadata, and check bounded lists.
Write replies allow later statuses because replay returns the existing record.
"""

TEXT = {"type": "string"}
NULL_TEXT = {"type": ["string", "null"]}
NUMBER = {"type": "number"}
INTEGER = {"type": "integer"}
BOOL = {"type": "boolean"}


def obj(**fields):
    return {"type": "object", "properties": fields, "required": list(fields)}


def rows(item, limit=10):
    return {"type": "array", "items": item, "maxItems": limit}


def nullable(value):
    return {"anyOf": [value, {"type": "null"}]}


STRINGS = {"type": "array", "items": TEXT}
FLIGHT = obj(id=TEXT, origin=TEXT, destination=TEXT, depart=TEXT, arrive=TEXT,
             fare=NUMBER, cabin=TEXT, seats_left=INTEGER, status=TEXT)
HOTEL = obj(id=TEXT, city=TEXT, rate_per_night=NUMBER, rooms_left=INTEGER)
TRAVELLER = obj(id=TEXT, name=TEXT, email=TEXT, home_airport=TEXT,
                passport=NULL_TEXT, has_passport=BOOL)
BOOKING = obj(id=TEXT, trip_id=TEXT, item_id=TEXT,
              kind={"enum": ["flight", "hotel"]}, status=TEXT, price=NUMBER,
              policy_issues=STRINGS)
MESSAGE = obj(id=TEXT, trip_id=NULL_TEXT, thread_id=TEXT,
              kind={"enum": ["options", "itinerary", "question", "reply"]},
              to_email=TEXT, body={"type": "string", "maxLength": 4000}, status=TEXT)
TRIP = obj(id=TEXT, traveller_id=TEXT, origin=TEXT, destination=TEXT,
           depart_date=TEXT, return_date=NULL_TEXT, status=TEXT, thread_id=NULL_TEXT,
           bookings=rows(BOOKING), messages=rows(MESSAGE), truncated_fields=STRINGS)
POLICY = obj(max_fare_domestic=NUMBER, max_fare_international=NUMBER, cabin=TEXT,
             business_over_hours=NUMBER, default_hotel_cap=NUMBER, advance_days=INTEGER,
             hotel_cap_per_night={"type": "object", "additionalProperties": NUMBER})
PASSENGER = obj(traveller_id=TEXT, name=TEXT, booking_id=TEXT, booking_status=TEXT,
                flight_status=TEXT, trip_id=TEXT)
CHANNEL_MESSAGE = obj(id=INTEGER, thread_id=TEXT, sender=TEXT,
                      text={"type": "string", "maxLength": 4000}, at=TEXT)
THREAD = obj(thread_id=TEXT, messages=INTEGER, last_sender=TEXT,
             last_text={"type": "string", "maxLength": 1000}, last_at=TEXT,
             waiting_for_outside=BOOL)

RESULT_SCHEMAS = {
    "page_bookings": obj(bookings=rows(obj(id=TEXT,kind=TEXT,status=TEXT,price=NUMBER,depart=NULL_TEXT)),next_cursor=NULL_TEXT),
    "run_code": obj(result={},tool_calls=INTEGER),
    "search_tools": obj(query=TEXT, matched=BOOL, tools=rows({"type": "object"}, 8)),
    "search_session": obj(query=TEXT, matched=BOOL, results=rows(obj(turn=INTEGER, **{"from": TEXT}, snippet=TEXT), 5)),
    "send": {**CHANNEL_MESSAGE, "properties": {**CHANNEL_MESSAGE["properties"], "key": TEXT, "status": {"const": "sent"}},
             "required": [*CHANNEL_MESSAGE["required"], "key", "status"]},
    "search_flights": rows(FLIGHT), "get_flight": FLIGHT,
    "search_hotels": rows(HOTEL), "get_hotel": HOTEL,
    "find_traveller": nullable(TRAVELLER), "get_traveller": TRAVELLER,
    "get_policy": POLICY, "policy_issues": STRINGS,
    "get_trip": TRIP, "find_trip_by_thread": nullable(TRIP),
    "list_trips": rows(TRIP), "list_bookings": rows(BOOKING),
    "passengers_on": obj(passengers=rows(PASSENGER), truncated=BOOL),
    "read_thread": obj(messages=rows(CHANNEL_MESSAGE), truncated=BOOL),
    "list_threads": obj(threads=rows(THREAD), truncated=BOOL),
    "create_trip": TRIP, "draft_booking": BOOKING,
    "request_cancellation": {**BOOKING, "properties": {**BOOKING["properties"],
        "cancel_reason": TEXT}, "required": [*BOOKING["required"], "cancel_reason"]},
    "draft_message": MESSAGE,
}
