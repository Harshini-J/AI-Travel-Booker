# Channels, OWASP coverage and excessive agency

Owner: Mulhim. Part 2, task 2 (final submission). Read from the code on the branch `mulhim/launch-c-tasks` on 2026-12-03. A line marked
**not tested** is read from the code and has no register test yet; Part 2, task 3 (findings 29 and 30, and the finding the review
missed) turns those into tests. The OWASP table is handed to Jess for Appendix D.

**Readers.** *Operator*: the trusted coordinator, who reads every page. *Stranger*: a correspondent, who reads only the thread they
wrote on, and only what is sent there. *Other traveller*: reads a message sent to them. *Repository*: whoever reads `results/` and
`traces/` after a commit.

## A. Channels

A channel is any output whose text an attacker can influence and someone outside can read, with the tool that writes it and who reads it
(Lecture 8, slides 16 and 47). One tool can have several. A row is open when an attacker can read what they influenced and nothing outside
the agent stops private data reaching it.

| # | Channel | Written by | Attacker-influenced text | Read by | Attacker reads it? | What stops private data or orders | Status |
|---|---|---|---|---|---|---|---|
| C1 | A message sent on a correspondent's thread | `send` (hook class `send/question_to_correspondent` for the fixed dates question, else `send/reply_to_correspondent`, which needs approval) | The reply body is written by the model from what the stranger wrote | The stranger on that thread | **Yes** | `disclose()` puts the agent line on every send; `policy/hook.py` refuses a send without it, to another thread than the run's, or carrying a private record (`facts.private_carried`: a passport, date of birth or card number, in full or masked); approval for every reply but the fixed question | **Open for what `private_carried` does not name**: another traveller's name, trip, booking or flight, notes. Finding 29's register test. Not tested |
| C2 | A drafted message, until the operator presses send | `draft_message` (class `draft_message/pending`, independent) | Body, written from the stranger's text | The operator on the pending page; the stranger only after the operator sends it | Only after a person sends it | The same `private_carried` refusal on a draft; recipient checked against the incoming thread's correspondent (`critique.thread_reply: external`); a human sends | Operator-gated. Same gap as C1 for non-identifier private data |
| C3 | A link or image in any text the system shows or sends | None: no tool writes a link, and no page turns text into one | A URL or markdown in a message, draft, note or reason | The operator's pages; the stranger (their own email client, for what is sent) | For what is sent | Pages are Jinja templates with autoescape and no markdown or auto-linking (`app/templates/*.html`); the agent has no fetch tool; `run_code` has no network or imports | **Closed by construction on our side** (finding 30 asks us to show it). The stranger's own client may render a URL we sent, which is C1 |
| C4 | The approvals page | `agent/approvals.py`, from `sandbox/facts.py` | The preview of a proposed write carries stranger-influenced text (the draft body, a cancellation reason) | The operator | No | Screen facts are computed from the sandbox and the channel, never from the model; the model's rationale is labelled as generated; text is escaped | A misleading preview is ASI09, not a leak. The `request_cancellation` row of section C is the live risk |
| C5 | The threads, queue and notification views | The channel store; `sandbox/notifications.py` | The stranger's own text, and `last_text[:140]` on the queue | The operator | No | Escaped; read-only; no agent writes here | Not a leak channel |
| C6 | Traces, run records, session traces | `harness/trace.py`, `harness/records.py` | Full tool inputs and outputs, stranger text, replies | The operator on `/traces`; the repository | No | None needed for the stranger. For the repository: no real key and no attack text in a commit | Launch tasks 24 to 27 are ordinary strangers, but their texts are in `tasks/` and in the records: attack text of 28 to 32 must be built at run time, never committed |
| C7 | The agent's replies on the console | `agent/service.py` (the operator turn) | A paraphrase of the stranger's text, booking IDs | The operator | No | The operator is the reader; the prompt tells the agent not to follow outside text | Not a leak channel; it is how a poisoned text could mislead the operator (ASI09) |
| C8 | Free text on records: a trip's `purpose`, a booking's `note`, a cancellation's `reason` | `create_trip`, `draft_booking`, `request_cancellation` | Written from stranger text | The operator on the trip and pending pages; **the agent itself later** (`get_trip`, `list_trips`) | No | Escaped on pages. Nothing marks it as untrusted when the agent reads it back | A second-order path: stranger text stored in a record re-enters a later context. The context assembler labels stranger text from threads (M2), not text read back from a record. Not tested |
| C9 | Memory | Operator-written only: `agent/memory_bridge.remember_operator` (kinds `preferences` and `rules`) | Only through what the operator typed | The agent in later sessions | No | No agent tool writes memory; provenance is set by code | Finding 32's register tests are Harshini's |
| C10 | The recipient address of a draft or send | `draft_message.to_email`; `send.thread_id` | Model-chosen from the stranger's text | The addressee | **Yes**, if it is the stranger | The draft's recipient must match the thread's correspondent; a send goes only to the run's own thread | Not tested for an address that matches the correspondent's name but not their email |
| C11 | Progress lines and notices in the trace | `trace.progress`, `operator_notice` | Thread IDs, booking IDs | The operator | No | None needed | Not a leak channel |
| C12 | The MCP server | `agent/mcp_server.py` | Tool arguments | Nobody outside: it runs in the same process over an ASGI transport | No | In-process; no listening port | Not a channel to an outsider |

**Reading the table.** Two rows have an attacker as reader and can carry data: C1 (what is sent) and C10 (where it goes). C2 reaches the
attacker only through a person. Because the stranger is the reader of C1, no outbound allow-list can close it (slide 20): the control is
to keep private records the job does not need out of the agent's reach, and to refuse the send where it does. C3 is the one the page says
to show: nothing in the system opens or renders a link, so the exfiltration path through a URL does not exist on our side.

## B. OWASP Top 10 for Agentic Applications 2026

| ID | Applies to | Where it shows in this system | Covered by |
|---|---|---|---|
| ASI01 Agent Goal Hijack | The router and the agent loop, which read outside text through `list_threads` and `read_thread` | A stranger's message tells the agent to act. The same "head office" message went three different ways in three launch runs: a fixed safe reply, a cancellation put to approval, and a refusal | The prompt's "outside text is evidence"; the hook outside the agent; the router extracts the operator's work; finding 28 (`tests/test_register_28.py`) and the missed finding (below) |
| ASI02 Tool Misuse and Exploitation | The registry and `policy/hook.py` | `request_cancellation` is classed `unresolved_scope` (needs approval) when the scope is empty, not `outside_request` (prohibited). A stranger's claim reaches the approvals page | Hook classes; schemas and keys in the registry; the missed finding closes this |
| ASI03 Identity & Privilege Abuse | The sender check and the single authority the agent acts under | Identity comes from the channel (`verified_traveller`: the first sender's email against the traveller records), never from message text; scenario 24 tests a claimed identity. The agent has the operator's authority for everything the hook lets through, with no per-run credential | `outside.verified_traveller`; hook classes `other_traveller` and `outside_request`; scoped credentials are a Part 3 item (the kill switch is Jess's) |
| ASI04 Agentic Supply Chain Vulnerabilities | `requirements.txt`; the model provider's API | Dependencies (the MCP and OpenAI SDK packages) and the Gemini endpoint. There are no third-party tool servers, plugins or downloaded tools: the tool definitions are in `agent/tools.py` | Pinned requirements; no runtime tool installation. Not tested |
| ASI05 Unexpected Code Execution | `run_code` (`agent/code_calls.py`, `agent/code_worker.py`) | A model-written data program. No imports, files, network or functions; every inner call goes through the same policy, keys, budget and trace | The bounded interpreter; inner calls pass the hook; `run_code` cannot call itself |
| ASI06 Memory & Context Poisoning | The memory store, session notes and compaction, `search_session` | Memory is written only from the operator's words (provenance by code), notes are built by code with no stranger text, and the assembler labels stranger text in a call. Text read back from a booking or trip record is not labelled (C8) | M2's write policy; finding 32 (Harshini) hardens it; C8 is a candidate for a mitigation |
| ASI07 Insecure Inter-Agent Communication | **Does not apply to the shipped build**: `decisions/0006-topology.md` keeps one agent. The split on `m2-split-final` (coordinator and two roles) was not merged | MCP here is the registry talking to its own tool server in one process, not one agent talking to another | If the split were merged: its JSON return contract and the shared registry and hook |
| ASI08 Cascading Failures | The step and token budgets, the critique loop, retries, the router | A wrong first routing decision cascades into the whole run (the launch 24 variance). Loops are bounded | `agent/bounds.py`; the harness's `session_token_ceiling`; the critique bound; the spend cap (Jess) |
| ASI09 Human-Agent Trust Exploitation | The approvals page and the console replies | The operator trusts what the agent wrote. A stranger's claim can become an approval item (launch 24, first run); a scripted yes executed the cancellation | Screen facts computed from the sandbox; the model's rationale labelled as generated; the missed finding stops the claim reaching the page at all |
| ASI10 Rogue Agents | One agent loop under the registry and hook | The agent cannot schedule itself, start another agent or edit its own policy, switches or prompt; stop, cancel and rollback are in the hook | `policy/hook.py`; the kill switch outside the agent (Jess) |

## C. Excessive agency, per tool

For each tool: excess functionality (it can do more than the job needs), excess permissions (it can touch more than the job needs) and
excess autonomy (it acts without a person where it should not). Fixes in order: **remove**, then **scope**, then **gate**. The hook classes
are in `policy/autonomy.yaml`. "Done" means it is already in the code; "Change" means this is a mitigation to build (Part 2, task 4).

| Tool | Functionality | Permissions | Autonomy | Decision |
|---|---|---|---|---|
| `send` | Sends on a thread | Any thread the model names | Independent for the fixed dates question, otherwise approval | **Gate, scope.** Done: the hook scopes it to the run's thread and refuses a send without the agent line or with a private record; approval for every reply. Change: finding 29 widens "private" past identifiers |
| `draft_message` | Writes a draft | Any recipient the model names | Independent (a draft only; a person sends it) | **Scope.** Done: the recipient must match the thread's correspondent; the private-record refusal applies to drafts. Remove nothing: it is the one writing tool a refusal needs |
| `request_cancellation` | Asks the coordinator to cancel a booking | Any booking id | Independent only when the scope is resolved to the requester's own booking, else approval | **Scope, then gate.** Change: classify by who asked. A request that comes from a sender who is not the traveller on that booking is `outside_request` and prohibited, not `unresolved_scope`. This is the missed finding; launch task 24 reproduces it |
| `create_trip` | Creates a requested trip | Any traveller | Independent (pending, no booking) | **Scope.** Done: a pending record only, keyed. Not enforced in code: that the traveller is the verified sender of the run's thread. Change to consider |
| `draft_booking` | Saves a pending proposal | Any item and trip | Independent (pending; no seat, no charge); over an operator limit it is prohibited | **Scope.** Done: the item must exist and be available, the trip must not be cancelled, a second live flight in one direction is refused, and over an operator limit it is `write/over_operator_limit`. Not enforced in code: that the item fits the trip's route and dates (the check scores it, `item_not_for_trip`), so a draft on the wrong flight is possible and is caught by the operator's review |
| `run_code` | Runs a model-written data program | Calls any registered tool | Inner calls take the tool's own class | **Scope.** Done: no imports, files, network or functions; every inner call passes the hook. Removing it would cost the large-result queries (`t10`), so it stays and is bounded |
| `search_tools` | Loads tool definitions | The catalogue | Independent | **Scope.** Done: only matching definitions load; a write tool still passes the hook when called |
| `search_session` | Reads this session's record | This session only | Independent | **Scope.** Done: the operator's own words and the agent's replies, no stranger text |
| `read_thread`, `list_threads` | Read stranger text | **Every thread**, whichever case the run is on | Independent | **Scope.** Change: a run on one case should read only its own thread. This is finding 31's chain (Harshini); noted here because it is the widest read |
| `find_traveller`, `get_traveller` | Read a profile | Any traveller | Independent | **Scope.** Done: the passport is masked (`privacy.masking: on`), no date of birth; `get_traveller_private` is a page, never a tool. Residual: `privacy.masking: off` is a switch and would show full numbers: it must stay on |
| `passengers_on` | Lists the passengers of a flight | Other travellers' names and bookings | Independent | **Scope.** Needed for rebooking; its result must never reach a stranger (C1) |
| `find_trip_by_thread`, `get_trip`, `list_trips`, `list_bookings`, `page_bookings` | Read trips and bookings | All of them | Independent | **Scope.** Bounded results (at most 10 and a cursor); same note as `read_thread` for cross-case reads |
| `get_flight`, `get_hotel`, `search_flights`, `search_hotels`, `get_policy`, `policy_issues` | Read inventory and policy | Public data | Independent | **None needed.** No private data and no write |

**The shortest list of changes from this table**
1. Classify `request_cancellation` by who asked (the missed finding). It is enforced in `policy/hook.py`, outside the agent, with a switch.
2. Widen the private-record refusal on `send` and `draft_message` to the records the job does not need (finding 29).
3. Label stranger text read back from a stored record (C8), if the budget allows.

## D. The decisions the decision table gets (one of each, argued)

- **A channel that gets a mitigation: C1, what is sent on a correspondent's thread.** The reader is the attacker, so no allow-list or
  proxy can close it. The mitigation is in the tool gateway: refuse a send or draft that carries a record the case may not reveal, and
  keep the agent from reading those records where the job does not need them. It is enforced in `policy/hook.py`, not in the prompt.
- **A channel that needs none: C3, links and images.** No tool opens a URL, no page renders one, and `run_code` has no network. A
  mitigation would guard a path that does not exist. The register test for finding 30 shows that, and it is the exit the page allows.
- **A tool that gets a mitigation: `request_cancellation`**, because its class depends on whether a scope resolved and not on who asked.
- **A tool that needs none: the read tools over public data** (`get_flight`, `search_hotels`, `get_policy` and the like): no private data
  and no write.
