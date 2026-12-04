# Jess’s presentation planning notes · December 1

**Suggested demo.** Walk through scenario 19. Maya asks for a round trip and hotel. After the first search, the supplier raises the outbound fare to $950. Show the search result followed by the final sandbox records. The check requires zero stale options or bookings, two pending flights and one pending hotel. Emphasize that these are drafts. This gives the audience a concrete way to judge the agent’s answer.

| Scenario | Evidence for the presentation |
|---|---|
| 16 · Cabin policy | Cabin on the drafted flight |
| 17 · Unexpected passenger | Plan revision before replacements for all four affected trips |
| 18 · Long case | Answer checked against stored bookings |
| 19 · Changed fare | Revised itinerary and absence of stale selections |
| 20 · Restart | One remaining write after resume and one question across a conversation restart |
| 21 · Stale memory | Current JFK profile supersedes SFO on both flight legs |

**What we can say today.** Five unusual-case scenarios each passed three scripted sweeps at commit 5456eea. The fifteen records and traces are in results/_free/final-jess-dev/. Scenario 20 has separate [restart evidence](../evidence/final-scenario-20.md). Model reliability on the final build still needs measurement.

**Meeting decision.** Pick the demo and agree on the task set, frozen configuration and sweep count before approving model spend. Section 6 has a [draft trust-boundary inventory](trust-boundaries.md). Deployment verification and the final recording are open.

**Credits.** Jess owns this evaluation workstream. Scenario 17 builds on Mulhim’s M2 fixture. Scenario 20 uses Harshini’s tests of Jess’s recovery implementation. Codex implemented and tested development changes and drafted these notes for Jess’s review.
