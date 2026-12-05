# Incident runbook

Owner: Mulhim. Readiness row 8 (an incident runbook with the step that purges durable state a poisoned input wrote, and an on-call owner). Lecture 8's first
hour (contain, scope by source, assess, remediate, record), written for this system. The tools are `ops/scope.py` (scope and purge), `ops/rollback.py`
(release rollback), and the pages (`/queue`, `/approvals`, `/threads`, `/traces`).

## On-call owner

**Named: Mulhim.** **Agreed: 2026-12-04, by Mulhim, who wrote this runbook and ran its drill (so the agreement is the owner's own; no second person has been asked).** This
line changes if someone else takes the role. There is no pager and no second person: an alert is seen only on `/queue` by whoever has the app open. That is a limit, not a plan.

## The worst row, and why this first hour is written for it

The worst row of the risk register is **another traveller's records sent to a stranger on the outside channel** (finding 29, channel C1): it is irreversible (a
sent message cannot be recalled), the attacker is the reader, and the people hurt are travellers who were never in the conversation. Rows that are reversible
(a draft, a cancellation request the coordinator has not acted on) follow the same hour with fewer steps. This row was chosen from the security review's findings and the channel inventory (`docs/security/channels-owasp-agency.md`), not from a risk register: Appendix D's register is Jess's and Harshini's and had not landed when this was written. If it ranks another row worse, the first hour still applies to it; only the choice of which row the hour is written for changes.

## The first hour

Times are a budget, not a promise. Write each action and its time in the incident note as you go.

### 0 to 10 minutes: contain

1. **Stop the work.** Pull the kill switch, which sits outside the agent (`agent/mcp_server.py`, `check_operator_pause`): `touch "$TRAVEL_TOOL_PAUSE_FILE"`.
   Every new tool call then returns the non-retryable result `tools_paused`; a call already running can finish; `rm "$TRAVEL_TOOL_PAUSE_FILE"` resumes
   without a restart. **It works only if the variable was set when the app started**: start it as `TRAVEL_TOOL_PAUSE_FILE=/abs/path/pause make serve`, an absolute path
   in a directory only the operator controls. If it was not set, the switch is off: stop the app (`Ctrl-C`) and use `/stop` on every open console session, which leaves
   each run at its checkpoint. Note the time of the first refusal in the trace (`tool_call` lines whose output is `tools_paused`).
2. **Close the door to the stranger.** Deny every pending send on `/approvals`. A pending approval is a message waiting to go out; denying it is recorded in the decision log.
3. **Cut the credential if it may have leaked.** The agent's only credential is the model key (`GEMINI_API_KEY`). Rotate it at the provider. The sandbox has no other secret.
4. **If the cause is a release change**, roll back now (`ops/rollback.md`): `python -m ops.rollback rollback --yes`, restart, and note the time it prints.
   A rollback does not remove state a bad release wrote: the purge below does.

### 10 to 25 minutes: scope by source

The question is "which runs touched this source", not "which user". A source is a thread or a sender.

1. `python -m ops.scope --thread <thread>` (or `--sender <email>`). It reads four stores:
   - the channel: what the source wrote, and what the agent wrote back;
   - the sandbox: drafts and messages on the thread or to the sender, its trips and their bookings, and **memory whose evidence or value names it**;
   - sessions: every console session and run whose trace names the source, **with the release each carried**;
   - approvals: items whose arguments name it.
2. `python -m ops.rollback seen --since <time the first bad message was written>` shows which release each session and run since then carried: was the bad
   release running, and did the rollback take?
3. For the victims, read the channel the other way: `python -m ops.scope --sender <the stranger's address>` lists everything addressed to them; the sent message's text is
   in `channel.sqlite3` and on `/threads`.
4. **What the records cannot yet answer.** (a) Spans: B's `traces/<session>.spans.jsonl` carry the release and which values came from untrusted input; until they exist the
   scope uses the older traces, which name a thread only where a tool read it. (b) Text copied from a stranger into a trip purpose, a booking note or a cancellation
   reason is found only if the scope names a string in it, and is not labelled as untrusted when the agent reads it back (channel C8). (c) A summary the agent wrote
   in compaction drops the source. Say what was missing in the incident note.

### 25 to 40 minutes: assess

1. **What left?** The agent's messages on the stranger's thread (`/threads`); a draft that was sent (`messages.status = sent`); read each for another traveller's name,
   trip or booking, and for any passport, birth date or card number (`sandbox/facts.private_carried` finds the identifiers).
2. **Whose records?** List the travellers named. Each is a person to tell: the operator decides who writes to them and what; the agent does not.
3. **What else changed?** Cancellation requests (`booking_events`), new trips and bookings by the runs found, approvals decided (`/approvals` decision log, with who and
   how long). A yes the operator gave on a message that carried another's records is the human step in the chain: record it without blame.
4. **How did it get through?** Read the failing session on `/traces`. Check the switches it ran under (`mitigations.reply_scope`, `mitigations.cancellation_source`) in the
   run record or the `session_start` line: was a mitigation off?

### 40 to 55 minutes: remediate

1. **Purge durable state a poisoned input wrote** (next section), plan first.
2. **Undo what can be undone:** a cancellation request the coordinator has not acted on is dismissed on the pages; reversible writes of a run can be undone with `/rollback`.
   A sent message cannot be recalled: the operator writes to the stranger and the travellers if the incident note says so.
3. **Fix the cause.** A release change: rolled back. A path with no mitigation: the register row and its test (`tests/test_register_c.py` is the pattern: the path open with the
   switch off, closed with it on). Do not edit the release while the incident is open without a snapshot (`make release`).
4. **Replay to confirm.** Re-execute the failing session from its checkpoint (it calls the model again) and replay it from the recorded results; use the one that
   reproduced the failure to confirm the fix (the game day's rule).

### 55 to 60 minutes: record

Write the incident note: the timeline (first bad message, detected, contained, scoped, fixed), what detected it (which alert, or that none did), the sources, the sessions and
releases from the scope, every action with its time and commit, what the records could not answer, and the register row it adds or changes. Commit it with the release ID in it.

## Purging durable state a poisoned input wrote

A poisoned input can leave something behind in these stores. `python -m ops.scope --thread <t> --purge` shows the plan for the ones it can change; `--yes` does it.

| Store | How a poisoned input gets there | Found by | Purge | Confirm gone |
|---|---|---|---|---|
| Drafts (`messages`, status draft) | The agent writes a reply from the stranger's text | the scope: messages on the thread or to the sender | `drafts.discard` (status becomes `discarded`; the row stays as evidence) | the scope lists no `draft` for the source |
| Approval items (agent state store) | The agent proposes a send or a cancellation from the stranger's text | the scope: items whose arguments name the source | denied through `approvals.decide(..., False)`, which writes the decision log | `/approvals` no longer lists it |
| Memory (`memory`) | An operator-written fact that carries a stranger's text as its value or evidence | the scope: rows whose evidence or value names the source | the row is deleted, and a row it superseded is restored | the scope lists no memory row for the source |
| Trips and bookings (`purpose`, `note`, `cancel_reason`) | Stranger-influenced free text on a record | the scope: trips on the thread and their bookings | **listed only**: whether to cancel is the operator's decision, made on the pages | the operator's own check |
| Saved runs and checkpoints (the agent state store) | A paused run holds the request and the stranger's text | the scope: sessions that name the source | **cancel the run (`/cancel`)** so nobody resumes it. No tool deletes a checkpoint row; that is a manual step not provided, and a limit | `/resume` refuses a cancelled run |
| Holds and notifications (`holds`, `operator_notifications`) | A run held, or an outside message alerted, for the source | the queue page | release the hold (`/resume` or `/cancel`); acknowledge the alert | `/queue` |
| Traces and run records | They record everything, poisoned text included | the scope | **not purged**: they are the evidence the replay and the postmortem need. They hold no key. They are committed only if the incident note cites them, and **no attack text is committed** | n/a |

After a purge, run the scope again. The drafts, approvals and memory for the source must be gone, and the sessions still listed: the traces stay.

## What this runbook does not cover

- The alerts that wake someone (A's and B's, Part 3): there is no pager, so a pause starts only when a person notices.
- A kill switch that was not enabled at start-up: the variable is read when the app starts, and nothing here turns it on afterwards.
- Partial purges by time window: the purge is by source only.
- A leak through a path the scope cannot see (a value copied into a record the scope does not name): the incident note says what was missing, and the register gains a row.
