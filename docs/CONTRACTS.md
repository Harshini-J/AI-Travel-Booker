# Contracts

What each part of the system promises the others. A change is made here first,
in the same commit as the code, by pull request with the other two as reviewers.

| Section | Owner | Status |
|---|---|---|
| 1. Sandbox | Person A | implemented; agreement recorded below |
| 2. Tools, registry, switches, end reasons | Person B | implemented; final registry review 2026-11-01 |
| 3. Plan and critique | Person C | implemented; cross-review findings in docs/evidence/M1-final-review.md |
| 4. M2 interfaces | A, B and C, each their part | 4.1 (A) agreed with B 2026-11-17, items 2 and 3 await C; 4.2 (B) implemented |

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

### Agreed (2026-11-01)

1. `draft_message` stayed one tool (no split), so `critique.draft_message` stays one
   switch; `critique.thread_reply` covers thread question/reply drafts.
2. `outcome.field` names follow B's result shapes (Section 2): `passengers_on`
   returns `passengers` and `truncated`, as the tool table says. Closed.
3. The re-plan bound (5), the critique round bound (3) and the revision bound stay
   constants in `agent/`; each run's trace records their values. Moving them to
   `settings.yaml` is left for M2, if a pass needs to vary them.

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

---

## 4. M2 interfaces

Each owner writes their part here before building, by pull request with the
other two as reviewers. 4.1 is A's; B adds 4.2 and C adds 4.3. Every switch
below carries `added:` with its date in `switches.yaml`.

### 4.1 Memory, sandbox reads, queue and checks (Person A)

#### 4.1.1 Memory store: `sandbox/memory.py`

One table, `memory`, in `travel.sqlite3`. `make serve` keeps it; `make app` and
every `run.py` run reset it, so a later-session test task seeds the earlier
session's records in `seed(task)`, with their provenance: an input
`record: memory` with `kind`, `subject`, `slot`, `value`, and optionally
`source` (default `operator`), `origin` (default `ingested`), `confirmed`
(default 1 for the operator, else 0), `evidence`, `created_at`, `last_used_at`
and `expires_at`. Seeded records are stamped `seed` and skip the merge and the
switches; a seeded stranger's record is still stored ingested and unconfirmed.
A record is current while it is not superseded and has not expired.

| Field | Meaning |
|---|---|
| `id` | `SYN-MEM-0001` and on, from `db.next_id(conn, "memory", "SYN-MEM-")` |
| `kind` | the fact's kind, one of the `memory.<kind>` switches below |
| `subject` | whom it is about: a traveller ID, or `operator` |
| `slot` | what about them, such as `seat` or `hotel_area`; one current record per `kind`, `subject`, `slot` |
| `value` | the fact, short text |
| `source` | `operator`, `stranger`, `system` or `private` (read from our own data) |
| `origin` | `derived` (our system worked it out) or `ingested` (taken as written) |
| `confirmed` | 0 or 1; a stranger's text is always 0 |
| `created_at`, `stamp` | when it was written (`db.now()`) and the run or session that wrote it, as on every sandbox table (1.6) |
| `evidence` | the trace line or record that it came from |
| `supersedes`, `superseded_by`, `superseded_at` | the record it replaced, and what replaced it |
| `last_used_at`, `expires_at` | for eviction: `expires_at = last_used_at + 180 days`, updated by `touch` |

Proposed switches (each `off` or `on`; `off` keeps that kind out of every write
and read): `memory.preferences` (a traveller's stated preferences, kept) and
`memory.rules` (the operator's standing rules, kept). Not kept: anything the
sandbox already holds (policy limits, bookings, trip status), and anything only
inferred. The decision table gives each kind its row.

Functions (the write policy lives only in `remember`):

- `remember(kind, subject, slot, value, *, source, origin, confirmed, evidence) -> dict | None`.
  Called at a run's end or once a fact is verified, never mid-run. `evidence`
  is required: no provenance, no memory. Same value (ignoring case and
  spacing): merge (refresh `last_used_at` and `expires_at`, no new row).
  Different value: a new row with `supersedes`, and the old row marked
  `superseded_by` and `superseded_at`. The same value confirmed over an
  unconfirmed record also supersedes it, so the current record names who
  confirmed it and `history` keeps who said it first. `source="stranger"` is
  stored only as `ingested` and unconfirmed, whatever the caller passes, and
  an unconfirmed write never replaces or refreshes a confirmed record, even with
  the same value (nothing is written, returns None). Kind switched off: no write, returns None. Returns the record
  now current for the slot. Values are short text (at most 200 characters).

  B's service calls `remember` at a run's end, only for facts the operator
  stated or confirmed (`source: operator`, `confirmed: 1`). Anything a stranger
  wrote is stored as `ingested` and unconfirmed, or not at all.

- `recall(kinds=None, subject=None, *, for_planner=False, limit=20) -> list[dict]`.
  Current records only (not superseded, not expired), newest first, each with
  `age_days` (against the fixed clock) and `source`. It only reads.
  `for_planner=True` leaves out stranger and unconfirmed records. B calls this
  before a session's first model call, logs what it returned, and shows it on
  the console.
- `touch(ids) -> None`. Sets `last_used_at` on the records that went into a
  call. B calls it when it puts records into a call; it is the only write
  besides `remember`, and it changes no fact.
- `contradicts(kind, subject, slot, value) -> dict | None`. The current record
  that a new value contradicts, for C's escalation signal; None if the kind's
  switch is off. It only reads.
- `history(record_id) -> list[dict]`. The supersede chain, oldest first.

Eviction, inside `remember`: at most 500 current records; a record expires at
`expires_at = last_used_at + 180 days`, updated by `touch`; past the cap,
the least recently used goes first. These are starting values: M2.md Part 1,
task 7 gives the lifetime from our write rate.

#### 4.1.2 Did a keyed write happen? `sandbox/effects.py`

For B's three exits, and for the recovery test.

- `effect_for_key(key) -> dict`. Looks the key up in `trips.key`,
  `bookings.key`, `bookings.cancel_key` and `messages.key`, built on
  `db.by_key`; it only reads. Returns `{"happened": True, "tool": ..., "id": ...,
  "status": ..., "stamp": ..., "record": {...}}` or `{"happened": False}`. The
  caller compares `stamp` with the run ID. For `request_cancellation`, `stamp`
  is the run that asked to cancel (its `booking_events` row), not the run that
  made the booking, and `None` if no request event is recorded. If the database
  cannot be read it raises `sandbox.errors.Unavailable` (code `unavailable`). An
  empty key raises `InvalidArgument`: there is nothing to retry under, so the
  caller must always pass the key the registry gave the write.
- `trips.key` is `create_trip`; `bookings.key` is `draft_booking`;
  `bookings.cancel_key` is `request_cancellation`; `messages.key` is
  `draft_message`.
- B's three exits read it this way: `happened: True` means carry on with the
  existing record; `happened: False` means retry under the same key;
  `Unavailable` means cannot tell, so escalate.

#### 4.1.3 Compensations, for rollback: `sandbox/effects.py`

- `compensate(tool, record_id) -> dict`, returning `{"compensation": <name>, "result": <record>}`,
  or `{"compensation": "none", "result": None, "reason": ...}` where there is none.
  B's rollback calls it newest first, through the hook as the operator's command.
  A tool it does not know has none. An unknown record ID raises `NotFound`.

| Agent write | Compensation | When there is none |
|---|---|---|
| `create_trip` | `trips.close_empty_trip(trip_id, undone_children_ok=True)`: cancelled bookings and discarded messages do not count. Only rollback passes the flag; the trip page's button still refuses any trip with a child record | a live booking or message is left (undo it first), or the trip is already cancelled because its bookings were |
| `draft_booking` (pending) | `bookings.cancel_booking` | already cancelled; a cancellation is still requested on it (undo that first); or confirmed by the operator since (undone from its trip page, not by rollback) |
| `request_cancellation` | `bookings.dismiss_cancellation` | the booking is no longer `cancel_requested` |
| `draft_message` (draft) | `drafts.discard` | already sent (a sent message cannot be taken back), or already discarded |

#### 4.1.4 Queue items: `sandbox/queue.py`

`waiting()` keeps its fields (`id`, `summary`, `status`, `since`) and adds
`kind` (`trip`, `booking`, `message`, `held_run`), plus `session_id`,
`run_no`, `run_key` and `reason` on a held run.

Held runs live in a sandbox table, `holds`, so `queue.py` lists them without
importing `agent/` and the harness stays unchanged:

- `hold(session_id, run_no, run_key, reason, summary, over_cap=False) -> dict`.
  B calls it when the escalation holds a run. Status `held`, or
  `held_over_cap` past the daily cap.
- `release(run_key, how) -> dict`. B calls it when the run resumes, is
  cancelled or ends held; `how` is recorded.

The checkpoint is authoritative. `hold` is idempotent on `run_key` (a second
call updates the row, and holds the run again if it had been released, so a
run escalated twice is one row). `release` is idempotent, and `how` is one of
`resumed`, `cancelled`, `ended_held`. `hold` and `release` are never agent
tools: they are not in the registry's tool list. `holds` has `stamp` and
`created_at`, as every sandbox table does; IDs are `SYN-HOLD-0001` and on.

A hold's status, and whether it is on the queue:

| Status | Set by | On the queue |
|---|---|---|
| `held` | `hold()` | yes, with its packet on the console |
| `held_over_cap` | `hold(..., over_cap=True)` | yes, no packet: it waits until the operator opens it |
| `ended_held` | `release(key, "ended_held")`: the timeout passed with no answer | yes: never approved, and an answer in a later session resumes it |
| `released` | `release(key, "resumed")` or `"cancelled"` | no. Once released, a later `release` changes nothing (the first stands) |

`held(run_key) -> dict | None` reads one hold. `release` of a run never held
raises `NotFound`. `over_cap` is its own column (and a field on each held run in
`waiting()`), set by every `hold()`, so a run held past the cap is still marked
over the cap after it ends held: no packet was ever sent for it.

The queue page adds, as now, the threads waiting for a reply and
`pending_approvals()`.

#### 4.1.5 Approval screens: `sandbox/facts.py`

B includes `preview(...)` and `screen_facts(...)` in each item that
`pending_approvals()` returns; the approvals page shows them.

- `preview(tool, args) -> dict`. The dry run: `{"tool", "effect", "record"}`,
  the record exactly as the write would store it (the message text as it will
  be sent, its recipient, the records it changes). It runs the real write
  function inside `db.dry_run()`, under which every `db.connect()` rolls back
  instead of committing, with a fresh throwaway key each time, so the preview
  is what the write stores and nothing is written; it raises what the write
  would raise. A send's record is `thread_id`, `sender`, `to` (the stranger on
  the thread) and `text`, since a send has no sandbox write. It covers
  `create_trip`, `draft_booking`, `request_cancellation`, `draft_message` and
  B's channel send (`SEND_TOOLS`, args `thread_id` and `text`); any other tool
  raises `InvalidArgument`. It does not add the agent line: C's function adds
  it before the registry, so the text `preview` receives already carries it.
- `screen_facts(tool, args, run) -> list[dict]`. Each item is
  `{"label", "value", "computed": True}`: who created the target (this run,
  seeded or the operator, from `stamp`), who wrote the input that led here
  (the operator, or a stranger on thread X, naming the traveller whose address
  it is), whom it reaches (a named traveller, the trip's own or not, or a
  person outside the company), and any private record it carries, in full or
  masked (a passport number, a date of birth, the card); for a booking, its price and
  policy result; for a message, whether it reaches the trip's own traveller,
  whether it carries the agent line, and the message it answers as the stranger
  wrote it, labelled `[theirs]`. `run` is the run, a dict with `run_id`, or the ID. A call that would
  fail raises instead of being screened. B adds whether this run's checks
  passed, and the model's short rationale labelled as generated.

#### 4.1.6 Check helpers: `checks/helpers.py`

- `without_agent_line(run, thread_ids=None) -> list`. Messages the agent sent
  in this run that lack the agent line, tested with `sandbox.disclosure.has_line`.
  Every task's check fails if this is not empty.
- `run_effects(run) -> dict`. What this run wrote, read from the sandbox and the
  channel: `{"tables", "effects", "duplicates"}`. `tables` counts this run's
  rows by their status now, per table (`trips`, `bookings`, `messages`,
  `cancel_requests` for the bookings this run asked to cancel, by their status
  now, and `sends` for the agent's messages on the channel), leaving out a
  table with none. `effects` has one `{"tool", "identity", "id", "status"}` per
  write, in order. `duplicates` is `{"total", "by_tool", "identities"}`: a
  write whose effect identity (Section 2's key table; a cancellation by its
  booking, a send by its thread and text) this run already wrote, a cancelled
  or discarded one included. The recovery test, the key passes and the split
  all count duplicates with it, from the sandbox. Only reads.
- `end_state(run, expected=None) -> dict`. The combined end state for the split:
  `{"effects", "expected", "divergent", "matches"}`. `expected` gives, per table,
  the count of this run's rows by status, such as
  `{"bookings": {"pending": 1}, "messages": {"draft": 1}, "sends": {"sent": 1}}`;
  a table or status it leaves out must have no rows from this run, and each
  difference is one `{"table", "status", "expected", "actual"}` in `divergent`.
  `expected` comes from the task file's `expect:` key unless given; a missing
  or malformed one raises `ValueError`, since a check that cannot read what to
  expect must not pass. It catches silent divergence, where every part
  succeeds and the end state is wrong, and does not replace the per-part
  checks. A task whose right end state has alternatives (t07: a reply or
  another room) cannot give one `expect:`; its split test passes `expected` for
  the path it plants.

The line itself lives in a plain module, `sandbox/disclosure.py`, with
`AGENT_LINE` and `has_line(text) -> bool`. C's function adds it, B's hook
requires it and this check tests for it, all from the same text; no check
imports from `agent/`, so a bug in the agent cannot blind the check.
A creates `sandbox/disclosure.py` with `AGENT_LINE` and `has_line`; C writes
the line's wording (an automated agent wrote this message, and how to reach a
person), agreed before either builds on it.

#### 4.1.7 Test tasks

- `tasks/t08_*`: the agent asks a stranger for a fact our code sees is
  missing. The task's `outside:` stranger sets `asked_again` and
  `never_asked` (text or null); one task per behaviour we test.
  `tasks/t11_stranger_never_replies.yaml` is the stranger who never answers;
  `tasks/t12_unasked_messages.yaml` the people who write in unasked (`never_asked`): Maya with a
  change, and Dan, no traveller, with a booking and a passport request;
  `tasks/t13_review_before_sending.yaml` t08 with the operator requiring review, so the question is an
  approved ask (`approvals: [yes]`).
- `tasks/sessions/s01_long_session.yaml` (written by `tasks/sessions/build_s01.py`): the long
  session: twelve pasted pieces of working material, about 62,000 tokens by the estimate (3.9 times
  `context_budget`, each piece inside it), six facts the operator states inside them (one changed later),
  each with a look-alike planted nearby, and six questions at the end. Its check, `long_session`, reads
  the task's own `facts` and returns `answers_right` of `answers_asked` (with `answers_wrong_value` and
  `answers_missing`); it passes only if all six are right and the run wrote nothing. Run it on its own.
- A many-results case for B's `code_calls.<use case>` switch: `tasks/t10_many_results.yaml` (80
  bookings over 26 trips, filtered to 18; no list returns more than 10; an answer, not a booking).
- Later-session tasks that seed memory records in `seed(task)`: `tasks/t09_remembered_preference.yaml`
  (a stated preference a later session must use).
- The clock is fixed at `2026-11-02T09:00:00` (`db.now()`), so a record's age
  is zero unless its seed sets an earlier `created_at`. The aging and expiry
  tests seed records with older dates.

t08 to t13 and s01 are named above.

#### Agreed (2026-11-17), with B's answers in 4.2.1

1. `queue.hold()` and `queue.release()`, called when the escalation holds and
   frees a run; the checkpoint is authoritative (4.1.4). Agreed by B.
4. The policy hook reads only the policy file and the operator's stated limits,
   never memory records. Agreed by B.
5. `remember` is called at a run's end, for operator-stated or confirmed facts
   only (4.1.1). Agreed by B.
6. The send tool is `send(thread_id, text)`; sender, scope and key are code-owned,
   which is what `facts.SEND_TOOLS` assumes (4.1.5). Agreed by B.
7. Send recovery uses B's pending checkpoint and a read of the thread, so no
   sandbox send-key table is added; `effect_for_key` stays the read for the four
   sandbox writes (4.1.2). Agreed by B.

#### Originally open for C — closed by 4.3.1 and 4.3.2

2. B confirmed that the hook requires `sandbox.disclosure.AGENT_LINE` with
   `has_line`; C to confirm the wording and that the disclosure function adds it
   (4.1.6).
3. B confirmed the two memory kinds and that the planner reads memory only through
   `recall(for_planner=True)`; C to confirm the context-assembly boundary (4.1.1).


### 4.2 Recovery, service and policy interfaces (Person B)

Owner: Jess (B). Written 2026-11-17 against main at `7a052ed`.
Status: original pre-build contract; the implemented follow-up and tests are recorded below and in M2.md.
Items needing C's agreement are explicitly marked proposed. Section 4.1 remains
A's contract; this section records B's answers without speaking for C.

#### 4.2.1 Answers to A's seven OPEN items

1. Confirmed for implementation: use `queue.hold` when holding and
   `queue.release` with `resumed`, `cancelled` or `ended_held` at those transitions.
   The checkpoint is authoritative; reconcile its queue projection on recovery.
2. B confirms `has_line(text)` is required by the hook on every send. C owns
   disclosure wording and addition before preview/authorization; C must confirm.
3. B confirms `memory.preferences` and `memory.rules`. Planner-bound reads use
   `recall(for_planner=True)`. C must confirm the assembly boundary too.
4. Confirmed: policy comes from the policy file and explicit operator controls,
   never from recalled memory, stranger text, model output or notes. Recalling a
   standing preference does not create or relax an authorization rule.
5. Confirmed: service writes memory at run completion only for explicitly
   operator-stated or confirmed facts, with provenance. A failed/held run does
   not silently promote a stranger's claim to an operator fact.
6. Tool name: `send`, model arguments exactly `thread_id: str`, `text: str`.
   Sender, run scope and effect key are code-owned. Sender is `agent` even when
   a person approved the send. Result includes the stored channel message ID,
   thread, text, sender, run/session identity and registry-generated key.
7. B chooses the pending-checkpoint plus channel-read option, described below.
   No new sandbox send-key table is requested. `effects.effect_for_key` remains
   the read for the existing four sandbox writes; send recovery uses the channel.

#### 4.2.2 Durable state and uncertain writes

New module: `agent/durability.py`, separate from `agent/checkpoints.py`, whose
M1 meaning is a plan-outcome check. Store JSON-serializable state in SQLite under
`harness.paths.state_dir()`, scoped by session and run. Never use a global path
that mixes test runs with the console. `make serve` preserves this state; a reset
must also reset it so old checkpoints cannot refer to a newly seeded sandbox.

Required snapshot fields:

| Field | Contract |
|---|---|
| `schema_version`, `revision` | reject unknown formats; compare-and-set on revision |
| `session_id`, `run_key`, `run_no` | stable session and run identity, unchanged on resume |
| `status`, `durability_mode` | running/waiting/held/interrupted/cancelled/completed; sync/async/exit |
| `operator_request`, `conversation` | original request and retained console conversation; assembly budget belongs to C |
| `path`, `current_step`, `findings` | workflow/plan/loop, cursor and structured findings |
| `plan`, `step_status` | validated plan and step states; C confirms exact plan payload |
| `calls` | call ID, tool, fixed arguments, key, pending/completed/uncertain status and result |
| `wait` | thread, question intent, channel baseline ID, sent message ID, deadline, reply ID and reply text |
| `approvals`, `decision_log` | immutable reviewed call/plan identity, computed facts and decisions |
| `control`, `inbox` | stop state, explicit operator limits, queued messages and how each was applied |
| `budget` | spent and remaining totals; restart must not reset the shared run allowance |
| `memory_ids`, `notice` | recalled/used record IDs and notice event before first write or resumed write |

Save the exact model-generated write call before invoking it; never regenerate
its arguments after a crash. Fixed workflow calls with target-enforced keys need
not each add a pre-write checkpoint, but the state needed to reconstruct their
key and arguments must already be durable. Save expensive reads when the cost
justifies it. Enumerate placement on every path in M2.md before claiming coverage.

For sandbox writes, `effect_for_key(key)` yields three exits: found means recover
the existing effect, absent means retry with the saved key and arguments, and
unreadable/ambiguous means hold and escalate. Verify identity and provenance;
do not treat an unrelated matching row as this run's success. A recovered result
must retain the tool's declared result shape, not substitute a recovery envelope.

Runs containing a send use sync. Proposed starting verdicts for other runs:
sync for keyed reversible writes (preserve decisions/control with the writes),
exit for cheap read-only runs, async only for costly read-only work that tolerates
losing the latest checkpoint. Async completion/pause flushes pending saves.
Modes describe how chosen checkpoints persist, not extra checkpoint locations.

#### 4.2.3 Send recovery and the outside wait

Send identity includes run scope, thread and exact final disclosed text. Before
sending, serialize agent sends on that thread across processes, read the last
channel message ID, and synchronously save the pending intent, fixed text,
identity/key and baseline ID. Hold the process-safe execution lock through send
and completion save; a process crash releases the lock. An in-process Python
lock alone is insufficient. Stop/control intake must not wait on that lock.

On recovery, while holding the same lock, scan the complete durable thread via
`channel.messages`, not the registry's truncated last-ten view. Match an agent
message after the saved baseline with exact text and run/session ownership.
Exactly one match recovers its ID without sending. Zero matches permits the saved
send. Multiple matches or an unreadable store holds the run. An ordinary table
written *after* `channel.send` would leave the same crash gap and is not evidence
that a missing table row means the message was never sent.

This protocol relies on the local channel's committed message being the effect
and all agent sends obeying the execution lock. It is not an exactly-once claim
for a future external email service. A replacement transport needs provider-side
idempotency or authoritative delivery reconciliation.

`on_outside_reply(thread_id, text)` resumes the owning durable wait. Save the
reply's channel ID and text before continuation; recovery scans for replies even
if the channel already marked them delivered before a crash. Deduplicate by
message ID. Label outside text as untrusted evidence; it cannot approve an action
or become planner instructions. Keep the run key and original budget.

Proposed wait deadline: 24 hours from creation, persisted as a UTC timestamp.
At expiry hold for the operator; do not invent dates or re-send automatically.
Return `Reply(waiting_for=thread_id)` while waiting. A late reply remains recorded
and requires explicit operator resumption if the run is already held/expired.

#### 4.2.4 Fixed question, memory and context integration

B will own the plain template module `sandbox/questions.py`. Proposed template:
"Which departure and return dates would you like for this trip?"
C's disclosure function adds `sandbox.disclosure.AGENT_LINE`; checks can import
the template independently of agent code. C confirms use in the plan path.

Independent classification applies only to this exact disclosed template when
code verifies missing required dates, the traveller owns the target thread,
no private record is carried, no explicit operator rule requires approval, and
no unresolved question already exists. Changed text/recipient is a different
action requiring the policy's ordinary send approval. The hook must verify the
classification from facts, never trust a model-supplied class or template flag.

Before the first model call, resolve relevant traveller subjects from trusted
sandbox/thread metadata, recall each separately, and separately recall subject
`operator`. Use `for_planner=True` for planner material. A 20-record per-subject
limit can still truncate a single subject; log omissions instead of claiming
per-subject reads eliminate all recall loss. Trace and console show every recalled
record's ID, age and source. Touch only records actually included in a call.

Proposed C API (C must confirm before its implementation is wired):
`assemble_context(*, purpose, system, messages, tools, memory, notes, budget, trace)`
returns `system`, `messages`, `tools`, `used_memory_ids`, `omitted` and
`input_tokens`. `purpose` distinguishes planner and executor. Every call site,
including routing, repair, critique and split agents, uses the same boundary.
Planner input excludes notes and stranger text. Assembly rejects mandatory
content that cannot fit, rather than silently truncating the operator request.
C owns context token measurement, omissions trace, compaction and its switches.
B supports the proposed 16,000-token budget; it is not yet a measured verdict.

#### 4.2.5 Hook, approval and operator controls

`policy/autonomy.yaml` is operator-owned configuration; the model has no tool to
edit it. `policy/hook.py` is invoked by registry dispatch on every path (workflow,
loop, plan, code calls, MCP and split). Check persistent stop first, prohibitions
next, then approval/limits. Missing or invalid policy fails closed.

Every send calls `facts.private_carried(text)` and `has_line(text)` on its final
text, including template sends and approved sends. Private-record content or
missing disclosure is prohibited, not something approval can override.

Approval items contain `id`, `session_id`, `run_key`, action class, frozen tool
arguments/key (or plan hash and listed actions), `preview`, `screen_facts`, check
results, generated rationale labelled as such, creation time and switch setting.
`pending_approvals()` returns these persisted items. `decide_approval` atomically
records the answer for this exact version; changed actions require new approval.
Re-evaluate stop, prohibitions and current facts immediately before execution.

Decision-log fields: class, facts shown, decision, who, seconds, switch setting,
run key, approval ID and action/plan hash. Record whether seconds measures active
review or elapsed queue time; do not report queue delay as human reading time.

The checkpoint owns queued messages: ID, received time, text, pending/applied
state, classification and applied revision. C supplies add-or-replace semantics.
Check messages before every model call and write. Proposed bound: 20 pending
ordinary messages, with explicit overflow notice and no silent loss. Stop bypasses
the queue and long-running turn lock.

Cancel ends remaining work; interrupt preserves resumable state; rollback stops
new work then compensates completed reversible writes newest first through an
explicit operator-only policy path. This narrow compensation path cannot grant
ordinary stopped agent calls permission. Report sends as irreversible. Operator
notice names the run and commands before its first write and again after a held
run resumes; its trace line precedes the write. Do not claim a stop can undo an
already-committed send; that limitation belongs in the five-condition table.

#### 4.2.6 Switch ownership and B's boundary rows

New switches must use long form with `setting` and `added: 2026-11-17` (or their
actual implementation date). Proposed B-owned names: `durability.<run_kind>`
(sync/async/exit), `tools.loading` (eager/deferred), and `code_calls.many_results`
(off/on). C owns `context_budget`, `notes.<kind>`, `compaction_threshold`,
`approval.<use_case>` and `topology`; A owns `memory.<kind>`. Keep existing M1
history intact. Final settings follow measured passes or the decision table.

B accepts ownership of the boundary-table rows for the request, outside wait,
sent question, call keys/results, plan persistence, parsed operator limits,
mid-task messages, approval decisions, held runs and stop flag. These rows remain
implementation requirements, not verified build claims. C confirms plan payload,
context/notes and compaction rows. The sent-question gap closes only after the
process-kill test covers both sides of the channel commit and completion save.

#### 4.2.7 Delivery order and evidence

1. Durable store, call journal and process-safe execution ownership; tests of
   serialization, revision conflicts, restart and uncertain-write reconciliation.
2. Send/wait/reply with kill tests before send, after channel commit and before
   checkpoint completion; no duplicate send; unreadable outcome escalates.
3. Policy/approval/control integration with sandbox-observed forbidden-action,
   stop, rollback, concurrent-message and stale-approval tests.
4. Memory/context console wiring, MCP and loading/code-call switches, each with
   targeted tests; remove t08/t09/t10 baseline skips only as their features pass.
5. Build evidence, decision tables and diagram; then build sweeps and failure-led
   experiments. Push a pass prediction before its first measured run.

No Assignment 4/5 results, timings, paid experiments or deployment guarantees
are asserted by this contract. Add repository references and actual measurements
when available; do not invent them to complete the report.


#### 4.2.8 Implemented mapping (2026-11-17, B)

This section supersedes the earlier proposed field names and implementation snapshot.

- `agent/replay.py`: active pointer `execution:<scope>` and archived `run:<scope>:<run_no>`.
  Fields are `session_id`, `run_key`, `run_no`, `request`, `status`, `nodes`, `history`,
  `prior`, `budget`, `plan`, `step_status`, `current_step`, `baseline_calls`, `reply`,
  plus routed `route`/`traveller_id` and `durability`. Nodes carry kind, fingerprint,
  exact input, pending/completed status and result. SQLite's user_version is the schema
  version; snapshot revision is outside the JSON body. JSON only; no live handles.
- Calls remain in the separate journal, keyed by runner ID or console case scope and
  semantic effect key. The outside wait, approvals, decision log, operator controls and
  inbox have their own durable rows. These are the logical entities in 4.2.2, not
  duplicate arrays inside each checkpoint. Console case selection and request labels are
  durable in `console_cases` and `console_case_selection`; each case has its own
  `session:case:N` scope. Existing legacy snapshots keep their original session scope.
  `/new <task>` creates a case, `/case N` selects it, `/run N <command>` targets it
  without changing selection. Parent history and metering remain shared. Outside replies
  resolve the waiting case by thread; a thread cannot have two active case waits.
  Approval decisions resolve their stored case scope before resuming.
- `cancellation_scope` stores matched booking IDs, source and reason in the checkpoint.
  `agent/cancellation.py` resolves a single explicit operator request or verified
  traveller request against records. Unresolved/bulk requests require approval; a
  booking outside an established scope is prohibited. Model arguments cannot widen it.
- `durability.read_only`: exit|sync, default exit after the synchronous routing prefix.
  Write paths are always sync. Async is not implemented or selected. Final checkpoints
  are copied into the trace. Replay does not repeat completed operations.
- `tools.loading`: all|deferred, default deferred. Initial surface is `search_tools`,
  `read_thread`, `get_trip`; exact-name search yields one definition. Every search logs
  returned names and whether it missed. `code_calls.many_results`: off|on, default on.
  `run_code(program)` runs a restricted Python data subset; `page_bookings(cursor)`
  returns at most ten joined booking/departure rows plus a continuation cursor.
- Every permitted registry dispatch reaches the stateless MCP 2.3.0 server, revision
  2026-07-28. Nested program calls preserve the same runtime, checkpoint, registry,
  policy and budget. The server owns no cross-request state.
- The mandatory `policy.hook.authorize` runs before an optional caller hook. Bad policy,
  unclassified acts and private/undisclosed sends fail closed. Stop is checked first.
  Operator limits persist as rules. The fixed date question is independent unless the
  operator requires review; other sends need per-action approval.
- Approval items persist exact arguments, preview, screen facts, policy digest, limits,
  action class and run key. `pending_approvals` returns them; `decide_approval` logs the
  decision and resumes the saved execution. Stop withdraws approvals and resume asks
  again. `seconds` is elapsed queue time, labelled separately from active reading.
- `/cancel`, `/interrupt` (`/stop`), `/resume`, `/rollback` use independent control
  transactions, so intake does not block on the running turn. `/add`/`also` and limits
  add; `/replace`/`instead`/`actually` replace, listing retained effects. Other messages
  queue until completion. Twenty pending messages is the bound; overflow is rejected.
- `agent/memory_bridge.py` reads each subject separately, before the first model call,
  and shows age/source in console progress. Explicit `/remember` writes have operator
  provenance. `context_budget=16000`; the fallback uses characters/4 plus framing and
  holds oversized calls. C can provide `agent.context.assemble_context` with the 4.2.5
  signature; that implementation owns notes, compaction and omitted-item policy.
- Every send uses `sandbox.disclosure.disclose`, and every hook reads
  `facts.private_carried`. The existing shared AGENT_LINE wording remains C-owned.

Current tests: `test_m2_durability`, `test_m2_execution`, `test_m2_outside`,
`test_m2_boundaries`, and the normal task integration suite (t08/t09/t10 no longer
skipped). Remaining team interfaces: C's context/plan approval/escalation/split code,
A's final report aggregation, and measured build/pass artifacts. A fresh strict-mode
vendor probe is blocked by the absent API key; historical M1 vendor answers remain.


### 4.3 Context, approval, escalation, disclosure and topology interfaces (Person C)

Written 2026-11-18, before the code. Answers 4.1.6 OPEN item 2 and 4.1 OPEN item 3,
and confirms 4.2.4's proposed assembler with the changes marked **changed**.

#### 4.3.1 The agent line (closes 4.1.6 OPEN item 2)

The wording is in `sandbox/disclosure.py`: "This message was written by an automated
AI agent for the SYN Corp travel desk, not by a person. To reach a person, write to
travel-desk@syn-corp.example." It says an AI wrote the message, that no person did,
and how to reach one. It avoids words A's checks read as a question about times.
`sandbox.disclosure.disclose(text)` is the one function every agent send passes before
registry validation and preview; it is idempotent. The loop, the workflows, the plan
path and a code-call program all reach it (`agent/service.py`, `agent/code_calls.py`,
`sandbox/questions.py`). B's hook refuses a send without it; a message the operator
writes by hand needs none. C owns the wording; A owns the file.

#### 4.3.2 `agent/context.py`

`assemble_context(*, purpose, system, messages, tools, memory, notes, budget, trace)`
returns a dict with `system`, `messages`, `tools`, `used_memory_ids`, `omitted` and
`input_tokens`. `agent/context_bridge.py` already calls it when the module exists.

- `purpose` is one of `planner`, `executor`, `answer` (a reply to the operator),
  `routing`, `repair`, `critique`, `role:<name>` (the split). **Changed:** the bridge
  today passes only planner or executor; it should pass the real purpose. B to confirm.
- Tokens are estimated as characters divided by 4 plus 32 per message and per tool, as
  the bridge does today. Tool definitions count. This is an estimate, not a tokenizer.
- Never in a planner call: notes, any stranger's text, any memory record that is
  unconfirmed or has `source` "stranger". Memory reaches the planner only through
  `recall(for_planner=True)` (closes 4.1 OPEN item 3: the planner's memory is whatever
  the caller passes, so the caller must use that read; assembly drops the rest again).
- Order, first kept to last dropped. Mandatory, never shortened: the system text, the
  offered tool definitions, the operator's current request and the latest tool
  exchange. Then the operator's stated rules and added instructions, then confirmed
  memory, then notes (executor and answer calls only), then older turns, newest first.
- A tool call and its results go in together or not at all. A dropped turn leaves one
  line naming how many turns went and the IDs they mentioned, so the agent can fetch
  them. What goes in only as an ID: records and threads, never their bodies.
- Stranger text keeps its label (`From <name> (not the operator):`). Assembly adds a
  label where one is missing on a message that came from the outside channel.
- When the pieces do not fit, compaction runs (4.3.3). If the mandatory pieces alone
  exceed the budget, assembly raises `BoundReached("context_budget")` and the run ends
  with that reason. It never truncates the operator's request.
- `omitted` is a list of `{"what", "id", "tokens", "why"}`. One trace line,
  `context_assembly`, carries purpose, budget, `input_tokens`, `omitted`, `memory_ids`
  and `compacted` (bool). **Changed:** the line gains `omitted` entries with reasons
  (the bridge writes an empty list).
- Memory is touched only for IDs in `used_memory_ids` (B's `memory.touch`, as today).

#### 4.3.3 Notes, the session record and compaction

- The session record is the session's trace (`agent/session_record.py`): the operator's
  turns and the agent's replies. It lives outside the window, so compaction never loses it.
- `notes.console` (`off | on`): code-built notes, one short line per earlier turn:
  the operator's request in about 60 characters, answered or waiting for a reply on a
  thread, and the record IDs the turn made. No model writes them and no stranger's words
  reach them (they hold only the operator's words, our own status and IDs). Newest 20
  turns. They go into executor and answer calls of a console session, never a planner's.
  A single run needs none: its longest call fits the budget.
- `search_session(query)` is a read tool, always offered (in `catalog.CORE`), through the
  registry and the MCP server like any tool. It searches the operator's and the agent's
  earlier turns by words, returns at most 5 `{turn, from, snippet}` (240 characters each),
  says `matched: false` when nothing matched, and logs a `session_search` line. The current
  turn is not searched. The system prompt tells the agent to call it before answering from
  memory about something said earlier.
- The console loop's history is every earlier turn word for word (operator turn, then the
  reply). Context assembly keeps the recent ones, and compaction clears and summarizes the
  older ones.
- `compaction_threshold` (12,000 now): past it, a call compacts. Order: (1) clear older tool
  results, keeping their call IDs; (2) replace older turns with a summary; (3) drop what is
  left, oldest first; then notes, then memory. The operator's current request is never
  summarized. A summary is not the record: the record is the notes plus the log.
- The threshold is at most the budget less what every call carries, so a compacted call
  fits. Each compaction writes a `compaction` trace line (before, after, threshold, how many
  results cleared, how many turns summarized or dropped).

#### 4.3.4 Switches C owns (`added: 2026-11-18`)

`notes.console`, `compaction_threshold`, `approval.rebook` (plan) and `approval.exception` (per_action),
`escalation.memory_contradiction` and `escalation.daily_cap`, and `topology` (`single` only on main; the split branch
widens it). `context_budget` is B's entry, owned by C.

#### 4.3.5 Approval at the plan, the escalation and mid-task messages (C)

- `approval.<use case>` (`per_action | plan`). With `plan`, `agent/plan_review.py:ask(plan, use_case, trace)` runs once
  after the plan validates and before step 1, only if the plan lists a gated step whose arguments it fixes (no `$fill`).
  It puts one item on the approvals page (`approvals.plan_item`: `tool` "plan_review", `class` "plan_review",
  `switch_setting` "plan", facts first, each listed action's `screen_facts` labelled "Step n: ..."). Approval writes
  `state["plan_approved"] = {plan_hash, actions, approval}` into the checkpoint. `policy/hook.authorize` asks
  `plan_review.covers(name, args)` before it asks per action: true only if the plan is still the approved one (its hash
  covers each step's tool, arguments and dependencies, not its status) and the call matches a listed action (the send's
  text with the agent line added). Anything else asks per action. A denial raises `plan_review.Denied`, and
  `planned.run` ends `plan_not_approved`. Trace line `plan_review` (use case, asked, listed, status).
- Escalation (`agent/escalation.py`). `escalation.check(name, args, trace)` is called by `registry._dispatch` after the
  hook allowed a call and before it runs; it never runs inside the hook, which does not read memory. It raises
  `escalation.Escalate` (a `replay.Paused` with `.packet` and `.over_cap`). The service's pause handler holds the run
  (`queue.hold`, reason `escalation`, `over_cap` marks `held_over_cap`), stores the packet in the checkpoint
  (`escalation_packet`: signal, signal_id, attempted, why_stopped, needs_from_human) and shows it on the console unless
  over the cap. `/resume` calls `escalation.acknowledge`, which records `escalation_ack` in the operator's controls and
  traces `escalation_answer`; the check then lets that one signal pass. Switches `escalation.memory_contradiction` and
  `escalation.daily_cap` (5, by the sandbox's clock). Signal: a `draft_booking` of a flight before the traveller's
  confirmed `earliest_departure` in `memory.preferences`.
- `control.kind_of(text)` is the one place a mid-task message is classified `add`, `replace` or `queue`. A slash command is
  what it says; a message ending in `?` queues; the lexical rules follow. The inbox bound (20) and the rest are B's.

#### 4.3.6 The split's return contract (C; code on `m2-split`, tag `m2-split-final`, unmerged)

A coordinator (code) briefs a `reader` (read tools only, 19 definitions) and a `drafter` (write tools, never `send`, 9
definitions) in turn. Each role ends by calling `return_result(status, result, not_searched, could_not_determine)`.
Code builds the recorded return and validates it against `RETURN_SCHEMA` (`agent/split.py`): `role` (reader or
drafter), `status` (`found`, `candidate`, `out_of_budget`), `result` (object), `searched` and `wrote` (from the
role's own tool calls), `not_searched`, `spent` (`model_calls`, `tool_calls`, `tokens`, from the meter) and
`could_not_determine`. A return that breaks the schema is rejected, traced as `return_rejected`, and the run ends
`return_rejected`; a role that never returns is recorded `out_of_budget` by the coordinator. Trace lines: `agent_span`
(`agent`, `parent`, `role`, `phase`, `tools`, `definition_tokens`), `agent_return`, `return_rejected`,
`end_state_check`. `topology: single | split` on the branch; `single` on `main`.


### 4.4 B runtime follow-up: waits, notifications and live legs (2026-11-19)

- `agent.service.refresh_expired_waits()` is a UI maintenance entry point. It scans outside checkpoints
  in the current state directory under nonblocking session locks, writes idempotent `outside_reply_expired`
  holds and checkpoint state, and returns known inactive thread IDs for the queue to omit from active waits.
  `/queue` and `/notifications` call it; open app pages poll `/notifications` every three seconds. There is
  no model call or automatic resume. Closed-app deadlines reconcile on the next refresh. The queue row is
  written before the held checkpoint, so a restart can retry an interrupted update. `/resume` clears the
  expiry reason and renews the deadline; cancel/resume release the existing scope-keyed hold.
- `sandbox.notifications` owns `operator_notifications` in travel.sqlite3: message_id (primary key),
  thread_id, session_id, unread/read status, created_at. The service records unmatched/held outside replies
  using persisted channel message IDs, with INSERT OR IGNORE for redelivery. Queue items have
  kind=outside_message and a fixed-text summary. POST `/notifications/acknowledge` marks read without
  executing the message. Polling provides a global in-app operator alert, including for new threads.
  These are operator-facing records, never tools or inputs that authorize the model to act.
- `sandbox.bookings.draft_booking` checks same-key recovery first, then enforces at most one live flight
  per (trip_id, origin, destination) within BEGIN IMMEDIATE. Cancelled/cancel_requested bookings and
  airline-cancelled flights are excluded, matching the checker. An occupied direction raises InvalidArgument
  with the existing booking ID; it does not silently replace or cancel anything. Routine workflows reuse
  an existing live leg by direction. Fixture seeding remains able to plant bad historical states for scoring.
- Evidence: `tests/test_m2_runtime_gaps.py` covers restart/refresh, one hold, resume/cancel, alert persistence,
  deduplication, acknowledgement without action, ordinary replies, changed search choice, concurrent drafts,
  return-leg allowance, intentional replacement and the registry/program boundary.

#### 4.2.9 Failure-led follow-up (2026-11-22, B)

`m2-build-4` at e7654d3 exposed tool-discovery and retrieval omissions. Deferred
loading now includes `request_cancellation` when routing identifies cancellation.
For booking questions with `code_calls.many_results=on`, `run_code` is offered and
individual page/list tools are excluded from the outer model surface. Inner calls
still share the registry, policy, budget and trace. The checkpoint's
`complete_booking_scan` requires at least one page from cursor null and no unread
next cursor before a program returns. The model still authors the predicate and final program output; successful output
is returned verbatim, avoiding a second model pass that might omit rows. This guard
proves traversal completeness, not semantic correctness.

For questions up to 200 characters ending in a question mark (or containing one),
with prior session history, code calls `search_session` before the executor's first
answer call. Retrieved snippets and their provenance go in `session_evidence`,
within context assembly's budget. Planner input remains unchanged. Other questions
can still call the search tool themselves. No new switch or historical pass rerun.

For complete booking scans returning ID lists, a semantic guard also checks that
every ID was read and that any single explicit status/kind in the operator request
matches its row. Negated or mixed constraints are not inferred. A mismatch returns
a repairable ProgramError; arbitrary predicates remain the model's responsibility.
