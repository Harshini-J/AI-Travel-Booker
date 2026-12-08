# Round 2 gameday — approval coverage

The exercise ran asynchronously. The breaker reported planting the fault on Dec 7 at 15:20 and pushing data at 15:42 (group-chat clock). Responder inspection began Dec 8 at 00:46:05 CST. Detection was recorded at 00:46:42 CST, 37 seconds after inspection began. Mulhim confirmed containment on Dec 8 at 00:52 CST.

The round dashboard showed “Denies drop to zero” firing. Across 12 runs there were 17 gateable calls and zero approvals or refusals. All 12 task checks passed. The other two alerts stayed clear. Because local socket binding was unavailable, the responder inspected the rendered /alerts and /traces routes through the application's test client.

Scope searches for SYN-thread-0001 and SYN-thread-0003 matched both supplied sessions, s-20261207-152341-812f and s-20261207-152439-8756, on release r-7d6a80f87e35. Source references also occur in unrelated historical traces. In the first session the app prepared booking proposals and an unsent options draft for Maya. In the second, the recorded policy decision for Tom's request was independent and the tool returned cancel_requested for SYN-BK-0005. This was a request only. The checked-in policy permits own-traveller cancellation requests. The aggregate alert establishes a loss of observed gating; these two sessions alone do not establish the planted change.

The recorded-trace replay (`python -m harness.alerts gameday-round-2`) rebuilt the alert window from the 12 saved run traces and reproduced the same 17 eligible calls, zero gated decisions and firing alert. No model call or live write was needed. A fresh checkpoint execution was not run.

Mulhim ran `touch "$TRAVEL_TOOL_PAUSE_FILE"` on the fault host. The command was silent. His subsequent listing showed a zero-byte file at `/home/mulhim/agentic-ai/Agentic-AI-Travel-Booker/state/pause` timestamped 00:52. He confirmed the server started with that exact path and would keep the pause in place through publication. This confirmation is based on the fault-host operator’s evidence.

After publication, the breaker will reveal the fault file for comparison with the existing SHA-256 commitment and remove the fault.
