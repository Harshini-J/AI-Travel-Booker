# Console sessions checked by hand (2026-11-18)

Four `make serve` sessions, run on the free scripted model (`make serve BACKEND=tests.fake_travel:TravelModel`,
`"model": "scripted-travel"` in every model call). They show the pages and the service working end to end; they are
not evidence of how the real model behaves. Copied from `traces/` under these names; the session ID is in each line.

| File | Session | What it shows | Lines to read |
|---|---|---|---|
| `hand-check-1-t08-approve-reply-trip.jsonl` | `s-20261118-094603-f030` | t08 with "Only draft; I require review before sending": the send waits for approval, is approved on `/approvals`, Maya answers on `/threads`, and the trip, three pending bookings and an options draft follow. A restart of `make serve` kept the session | the `approval_decision` line, then the `outside` line and the writes after it |
| `hand-check-2-remember-preference.jsonl` | `s-20261118-095051-a1e4` | `/remember SYN-TRV-0001 earliest_departure=09:00` written with operator provenance | 3 (`operator_memory_written`), 4 (the reply) |
| `hand-check-3-later-session-reads-memory.jsonl` | `s-20261118-095141-1a7a` | After a restart, a new session reads the 09:00 record (source operator, age 0) before its first model call. Also the finding behind `extra_legs`: the scripted model read "What is waiting for Maya?" as a trip request and added the 12:30 flights beside the 07:05 ones on her trip | 10 (`memory_recall`), 20 (first `model_call`) |
| `hand-check-4-approval-screen.jsonl` | `s-20261118-095925-ca86` | The approval screen's session: one `send/reply_to_correspondent` ask, approved after 34.5 s in the queue (`travel.py --asks` counts it once, not as its 3 policy decisions) | 23 (`policy_decision`), 25 (`execution_paused`), 28 (`approval_decision`) |
