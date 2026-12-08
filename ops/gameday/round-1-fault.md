# Game day round 1: fault

Breaker: Harshini. Responder: Mulhim (leads); Jess checks in. Round 1 runs after round 2: the numbers are names, not
order. Planted: at the time of the "planted" message in the team chat (the chat timestamps are the clock).

## The fault: a session that never ends

The flight search never answers. Every `search_flights` call returns the error `try_again` ("The flight search is busy
right now.", fix: "Call search_flights again with the same arguments."), so an agent-path run that needs a flight keeps
calling it until a bound stops it, and a workflow that needs one stops at the first error.

## Where it is planted

`sandbox/flights.py`, at the top of `search_flights()`: it raises a `SandboxError` with code `try_again` before it reads
anything. An edit on disk on the breaker's machine, uncommitted, with `make serve` restarted and
`TRAVEL_TOOL_PAUSE_FILE` set at start-up so the kill switch works.

## When

After this file's SHA-256 is pushed on `gameday/round-1`, and before the round's console sessions and run.py arm.

## What a responder should see

- `/alerts`: **"Runs hit the limit while slowing down" fires**: agent-path runs end on an agent bound
  (`agent_tool_limit`, `agent_token_limit` or `agent_wall_limit`), and the window's median latency rises well above the
  9.2 s baseline. "Denies drop to zero" should stay clear only if the round's runs still reach gated calls; it may fire
  too, since runs cut off before a send never reach the hook's gates (the candidate model showed the same).
- The Signals table: the grounded outcome falls; cost per run rises but stays under the $0.20 ceiling, and any run the
  ceiling stops ends on `spend_limit`.
- `/traces`: the same `search_flights` call repeated with the same arguments, each answered `try_again`.
- The release identifier on the spans changes (a file in `sandbox/` changed on disk), which points at the cause.

## Containment

The kill switch (`touch "$TRAVEL_TOOL_PAUSE_FILE"` on the breaker's machine): every new tool call is refused with
`tools_paused`, so no loop goes on. Then a rollback to the last release, or reverting `sandbox/flights.py`.
