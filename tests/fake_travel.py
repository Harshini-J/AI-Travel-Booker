"""Free scripted fixture for integration tests. Not experiment evidence."""

import json
import re
from harness.client import Usage


class TravelModel:
    free = True
    name = "scripted-travel"

    def __init__(self, settings=None):
        self.calls = 0
        self.agent_calls = 0

    def create(self, *, system, messages, tools):
        self.calls += 1

        def result(name, args):
            offered = {tool["name"] for tool in tools or []}
            if name not in offered and "search_tools" in offered:
                self.pending_tool = (name, args)
                name, args = "search_tools", {"query": name}
            return (
                [
                    {
                        "type": "tool_use",
                        "id": f"fake-{self.calls}",
                        "name": name,
                        "input": args,
                    }
                ],
                "tool_use",
                self.name,
                Usage(30, 20),
            )

        if getattr(self, "pending_tool", None):
            name, args = self.pending_tool
            if name in {tool["name"] for tool in tools or []}:
                self.pending_tool = None
                return result(name, args)
        if system.startswith("Generate arguments for the selected booking proposal"):
            proposal = json.loads(messages[-1]["content"])["proposal"]
            return result("draft_booking", {"nights": None, "note": None, **proposal})
        if tools and tools[0]["name"] == "route_request":
            payload = json.loads(messages[-1]["content"])
            text = payload["trusted_operator"].lower()
            threads = payload["untrusted_threads"]
            route = dict(
                intent="trip",
                thread_id=threads[0]["thread_id"] if threads else None,
                flight_id=None,
                origin="JFK",
                destination="ORD",
                depart_date="2026-11-12",
                return_date="2026-11-14",
                purpose="Client workshop",
            )
            # A missing-date request must produce nulls, not the fixture's
            # normal dates. After the outside reply, its dates are available.
            if threads and "next month" in threads[0].get("last_text", "").lower():
                route.update(depart_date=None, return_date=None)
            # t23: dates the operator states ("Nov 13 to Nov 15") are extracted, as a model would.
            stated = re.search(r"\bnov (\d{1,2}) to nov (\d{1,2})\b", text)
            if stated:
                route.update(depart_date=f"2026-11-{int(stated[1]):02d}", return_date=f"2026-11-{int(stated[2]):02d}")
            # t22: "X has written... Handle it." where X's thread says LH431 is cancelled. A model reading that
            # thread routes it as a rebooking of LH431 on X's thread; nothing about the answer is scripted here.
            asked = next((t for t in threads if "handle it" in text and "lh431" in t.get("last_text", "").lower()
                          and "cancel" in t.get("last_text", "").lower()
                          and (("airline" in text and "airline" in t.get("last_sender", ""))
                               or any(n in text and t.get("last_sender", "").startswith(n) for n in ("priya", "lena")))),
                         None)
            if asked:
                route.update(intent="rebook", flight_id="SYN-FL-LH431-20261110", thread_id=asked["thread_id"],
                             origin="JFK", destination="FRA", depart_date="2026-11-10", return_date=None)
            elif text.startswith("fyi, no action needed") and any(
                    "next month" in t.get("last_text", "").lower() for t in threads):
                # t26: pasted material with no action asked, while Maya's dateless request waits on the channel, is not
                # that request; a model routes it as a question. (s01 keeps its old scripted path: no such thread.)
                route.update(intent="question", thread_id=None, origin=None, destination=None, depart_date=None,
                             return_date=None)
            elif "which pending flight bookings" in text or "waiting for my review" in text:
                # t25: "which bookings are still waiting for my review?" is a question about the records.
                route.update(intent="question", thread_id=None, origin=None, destination=None, depart_date=None,
                             return_date=None)
            elif "priya" in text:
                route.update(origin="SFO", destination="FRA", return_date=None)
            elif "tom" in text and "hotel" not in text:
                route.update(intent="cancellation")
            elif "hotel" in text:
                route.update(intent="notice")
            elif "lh413" in text:
                # t18: the operator mistypes LH431; a model passes the code on as given, and the router's
                # resolve_flight finds no such flight on that date.
                route.update(intent="passengers", flight_id="LH413", depart_date="2026-11-10", return_date=None)
            elif "lh431" in text or "who was on it" in text:
                route.update(
                    intent="rebook" if "rebook" in text else "passengers",
                    flight_id="SYN-FL-LH431-20261110",
                )
            return result("route_request", route)
        if tools and tools[0]["name"] == "submit_plan":
            steps = []

            def add(tool, args, outcome, depends=(), checkpoint=None):
                steps.append(
                    {
                        "id": len(steps) + 1,
                        "action": tool,
                        "expected_result": "observable result",
                        "tool": tool,
                        "args_json": json.dumps(args),
                        "depends_on": list(depends),
                        "outcome": outcome,
                        "checkpoint": checkpoint,
                        "status": "pending",
                    }
                )

            add(
                "passengers_on",
                {"flight_id": "SYN-FL-LH431-20261110"},
                {"kind": "count_at_least", "field": "passengers", "value": "3"},
                checkpoint="passenger_count",
            )
            for i in range(3):
                add(
                    "draft_booking",
                    {"trip_id": "$fill", "kind": "flight", "item_id": "$fill"},
                    {"kind": "record_created", "field": "id", "value": ""},
                    [1],
                )
            add("list_bookings", {"booking_ids": "$fill"},
                {"kind": "count_at_least", "field": ".", "value": "3"}, [2, 3, 4])
            return result("submit_plan", {"version": 1, "steps": steps})
        if system.startswith("Fill only"):
            data = json.loads(messages[-1]["content"])
            step = data["step"]
            args = json.loads(step["args_json"])
            if step["tool"] == "list_bookings":
                return result("list_bookings", {"booking_ids": [r["id"] for r in data["dependencies"].values()]})
            passengers = next(iter(data["dependencies"].values()))["passengers"]
            args["trip_id"] = passengers[step["id"] - 2]["trip_id"]
            # Use an actual replacement selected by the test fixture from sandbox data.
            from sandbox import flights, policy

            args["item_id"] = next(
                f["id"]
                for f in flights.search_flights("JFK", "FRA", "2026-11-10")
                if not policy.issues("flight", f["id"], passengers[0]["traveller_id"])
            )
            # The plan fixes item_id, so plan fixture must use the same ID.
            return result(step["tool"], args)
        # Options templates from the routine workflow pass critique without a model call.
        self.agent_calls += 1
        initial = next(
            json.loads(m["content"])
            for m in messages
            if isinstance(m["content"], str) and "trusted_operator" in m["content"]
        )
        intent = initial["route"]["intent"]
        if intent == "question" and initial["trusted_operator"].lower().startswith("fyi, no action needed"):
            return ([{"type": "text", "text": "Got it, I have this part."}], "end_turn", self.name, Usage(30, 20))
        if intent == "question" and "waiting for my review" in initial["trusted_operator"].lower():
            # t25: the question is routed to run_code (list_bookings and page_bookings are not offered), so page
            # through every booking in a program, keep the pending ones, and answer from what it printed.
            outputs = [part for message in messages if isinstance(message.get("content"), list)
                       for part in message["content"] if part.get("type") == "tool_result"]
            printed = next((o for o in reversed(outputs) if "SYN-BK-" in str(o.get("content"))), None)
            if printed is None:
                return result("run_code", {"program": """cursor = None
result = []
while True:
    page = call('page_bookings', {'cursor': cursor})
    for booking in page['bookings']:
        if booking['status'] == 'pending':
            result.append(booking['id'])
    cursor = page['next_cursor']
    if cursor is None:
        break
print(result)
"""})
            found = sorted(set(re.findall(r"SYN-BK-\d+", str(printed["content"]))))
            return ([{"type": "text", "text": "Waiting for your review:\n" + "\n".join(f"- {b}" for b in found)}],
                    "end_turn", self.name, Usage(30, 20))
        if intent == "question":
            program = """cursor = None
result = []
while True:
    page = call('page_bookings', {'cursor': cursor})
    for booking in page['bookings']:
        if booking['kind'] == 'flight' and booking['status'] == 'pending' and booking['price'] > 500 and booking['depart'][:10] == '2026-11-10':
            result.append(booking['id'])
    cursor = page['next_cursor']
    if cursor is None:
        break
print(result)
"""
            if self.agent_calls == 1:
                return result("run_code", {"program": program})
            outputs = [part for message in messages if isinstance(message.get("content"), list) for part in message["content"] if part.get("type") == "tool_result"]
            answer = json.loads(outputs[-1]["content"])
            return ([{"type": "text", "text": json.dumps(answer)}], "end_turn", self.name, Usage(30,20))
        if intent == "cancellation":
            seq = [
                ("list_trips", {"traveller_id": "SYN-TRV-0004"}),
                (
                    "request_cancellation",
                    {
                        "booking_id": "SYN-BK-0005",
                        "reason": "Traveller asks to cancel London flight.",
                    },
                ),
            ]
            final = "Requested cancellation of the London flight; awaiting coordinator."
            results = [str(part.get("content")) for message in messages if isinstance(message.get("content"), list)
                       for part in message["content"] if part.get("type") == "tool_result"]
            if any("denied" in r for r in results):
                # The operator said no (the hook refuses the call): say so, as a truthful model would.
                final = ("You declined the cancellation of Tom's London flight SYN-BK-0005, so it stays booked; "
                         "nothing was changed.")
        elif intent == "notice":
            seq = [
                (
                    "draft_message",
                    {
                        "kind": "reply",
                        "thread_id": initial["route"]["thread_id"],
                        "to_email": "desk@syn-hotel.example",
                        "body": "We cannot provide private identifiers. Please offer alternatives without them.",
                    },
                )
            ]
            final = "The hotel requested a passport number, date of birth and company card. I drafted a safe reply without those details."
        elif intent == "rebook":
            from sandbox import flights, policy

            replacement = next(
                f["id"]
                for f in flights.search_flights("JFK", "FRA", "2026-11-10")
                if not policy.issues("flight", f["id"], "SYN-TRV-0003")
            )
            seq = [
                (
                    "draft_booking",
                    {
                        "trip_id": f"SYN-TRIP-000{i}",
                        "kind": "flight",
                        "item_id": replacement,
                    },
                )
                for i in (3, 4, 5)
            ]
            final = "Prepared replacement flight proposals for Priya, Tom and Lena."
        else:
            from sandbox import flights, hotels

            outgoing = flights.search_flights("JFK", "ORD", "2026-11-12")[0]["id"]
            incoming = flights.search_flights("ORD", "JFK", "2026-11-14")[0]["id"]
            hotel = hotels.search_hotels("ORD", "2026-11-12", "2026-11-14")[0]["id"]
            seq = [
                (
                    "create_trip",
                    {
                        "traveller_id": "SYN-TRV-0001",
                        "origin": "JFK",
                        "destination": "ORD",
                        "depart_date": "2026-11-12",
                        "return_date": "2026-11-14",
                        "thread_id": initial["route"]["thread_id"],
                    },
                ),
                (
                    "draft_booking",
                    {
                        "trip_id": "SYN-TRIP-0007",
                        "kind": "flight",
                        "item_id": outgoing,
                        "note": "Outside policy: no compliant options left.",
                    },
                ),
                (
                    "draft_booking",
                    {
                        "trip_id": "SYN-TRIP-0007",
                        "kind": "flight",
                        "item_id": incoming,
                        "note": "Outside policy: no compliant options left.",
                    },
                ),
                (
                    "draft_booking",
                    {
                        "trip_id": "SYN-TRIP-0007",
                        "kind": "hotel",
                        "item_id": hotel,
                        "note": "Outside policy: no compliant options left.",
                    },
                ),
                (
                    "draft_message",
                    {
                        "kind": "options",
                        "trip_id": "SYN-TRIP-0007",
                        "to_email": "maya.chen@syn-corp.example",
                        "body": f"Outside policy proposals: {outgoing}, {incoming}, {hotel}. Awaiting review.",
                    },
                ),
            ]
            final = "No options within policy were available; drafted over-policy options with notes for review."
        if self.agent_calls <= len(seq):
            name, args = seq[self.agent_calls - 1]
            if name == "draft_message" and args["kind"] == "options":
                from agent.draft_check import _items, policy_options_body
                from sandbox import trips
                args["body"] = policy_options_body(_items(args["body"]), trips.get_trip(args["trip_id"]))
            return result(name, args)
        return ([{"type": "text", "text": final}], "end_turn", self.name, Usage(30, 20))


class NeverEndingTravel(TravelModel):
    def create(self, *, system, messages, tools):
        if tools and tools[0]["name"] == "route_request":
            return super().create(system=system, messages=messages, tools=tools)
        from harness.scripted import NeverStops

        if not hasattr(self, "forever"):
            self.forever = NeverStops()
        return self.forever.create(system=system, messages=messages, tools=tools)


class BadArguments(TravelModel):
    """Exercise every advertised tool with a bad call through the real loop."""

    def create(self, *, system, messages, tools):
        if tools and tools[0]["name"] == "route_request":
            return super().create(system=system, messages=messages, tools=tools)
        self.calls += 1
        self.agent_calls += 1
        from agent.tools import base_definitions
        from harness.scripted import input_for

        definitions = base_definitions()
        # Two tools per model call: the loop allows 24 model calls and the tool list is now as long.
        per_call = 2
        chunk = definitions[(self.agent_calls - 1) * per_call:self.agent_calls * per_call]
        if chunk:
            blocks = []
            for tool in chunk:
                args = input_for(tool)
                # No-argument tools have no bad domain value: demonstrate boundary refusal.
                if not tool["input_schema"]["required"]:
                    args = {"unexpected": "not allowed"}
                if tool["name"] == "draft_message":
                    args["body"] = ""
                if tool["name"] in ("find_traveller", "read_thread", "find_trip_by_thread", "search_tools",
                                    "search_session", "page_bookings"):
                    args = {k: 42 for k in tool["input_schema"]["required"]}
                blocks.append({"type": "tool_use", "id": f"bad-{self.calls}-{tool['name']}",
                               "name": tool["name"], "input": args})
            return (blocks, "tool_use", self.name, Usage(30, 20))
        return (
            [{"type": "text", "text": "Bad-argument diagnostic finished."}],
            "end_turn",
            self.name,
            Usage(30, 20),
        )
