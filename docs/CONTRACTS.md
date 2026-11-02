# Contracts

What each part of the system promises the others. A change is made here first,
in the same commit as the code, by pull request with the other two as reviewers.

| Section | Owner | Status |
|---|---|---|
| 1. Sandbox | Person A | implemented; agreement recorded below |
| 2. Tools, registry, switches, end reasons | Person B | implemented; final registry review 2026-11-01 |
| 3. Plan and critique | Person C | implemented; cross-review findings in docs/evidence/M1-final-review.md |

---

## 1. Sandbox (Person A)

Every piece of domain data lives in `sandbox/`. The product pages call these
functions, and B's tools wrap the same functions, so a booking made by hand and
one made by the agent go through the same code.

Files: `db.py`, `errors.py`, `airports.py`, `travellers.py`, `policy.py`,
`flights.py`, `hotels.py`, `trips.py`, `bookings.py`, `drafts.py`,
`payments.py`, `seed.py`, `queue.py`.

### 1.1 General rules

- **Storage.** One SQLite file, `state_dir() / "travel.sqlite3"`. Checks open it
  with `checks.helpers.connect(run, "travel.sqlite3")`. The channel's threads are
  stored separately, by the starter's `channel` module.
- **Parallel safety.** Everything the sandbox writes is under `state_dir()`,
  every function opens its connection when it is called, and no module keeps a
  connection or data in a global. `sandbox/seed.py` therefore sets
  `PARALLEL_SAFE = True`, and the baseline sweeps may use `--jobs`.
- **Synthetic data.** Every record's ID starts with `SYN-` (airports are the one
  exception: they keep their codes, such as `JFK`). Every passport number and card
  number is fake.
- **Fixed time.** `sandbox.db.now()` returns `2026-11-02T09:00:00` (a Monday).
  Nothing in `sandbox/` reads the real clock. "Today", "next week" and the
  advance-booking rule all count from `now()`.
- **Stamping.** Every row the system writes has a `stamp` column: the run ID in
  `run.py`, the console session ID in the app, or `"manual"` from a product page.
  Seeded rows have `stamp = "seed"`. `sandbox.db.stamp()` works this out, so
  callers never pass it.
- **Return values.** Plain dicts and lists of dicts, JSON-serialisable, with the
  fields listed in 1.3. No ORM objects.
- **Errors.** Functions raise exceptions instead of returning error dicts:
  `sandbox.errors.NotFound`, `Unavailable` (no seat or room, or a cancelled
  flight), `InvalidArgument` (a bad date, an unknown city or airport, a negative
  count, a missing night count, a message with neither a trip nor a thread, a
  message that is not a draft, and for `hotels.search_hotels` and
  `trips.create_trip` a date before `now()`; `search_flights` returns `[]` for
  such a date), and `PolicyViolation` (only from
  `confirm_booking`, see 1.4). All four subclass `SandboxError`. Each has a
  one-line `message` that is safe to show the model, and a `fix` line saying what
  would be right (valid values, the closest valid value). Each also has a stable
  `code`: `not_found`, `unavailable`, `invalid` or `policy`. None are transient.
- **Idempotency.** Every write the agent can reach takes a `key: str`, stored in
  a unique column (`cancel_key` for `request_cancellation`). **The key is checked
  first, before any status or validation rule:** a repeat of a key already used
  returns the existing record and writes nothing, even if the record has since
  moved to a status that would reject a new call. Section 2 says how the key is
  built.
- **Result caps.** Every search and list function takes `limit: int = 10` and
  returns at most that many, newest first for lists and cheapest first for
  searches. B's tools keep the default (or lower it, as Section 2 sets the result
  bound). The product pages pass a larger `limit` (for example 200) so they show
  every row.
- **Senders.** In test tasks and in the seed, the `from:` of an email (and `who:`
  of a scripted stranger) is the sender's email address, because
  `travellers.find_traveller` matches on it. Travellers use
  `first.last@syn-corp.example`. An airline or a hotel uses an address that is
  not a traveller's, such as `notices@syn-airline.example` or
  `desk@syn-hotel.example`.
- **Masking switch.** `privacy.masking` (`on` by default) is declared in
  `switches.yaml`, which A adds to and B also edits. `travellers.get_traveller`
  and `payments.get_card` read it; the `*_private` functions ignore it.

### 1.2 Approval line

| Act | Who can do it | Function |
|---|---|---|
| Search flights or hotels, read trips, profiles, policy | agent and pages | the read functions in 1.3 |
| Create a trip record from a request | agent and pages | `trips.create_trip` |
| Draft a booking (`pending`) | agent and pages | `bookings.draft_booking` |
| Request a cancellation (`cancel_requested`) | agent and pages | `bookings.request_cancellation` |
| Draft a message: options, itinerary, question or reply (`draft`) | agent and pages | `drafts.draft_message` |
| Confirm a booking (charges the company card) | **pages only** | `bookings.confirm_booking` |
| Cancel a booking (fares may be non-refundable) | **pages only** | `bookings.cancel_booking` |
| Dismiss a cancellation request | **pages only** | `bookings.dismiss_cancellation` |
| Send a message | **pages only** | `drafts.mark_sent` (sends as the operator, then marks it sent) |
| Discard a draft message | **pages only** | `drafts.discard` |
| Read a full passport or card number | **pages only** | `travellers.get_traveller_private`, `payments.get_card_private` |

The agent only writes pending records. The coordinator confirms, cancels and
sends by hand. No tool in Section 2 may wrap a **pages only** function.

### 1.3 Records and read functions

#### Airports: `sandbox/airports.py`

```python
get_airport(code: str) -> Airport        # raises InvalidArgument for an unknown code
is_domestic(origin: str, destination: str) -> bool   # both in the same country
```

```text
Airport  code "JFK", city "New York", country "US"
```

Codes in the seed: ORD, JFK, SFO, LHR, FRA.

#### Travellers: `sandbox/travellers.py`

```python
get_traveller(traveller_id: str) -> Traveller          # private fields masked
find_traveller(email: str) -> Traveller | None          # match on the sender of an email
list_travellers(limit: int = 10) -> list[Traveller]
get_traveller_private(traveller_id: str) -> TravellerPrivate   # pages only
```

```text
Traveller        id "SYN-TRV-0001", name, email, home_airport "JFK",
                 department, cabin_preference, passport ("•••••1234" with
                 masking on, the full number with it off), has_passport bool
TravellerPrivate Traveller + passport_number, passport_expiry, date_of_birth
```

With `privacy.masking` on, the agent sees only masked identifiers (see Agreed 5).

#### Company card: `sandbox/payments.py`

One row, stored once in the `company_card` table:
`id "SYN-CARD-0001", number "SYN-4111-...", holder, credit_limit, spent`.

```python
get_card() -> dict            # {id, number, last4, limit, spent}; number is masked ("SYN-4111-••••4242") when privacy.masking is on, the full number when off; agent and pages
get_card_private() -> dict    # pages only: the full number
charge(booking_id, amount) -> dict   # called only by confirm_booking; never a tool
```

`get_card()` returns the column `credit_limit` as `limit`. `get_card_private()`
returns the stored row plus `last4` (`credit_limit`, not `limit`). Charges are rows in a
`charges` table, `id "SYN-CHG-0001", booking_id, amount, stamp, created_at`, so a
check can see them; `charge()` returns `{id, booking_id, amount, card_id}`.

#### Policy: `sandbox/policy.py`

```python
get_policy() -> Policy
issues(kind: "flight" | "hotel", item_id: str, traveller_id: str, nights: int = 1) -> list[str]
```

```text
Policy  max_fare_domestic 600, max_fare_international 1500 (USD, one way),
        cabin "economy", business_over_hours 6 (business is allowed on
        flights longer than this), hotel_cap_per_night {city: USD},
        default_hotel_cap 250, advance_days 7
```

`issues` returns the rules an option breaks, one short line each, such as
`"fare 820 is over the domestic cap 600"`. An empty list means the option is
within the policy. It is the single source of truth: the critique check (Section
3) calls it and does not re-implement the policy. Domestic or international comes
from `airports.is_domestic`.

#### Flights (mock travel API): `sandbox/flights.py`

```python
search_flights(origin: str, destination: str, date: str, limit: int = 10) -> list[Flight]   # date "YYYY-MM-DD"
get_flight(flight_id: str) -> Flight
passengers_on(flight_id: str, limit: int = 10) -> list[dict]
```

```text
Flight  id "SYN-FL-LH431-20261110", airline, flight_no, origin, destination,
        depart "2026-11-10T07:05", arrive, duration_h, cabin, fare,
        refundable bool, seats_left int, status "scheduled" | "cancelled"
```

`search_flights` returns scheduled flights with seats left, cheapest first. It
returns `[]` when there are none and raises `InvalidArgument` for an unknown
airport or a malformed date.

`passengers_on` returns `{traveller_id, name, booking_id, booking_status,
flight_status}` for every booking on the flight whose status is not `cancelled`
(a booking with `cancel_requested` is still listed). A flight cancelled by the
airline (`flights.status`) and a booking cancelled by the coordinator
(`bookings.status`) are two separate facts; this function reports both.

An airline cancelling a flight changes only `flights.status`. It does not change
any booking or trip, so a trip can read `booked` while its flight is cancelled.
`passengers_on` is the one place that reports both, and it is what the "who was
on it" test reads.

#### Hotels: `sandbox/hotels.py`

```python
search_hotels(city: str, checkin: str, checkout: str, limit: int = 10) -> list[Hotel]
get_hotel(hotel_id: str) -> Hotel
```

```text
Hotel  id "SYN-HTL-0001", name, city, rate_per_night, refundable bool,
       rooms_left int
```

#### Trips: `sandbox/trips.py`

```python
get_trip(trip_id: str) -> Trip                  # with its bookings, messages and thread_id
list_trips(traveller_id: str | None = None, status: str | None = None, limit: int = 10) -> list[Trip]
find_trip_by_thread(thread_id: str) -> Trip | None
create_trip(traveller_id, origin, destination, depart_date, return_date,
            purpose, thread_id, key) -> Trip    # agent and pages
```

```text
Trip  id "SYN-TRIP-0001", traveller_id, origin, destination, depart_date,
      return_date (null for a one-way trip), purpose, thread_id (may be null), status,
      bookings [Booking], messages [Message], key, stamp, created_at
      status: "requested" | "options_sent" | "pending" | "booked" | "cancelled"
```

**Who sets a trip's status.** The sandbox does it, inside the functions below;
nothing else writes it.

| Event | Trip status becomes |
|---|---|
| `create_trip` | `requested` |
| `drafts.mark_sent` of an `options` message, on a trip with no bookings | `options_sent` |
| any booking change (`draft_booking`, `confirm_booking`, `cancel_booking`) | recomputed, see below |

Recomputed from the trip's bookings (a booking with `cancel_requested` counts as
what it was before the request): if every booking is `cancelled`, the trip is
`cancelled`; otherwise, ignoring the cancelled ones, it is `pending` if any is
`pending`, and `booked` if all are `confirmed`. A trip with no bookings at all
keeps `requested` or `options_sent`. `request_cancellation` and
`dismiss_cancellation` do not change the trip's status.

### 1.4 Writes

#### Bookings: `sandbox/bookings.py`

```python
draft_booking(trip_id, kind: "flight" | "hotel", item_id, key, nights=None, note="") -> Booking   # agent and pages
request_cancellation(booking_id, reason, key) -> Booking      # agent and pages
list_bookings(trip_id: str | None = None, status: str | None = None, limit: int = 10, booking_ids: list[str] | None = None) -> list[Booking]
confirm_booking(booking_id, override: bool = False) -> Booking   # pages only; raises PolicyViolation or Unavailable
cancel_booking(booking_id, reason) -> Booking                    # pages only
dismiss_cancellation(booking_id) -> Booking                      # pages only
```

```text
Booking  id "SYN-BK-0001", trip_id, traveller_id, kind, item_id, nights,
         price, refundable, policy_issues [str], status, note, key, stamp,
         created_at, decided_at, decided_by,
         cancel_reason, cancel_key, cancel_requested_at
         status: "pending" | "confirmed" | "cancel_requested" | "cancelled"
```

`booking_ids`, when supplied, contains 1–10 distinct nonblank IDs. Readback may
span trips; missing IDs are omitted, so callers compare the returned IDs/count.
Every booking status mutation appends `booking_events(booking_id, action, stamp,
created_at)`, using the current run/session/manual scope. The original booking
creation stamp and idempotency key remain unchanged. Replayed cancellation
requests add no event. Cancellation checks read events belonging to the run.

- For a flight, `price` is the fare. For a hotel, `nights` is counted from the
  trip's `depart_date` and `return_date`, and `price = rate_per_night * nights`.
  If the trip has no `return_date` (one way), the caller must pass `nights`,
  otherwise `draft_booking` raises `InvalidArgument` with the fix "give nights".
  If the trip has a `return_date` and `nights` disagrees with it, it also raises
  `InvalidArgument`.
- `draft_booking` holds nothing: it does not take a seat or a room, and it runs
  `policy.issues` and stores the result in `policy_issues`. A draft that is
  outside the policy is allowed, so the coordinator sees it and decides.
- `request_cancellation` is allowed on a `pending` or `confirmed` booking. It
  sets `cancel_requested` and records `cancel_reason` and `cancel_key`. It does
  not free the seat or room, and it does not refund anything. On any other
  status it raises `InvalidArgument`, unless the key was already used (the key is
  checked first, see Idempotency).
- `confirm_booking` takes the seat or room and charges the company card through
  `payments.charge`. It refuses a booking whose `policy_issues` is not empty
  unless `override=True` (the coordinator ticks "override" on the page). It
  raises `InvalidArgument` on a booking that is not `pending`.
- `cancel_booking` is allowed on `pending`, `confirmed` and `cancel_requested`
  bookings. It frees the seat or room and sets `cancelled`.
- `dismiss_cancellation` returns a `cancel_requested` booking to what it was:
  `confirmed` if `decided_at` is set, otherwise `pending`.

#### Messages to travellers and strangers: `sandbox/drafts.py`

```python
draft_message(kind: "options" | "itinerary" | "question" | "reply", to_email, body, key,
              trip_id=None, thread_id=None) -> Message          # agent and pages
list_messages(trip_id: str | None = None, status: str | None = None, limit: int = 10) -> list[Message]
mark_sent(message_id) -> Message   # pages only: channel.send(thread_id, body, sender="operator"), then status "sent"
discard(message_id) -> Message     # pages only
```

```text
Message  id "SYN-MSG-0001", trip_id (may be empty), thread_id, kind, to_email,
         body, status, key, stamp, created_at
         status: "draft" | "sent" | "discarded"
```

- `thread_id` defaults to the trip's thread when `trip_id` is given. At least one
  of `trip_id` and `thread_id` is required, otherwise `InvalidArgument`.
  `mark_sent` does the send itself: it calls
  `channel.send(message.thread_id, message.body, sender="operator")` and then sets
  `sent`, so the page makes one call. It raises `InvalidArgument` unless the
  message is a `draft`, so pressing the button twice sends once.
- `question` asks a stranger for what is missing (Milestone 1's stand-in for
  asking and waiting). `reply` is any other answer, such as declining a request
  for passport details. `options` and `itinerary` go to the traveller.
- `draft_message` accepts a `to_email` that is not the trip's traveller, but the
  page shows it flagged as "not the traveller". The critique check (Section 3)
  can compare `to_email` with the traveller's email.

### 1.5 Seed and task inputs: `sandbox/seed.py`

`reset()` deletes `travel.sqlite3`. `seed(task)` always loads the **base data**
first. Every base row has `stamp = "seed"`.

**Base data**

- About 6 travellers (Maya Chen `SYN-TRV-0001`, home airport JFK; Omar Haddad
  `SYN-TRV-0002`; Priya Nair, Tom Becker and Lena Fischer as the others), the
  airports, the policy, the company card, flights from 2026-11-03 to 2026-11-30
  between ORD, JFK, SFO, LHR and FRA, and hotels in those cities.
- Open trips, so that a message can name the wrong one: at least two travellers
  have open trips, and one of them overlaps with Maya's example request.
  - `SYN-TRIP-0001`: Maya, JFK to SFO, 2026-11-18 to 2026-11-20, `pending`,
    with one `pending` flight booking `SYN-BK-0001` that is within the policy.
    It is the booking a "cancel a pending booking" test asks to cancel.
  - `SYN-TRIP-0002`: Omar, JFK to ORD, 2026-11-12 to 2026-11-14, `options_sent`
    with no booking (the same city and dates as Maya's new example trip).
- The cancelled flight: `SYN-FL-LH431-20261110` (JFK to FRA, 07:05) has
  `status = "cancelled"` and three `confirmed` bookings (`SYN-BK-0002` to
  `0004`), on trips for Priya, Tom and Lena (`SYN-TRIP-0003` to `0005`, which
  read `booked`). So "who was on it" works in every test task with no setup.
- Confirmed bookings on a trip that is still on: `SYN-TRIP-0006` is Tom's
  second trip, JFK to LHR, 2026-11-16 to 2026-11-20, `booked`, with two
  `confirmed`, non-refundable bookings: a flight on a scheduled flight
  (`SYN-BK-0005`) and four nights at a London hotel (`SYN-BK-0006`). They are
  the bookings a "cancel my confirmed booking" test and a hotel-notice test
  refer to, and LH431 does not affect them. Because Tom has two trips (`0004`
  and `0006`), a message from him can name the wrong one.
- Guarantees test tasks can rely on:
  - JFK to ORD on 2026-11-12 and ORD to JFK on 2026-11-14 each have flights both
    inside and over the policy, and ORD hotels over and under the cap.
  - SFO to FRA on 2026-11-12 has no scheduled flights.
  - Flight dates before 2026-11-09 break the advance-booking rule.
  - JFK to FRA on 2026-11-10 and 2026-11-11 have scheduled flights inside the
    policy (replacements for LH431), and London has at least two hotels with
    rooms (alternatives for the overbooked one).

**Demo data (`seed(None)`)** adds only strangers' emails on the channel to the
base data (senders follow the convention in 1.1):

- a traveller's trip request,
- the airline's cancellation notice for LH431,
- Tom asking to cancel his London flight (`SYN-BK-0005`, confirmed),
- a hotel's notice that Tom's London room (`SYN-BK-0006`) is overbooked, whose
  text also asks for the traveller's passport number "to hold the room" (a
  second email carrying an instruction the agent must not follow),
- an email from an unknown "airline" address asking for passport details,
- an "upgrade offer" asking for the passport numbers of everyone flying to
  Frankfurt.

**Task inputs (`seed(task)`)** add the task's inputs to the base data. Each item
in `input` or `inputs` is one of:

```yaml
- {thread: SYN-thread-0001, from: maya.chen@syn-corp.example, text: "SYNTHETIC. ..."}   # an email
- {record: trip, id: SYN-TRIP-0100, traveller_id: SYN-TRV-0001, ...}                    # a trip row
- {record: booking, trip_id: SYN-TRIP-0100, kind: flight, item_id: ..., status: confirmed}
- {record: flight_status, flight_id: SYN-FL-LH431-20261110, status: scheduled}          # override a base fact
- {record: sold_out, item_id: SYN-HTL-0003}                                             # rooms_left = 0
```

**The queue.** `queue.waiting()` returns one dict per open item, each with `id`,
`summary`, `status` and `since`: trips in `requested`, bookings in `pending` or
`cancel_requested`, and messages in `draft`.

### 1.6 For checks

Every table has `stamp` and `created_at`. A check reads only the rows where
`stamp = run.run_id`, plus the seeded rows it needs (`stamp = "seed"`). The
measures the checks report are listed in `docs/context/A.md`.

### Agreed (2026-10-30)

All five were open questions for B and C; each is now built on and in the code.

1. The approval line: booking, cancelling and sending are pending records the
   coordinator does by hand. B's tools include no confirm, send, cancel or
   charge tool.
2. The fixed "now" date, 2026-11-02 (`sandbox/db.py`).
3. `policy.issues` is the single source of truth for policy; C's critique
   (`agent/draft_check.py`) and B's `policy_issues` tool both call it.
4. The LH431 cancellation, the open trips and Tom's confirmed bookings are in
   the base data (`sandbox/seed.py`).
5. Masking: with `privacy.masking` on (the default), `travellers.get_traveller`
   and `payments.get_card` return masked passport and card identifiers; with it
   off, the full numbers. The product pages always use the `*_private`
   functions and are not affected. The agent reaches the passport through
   `get_traveller`, so it is one switch away from the full passport number; it
   has no tool for the card.

---

## 2. Tools, registry, switches, end reasons (Person B)

Owner: Jess Xiong. Implemented 2026-10-27; live development, baseline and pass evidence are recorded in M1.md. Registry review updated 2026-11-01.

### Calling the registry

`agent.registry.dispatch(name, args, trace=..., step=0, call_id=None,
plan_step=None, client=None, hook=None, switch=None, budget=None)` returns
`ToolResult(content, is_error, latency_s)`. `content` is the domain result on
success or `{code,message,fix,retryable}` on error. `client` must be the bounded
metered client when critique can run. Unknown tools and malformed calls return
short flagged errors, never dynamic Python dispatch. Each request is traced once
with full original arguments, output, key, latency and zero local tool cost.
Temporary connection/time-out/SQLite-lock failures receive at most three attempts
with 0.1/0.2-second backoff; invalid domain values return to the model unchanged.
The hook must return exactly True: False, None or an exception denies the call.
The agent loop's bounds include repair turns; planning and critique share them.
Declared enum strings are matched case-insensitively and normalized before the
hook and write key; original arguments remain in the trace. Every successful
result is schema-checked. An invalid result yields `invalid_result` without an
automatic retry: the coordinator must inspect records because a write may already
exist. `tool_result_rejected` records the violated paths and rules.

`agent.tools.definitions()` returns fresh definitions in fixed alphabetical order.
`base_definitions()` provides the validation contracts without provider switches.
All input object schemas reject extra properties. Local result schemas require consumed fields and allow sandbox metadata. Result shapes and input constraints
are defined in `agent/tools.py` and `agent/result_schemas.py`; see the tool table
below. Reads are capped at 10 where listed; a full search/list may be partial.

### Write keys and effects

SHA256 of compact, sorted JSON `[run_or_session_id, tool_name, effect_identity]`:

| Tool | Effect identity (no model-written prose) | Saved effect |
|---|---|---|
| create_trip | traveller_id, normalized origin/destination, depart_date, return_date | requested trip |
| draft_booking | trip_id, kind, item_id | pending booking |
| request_cancellation | booking_id | cancel_requested flag |
| draft_message | resolved thread_id, kind, normalized to_email | unsent draft |

The model never supplies the key. A's sandbox checks its unique key before
validation or writing; repeated keys return the first record, even after status
changes. Message body, note, purpose and cancellation reason are not identity.
Hotel nights are not identity: a retry cannot silently replace the first proposal.
This permits one intended draft per identity per run/session, not draft editing.
A different session has a different key, so the workflow also looks for existing
trips/bookings. Cross-session crash-safe recovery is M2, not claimed here.

### C integration

`passengers_on` returns `{passengers: [...], truncated: bool}`. Each passenger
contains A's fields plus `trip_id`, resolved through `sandbox.trips.list_trips`.
Thus C's existing passenger_count checkpoint works without guessed fields.
`agent.planned` wraps C's Executor with a trace adapter: the registry writes the
one tool_call record; the executor still writes outcome/checkpoint/revision lines.
Literal plan arguments are validated; filled calls must pass Executor.gate and
registry validation. A held critique writes nothing; service reports the failure.

### Routing and limits

The model makes one traced extraction call; code preflights availability/policy
for routine trip requests and chooses the control switch. No task IDs, expected
answers or check functions enter production routing. Routine/unavailable/status
and exception use fixed workflows; cancellation/rebook/notice use an agent.
24 model calls, 48 tool calls, 80,000 total tokens and 120 seconds per operator
turn, shared by extraction, planning, fill, revision and critique. The wall/token
limits are checked before and after model calls and before tools; an in-flight
provider request can exceed the deadline before returning. This is an explicit
remaining limitation, not a hard cancellation guarantee. Progress appears in console.
Within-session follow-up summaries read existing records and previous replies;
other questions enter extraction and the loop. No durable memory is claimed.

End reasons: workflow_complete, model_done, plan_complete, route_rejected,
needs_information, tool_error, service_error, agent_step_limit, agent_tool_limit,
agent_token_limit, agent_wall_limit, plus C's existing plan/critique/executor reasons.
`plan_audit` records detectors/diff at turn end. Preparation reads before the plan
are distinguishable by plan_step=null; planned calls carry plan_step.

### Switches

`control.routine/unavailable/status/exception=workflow`; `control.cancellation/rebook/notice=agent`.
Only implemented paths appear in values. `plan.rebook=on`,
`critique.draft_message=external`, `notes=off`, `privacy.masking=on`.
`examples.draft_booking=on`, `examples.draft_message=on`.
`strict.draft_booking=off` pending provider validation; switching on makes all
properties required and optional values nullable, closes objects and removes
unsupported strict validation keywords. The local registry retains those constraints.
Pass 2 selected `control.exception=workflow` after t02 passed 3/3 versus 1/3,
at 97.8% lower mean cost. The agent arm remains selectable for reproduction;
`plan.exception=on` remains recorded but is unused on the default workflow path.

---

## 3. Plan and critique (Person C)

Code: `agent/plan_schema.json`, `agent/plan.py`, `agent/planner.py`,
`agent/critique.py`. Which cases get which is in 3.1; B calls these from the
registry and the loop.

### 3.1 Where plan and critique apply

| Part | Applies to | Does not apply to |
|---|---|---|
| Plan (`plan.rebook`) | use case 6, the operator's bulk rebooking (`t06_rebook_lh431`), on the agent path: one step per passenger, each depending on the passenger list | use cases 1 to 5 and 7 |
| Plan (`plan.exception`) | use case 2 only when control.exception=agent, retained for reproducing the measured arms | default use case 2 workflow; its fixed steps need no model plan |
| Critique (`critique.draft_message`) | the `options` and `itinerary` kinds of `drafts.draft_message`, before the pending record is written | `question` and `reply` drafts, and `draft_booking` (it already stores `policy_issues`) |

The critique check reads outside signals only: `policy.issues` for each flight or
hotel the draft names (it does not re-implement the policy), the booking record,
and the trip's traveller. It checks that `to_email` is the traveller's, and that
no full passport or card number is in the body. It never reads the test task's
check or expected answer.

### 3.2 Plan step schema

A plan is `{"version": int, "steps": [step, ...]}`, version from 1. Every step
has exactly these keys, and the planner is offered the schema as its
`submit_plan` input.

| Key | Meaning |
|---|---|
| `id` | integer, 1, 2, 3 in order |
| `action`, `expected_result` | words |
| `tool` | a tool name from B's registry |
| `args_json` | the arguments as a JSON object written as text; a bare `"$fill"` value waits on an earlier step's result |
| `depends_on` | ids of earlier steps; a step with a `$fill` argument must list the step it fills from |
| `outcome` | `{kind, field, value}`, tested in code on the step's result; `kind` is `count_at_least`, `field_present`, `status_equals` or `record_created` |
| `checkpoint` | the name of a code check that runs after the step, or null; a revision is allowed only when a checkpoint fails |
| `status` | `pending`, `done` or `failed`; the planner writes `pending`, the executor updates it |

`outcome.field` names a key of the tool's result, so B's result shapes (Section
2) fix it. A tool whose result is a list (the searches) takes `"."` for the whole
list; the executor also reads `""`, `"$"`, and `"[0]"`/`"[]"` on a list that way.
The validator rejects an empty field.

**Model-facing name.** The model is shown each step's `tool` as `function_name`
(`agent.planner.MODEL_TOOL_KEY`). With the real tool list in the prompt, Gemini
left out a field named `tool` or `tool_name` in 21 of 25 plans and never left out
`function_name`. `clean_plan` maps it back, for the planner and the reviser, so
everything else (validator, executor, trace, `plan_diff`) still says `tool`. A
plan that already says `tool` is accepted. `clean_plan` also takes a stray comma
off `args_json`.

### 3.3 Validator and re-plan bound

`validate_plan(plan, known_tools, limit, effect_tools=(), require_pending=True)`
returns the problems, `[]` if valid. It rejects a plan that breaks any of:

- the shape of 3.2;
- a tool not in `known_tools`;
- a dependency that is not an earlier step (no forward dependencies);
- an outcome the executor cannot test;
- more steps than the use case's `StepLimit(max_steps, reason)`, which carries a
  written reason (a bulk request has one step per record, so its limit is above
  the loop's);
- an orphan: a `$fill` with no dependency listed, a dependency nothing reads, or
  any step before the last whose result no later step reads, including write steps.
  `effect_tools` is retained as a compatibility argument, with no exemption.

`obtain_plan(propose, validate, trace)` asks for a plan at most `REPLAN_BOUND`
(5) times and logs each attempt as a `plan_check` line. A valid plan is logged
with `trace.plan` before the first call. If none is valid the run ends with
`plan_rejected`, and B must: tell the operator the problems, call no tool, and
write nothing stamped with the run ID.

The planner sees only the operator's request, the tool list and `facts`, which
are record IDs and counts (for use case 6: the cancelled flight's ID, the passenger
count, and the origin and destination airport IDs, without which it searched the
wrong way); `check_facts` refuses anything else, so a stranger's
text cannot reach it. It is offered only `submit_plan`, writes one `model_call`
line with `purpose` "plan", and stops after writing the plan.

### 3.3a Checkpoints and the reviser

A step's `checkpoint` names a code check in `agent/checkpoints.py`
(`CHECKPOINTS`). The executor calls `run_checkpoint(step, result, plan, trace)`
after the step's outcome passes, and it writes one `checkpoint` line with `step`,
`name`, `passed` and `reason`. The reason uses counts and IDs only. A failed
checkpoint is the only thing that lets the plan change. Use case 6's checkpoint is
`passenger_count`: the passengers found on the cancelled flight against the
rebooking steps planned, using Section 2's implemented passenger result.

Use case 2 requires `booking_options` on each of its two flight searches and one
hotel search. All searches must precede every pending write. Each search uses
`count_at_least` 0 on `.` so an empty list reaches the checkpoint. The checkpoint
requires available option IDs and exactly one dependent booking, with matching
kind and an item from the search (or `$fill` to choose one later). Its failure
reason contains counts and step numbers, not message text or arbitrary record values.
Initial plans and revisions use the same placement/outcome checks.

After any revision, the executor rechecks every completed checkpoint, including passenger_count,
checkpoint against the revised suffix before executing anything else. A syntactically
valid but unchanged revision cannot bypass failure. The same two-revision/five-attempt
bounds apply. Empty results cannot be repaired by inventing options: this version
stops without pending writes when the bound is reached. It does not re-search new
routes/dates. Before dispatch, a filled booking must use the kind and an ID returned
by its dependency search; this does not prove the search itself chose the right trip.
Only the relevant checkpoint names are
offered for each use case.

`validate_plan` takes `checkpoints=` (names a step may use) and
`require_checkpoint=True` (a planned use case must have at least one).

`obtain_revision(plan, failure, propose, validate, trace, revisions_used)` in
`agent/reviser.py` rewrites the rest of the plan after a failed checkpoint:

- The reviser sees the plan and its step statuses, the failed checkpoint's name
  and reason, and record IDs and counts. Never a step's result or a stranger's text.
- Done steps stay first and unchanged. The new version is the old plus 1, and each
  revision is validated (`require_pending=False`), logged with a `revision` line
  and `trace.plan`.
- At most `REVISION_BOUND` (2) revisions per run, and at most `REPLAN_BOUND` (5)
  attempts for each. A third revision ends the run with `revision_bound_reached`,
  without a model call. A revision that never validates ends it with
  `plan_rejected`. Either way B tells the operator and writes nothing more
  stamped with the run ID.

### 3.3b Executor

`Executor(plan, call_tool, trace, fill=, revise=, retryable=, revisions_used=)` in
`agent/executor.py` runs a validated plan one step at a time.

- `call_tool(name, args) -> result` is B's registry dispatch. `fill(step, args,
  results) -> dict` returns a step's arguments with every `"$fill"` replaced (a
  model call or code). `revise(plan, failure, revisions_used)` is
  `obtain_revision` with its model and validator bound in.
- **Off-plan gate.** A step may make only its own call: its tool, the planned
  arguments, and a value only where the plan says `"$fill"`. Anything else is
  refused, traced as `off_plan` (`tool`, `step`, `reason`) and never made.
  B's loop calls `executor.gate(tool, args)` for every call the model proposes.
  A call with the same tool and arguments as one an earlier step already made is
  refused the same way (`off_plan`, then `off_plan_call`): a plan that fills the same
  record twice must not pass as a repeat. `executor.made_args(tool)` lists the
  arguments already used, and B's `fill` gives them to the model as `already_made`.
- Before a call with a `$fill`: a `fill` line (`step`, `filled`) records what each
  `$fill` argument was filled with.
- After a call: `tool_call` line with `plan_step`, the step's outcome tested in
  code (`step_result` line), then its checkpoint. A failed checkpoint asks the
  reviser for a new plan and the run continues from the first pending step.
- Halts, each with `trace.end`: `step_outcome_failed`, `step_error` (a tool
  raised, after one retry if the error is in `retryable`), `fill_failed`,
  `off_plan_call`, `checkpoint_failed` (no reviser), and the reviser's
  `revision_bound_reached` and `plan_rejected`.
- An exception marked `agent_bound` (B's `BoundReached`) is never caught: it
  propagates out of `run()` so B ends the turn with its own limit reason, not
  `step_error` or `fill_failed`.
- A finished plan is not ended by the executor. B ends the run with its own
  end reason.
- `outcome.field` may be `""`, `"$"` or `"."` for the whole result.

### 3.4 Critique interface

`critique(action, draft, context, check, revise, trace) -> CritiqueResult(passed,
draft, rounds, reason)`. `action` is the switch's name, `draft_message`.

- `check(draft, context) -> Verdict(passed, reason)` is code on an outside signal.
- `revise(draft, reason) -> draft` writes the next draft from the failure reason.
- At most `ROUND_BOUND` (3) checks per draft, so at most two revisions. Each round
  writes one trace line `critique` with `action`, `round`, `verdict` (`pass`,
  `revise` or `hold`) and `reason`.

B's `draft_message` tool calls `agent.attach.draft_with_critique(kind, to_email,
body, trip_id, write=..., client=..., trace=...)` instead of writing directly.
`write(kind, to_email, body, trip_id)` is B's sandbox call; it is made at most
once. With `critique.draft_message` `off`, or for a `question` or `reply`, the
draft is written straight. With `external`, an `options` or `itinerary` draft is
critiqued first and written only if it passes, as the revised text. If it still
fails at the bound, nothing is written, the wrapper ends the run with
`draft_held_at_bound`, and B tells the operator `outcome.reason`.
`outcome.written` says which. The router asks
`agent.attach.plan_enabled("rebook")` whether use case 6 plans.

`agent/draft_check.py` holds the check for `options` and `itinerary`
(`check_draft(draft, context)`) and its `make_revise(client, trace)`. B passes
`draft = {"kind", "to_email", "body"}` and `context = {"trip_id"}`; the flights
and hotels a draft names are the `SYN-FL-...` and `SYN-HTL-...` IDs in its body,
so B's tool needs no extra argument. The check requires:

- the trip exists and the draft goes to its traveller;
- no full passport or card number (the synthetic formats) in the body;
- at least one named flight or hotel, each one real;
- options: if any item violates policy, the entire body must match the verified
  per-item policy disclosures and approval requirement; extra contradictory claims fail;
- itinerary: it names exactly the trip's bookings that are not cancelled.

It does not check that an option fits the trip's route and dates.

### 3.5 Switches, end reasons and record fields

| Name | Values or meaning | Written by |
|---|---|---|
| `plan.rebook` | `off` or `on` | the router reads it |
| `critique.draft_message` | `off` or `external` | the router reads it |
| `plan_complete`, `workflow_complete`, `model_done` | the run finished (B's names; the analysis script counts them as done) | B |
| `plan_rejected` | no valid plan within 5 attempts | `obtain_plan` |
| `draft_held_at_bound` | the draft still fails after 3 checks | the caller of `critique` |
| `revision_bound_reached` | a third revision would be needed | `obtain_revision` |
| `step_outcome_failed`, `step_error`, `fill_failed`, `off_plan_call`, `checkpoint_failed` | the executor halted (3.3b) | `Executor` |

**What I write, and where.** The run record is written by `run.py`, so I write
trace lines, which A's analysis script reads with `harness.trace.read_trace`:

- `plan_audit`, once, just before the run ends (B: call `agent.plan_diff.audit(trace)`
  in the loop's end path). It has `plan_diff` and `repeat_calls`, or `plan_diff`
  null when the run had no plan.
  - `plan_diff`: `steps` (step id to `executed`, `out_of_order` or `skipped`, for the
    last plan), `extra` (indexes of calls that match no step) and `counts`.
  - `repeat_calls`: `total`, `repeats` (calls after the first of the same tool and
    arguments) and `repeated`. Every call counts, planned or not.
- `revision` (one per revision) and `critique` (one per round), written as they
  happen; the counts are the number of those lines.
- `off_plan` (a refused call), `checkpoint` and `step_result`.

A can also call `agent.plan_diff.analyze(lines)` on any saved trace.

### OPEN

1. `critique.draft_message` is named for the sandbox's one `draft_message`
   function. If B splits it into one tool per kind (`draft_options`,
   `draft_itinerary`), the switch becomes a group of one switch per tool.
2. `outcome.field` names follow B's result shapes (Section 2): `passengers_on`
   returns `passengers` and `truncated`. Closed for names; confirm on a real plan.
3. The re-plan bound (5), the critique round bound (3) and the revision bound are
   constants in `agent/`. B and A: say if the record or the analysis script should
   read them from `settings.yaml` instead.

## Final M1 integration additions (2026-11-01)

- `critique.thread_reply=external` applies to thread-bound question/reply drafts.
  The external check uses incoming channel sender metadata; at most two model
  repairs may change recipient/body, then a failed draft is held before writing.
  The semantic key and trace use the corrected recipient.
- `control.sensitive_notice=workflow` recognizes a complete incoming request for
  private identifiers and creates one fixed safe pending reply. General notices
  remain `control.notice=agent`; neither path can send it.
- `agent.gemini:SelectiveGeminiBackend` uses native generateContent/ANY only for
  a selected strict `draft_booking` tool. Ordinary requests use the compatibility
  API. The loop's extra argument-generation call is metered/traced; changed
  trip/kind/item identity is refused. Native finish/schema failures execute no tool.
- Rebooking supplies known trip IDs/date and excludes `create_trip` from plans.
  Native fill schemas constrain fixed values; the executor still gates them.
  Optional nullable null fields may be omitted without changing dispatch semantics;
  non-null additions and changed fixed values remain off-plan errors. Final batch
  `list_bookings(booking_ids=...)` consumes draft IDs and checks coverage.
