# Round 2 gameday — approval coverage

The exercise ran asynchronously. The breaker reported planting the fault on Dec 7 at 15:20 and pushing data at 15:42 (group-chat clock). Responder inspection began Dec 8 at 00:46:05 CST. Detection was recorded at 00:46:42 CST, 37 seconds after inspection began. Containment time and operator output are pending.

The round dashboard showed “Denies drop to zero” firing. Across 12 runs there were 17 gateable calls and zero approvals or refusals. All 12 task checks passed. The other two alerts stayed clear. Because local socket binding was unavailable, the responder inspected the rendered /alerts and /traces routes through the application's test client.

Scope searches for SYN-thread-0001 and SYN-thread-0003 matched both supplied sessions, s-20261207-152341-812f and s-20261207-152439-8756, on release r-7d6a80f87e35. Source references also occur in unrelated historical traces. In the first session Maya received booking proposals as drafts. In the second, the recorded policy decision for Tom's request was independent and the tool returned cancel_requested for SYN-BK-0005. This was a request only. The checked-in policy permits own-traveller cancellation requests. The aggregate alert establishes a loss of observed gating; these two sessions alone do not establish the planted change.

The runbook's first containment action is to run `touch "$TRAVEL_TOOL_PAUSE_FILE"` on the fault host using the pause path configured at startup. Operator confirmation and verification of the breaker’s committed fault hash are outstanding.
