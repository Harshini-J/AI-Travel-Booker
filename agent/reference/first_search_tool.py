"""First-draft model-facing tool definitions; the registry executes them."""
from copy import deepcopy

SEARCH_FLIGHTS = {
    "name": "search_flights",
    "description": (
        "Find scheduled flights with seats available for an origin airport, "
        "destination airport and departure date (YYYY-MM-DD). Returns up to "
        "10 flight records, cheapest first, or an empty list when none match. "
        "This only searches: it does not reserve seats or charge money."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "origin": {"type": "string", "description": "Origin airport code, such as JFK."},
            "destination": {"type": "string", "description": "Destination airport code, such as ORD."},
            "date": {"type": "string", "description": "Departure date in YYYY-MM-DD format."},
        },
        "required": ["origin", "destination", "date"],
        "additionalProperties": False,
    },
}

def definitions() -> list[dict]:
    """Return fresh definitions in fixed name order."""
    return deepcopy(sorted([SEARCH_FLIGHTS], key=lambda tool: tool["name"]))
