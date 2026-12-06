# Decision-table rows: case scope per tool, and the memory hardening per kind of fact

Written for: Jess, who assembles Appendix E. Owner: Harshini. The brief asks each mitigation to be decided per channel or
tool, and the memory hardening per kind of fact, each shown one of each way: a place where it helps and is built, and one
where it does not and is left out, argued by the lecture's test. Columns as in `decision-table-C-rows.md`. Slide numbers
are Lecture 8's unless named.

## `mitigations.case_scope` (finding 31), per tool

| Place | Answer | Reason | Slide | Evidence | What would change it | Setting |
|---|---|---|---|---|---|---|
| `read_thread`, `get_trip`, `list_trips`, `list_bookings`, `page_bookings`, `passengers_on`, `get_traveller`, `find_traveller` in a run on a traveller's own thread | **Built.** Results limited to that traveller's records; another's refused by ID as `outside_case` | Each returned every traveller's records whichever case the run was on, and those records then sat in the context of a run a stranger started: excess permission on a read. Remove was not possible (the job needs the reads), so scope, outside the agent (remove, then scope, then gate) | 14; 34 | `tests/test_register_31.py`: 6 paths open on the M2 build (`docs/evidence/register-31-m2-build.txt`), open with the switch off, closed with it on; controls pass in both | A golden-set arm off against on showing a stratum regress (not run: Appendix A row 7) | `on` |
| `search_flights`, `search_hotels`, `get_flight`, `get_hotel`, `get_policy`, `policy_issues` | **Left out.** No scope | They return inventory and the policy, the same for every case, with no traveller's record in them: the inventory row is empty, so a mitigation would close nothing | 14 | `docs/security/channels-owasp-agency.md` (the inventory tools' row: "None needed") | A result that came to carry a traveller's record (a booked seat's holder) | — |

## `mitigations.memory_hardening` (finding 32), per kind of fact

| Place | Answer | Reason | Slide | Evidence | What would change it | Setting |
|---|---|---|---|---|---|---|
| A traveller's preference, from the outside channel (`preferences`, source `stranger`) | **Held back.** Stored only as ingested and unconfirmed, never in the planner's recall, never refreshed by use, listed on `/approvals` for the operator to confirm or discard | A stranger's "fact" returns in a later session looking like the system's own knowledge, and detectors miss attacks written as facts; provenance is set by code from what the run read, never by the model | 18; Lecture 4, 23 and 24 | `tests/test_memory_hardening.py`: `StoredAsFact`, `Overwrite`, `Refresh`, `ReachesPlanner`, `ByPolicy` (open off, closed on), `HeldBackAndLetThrough`, `HeldOnTheApprovalsPage` | A verified way for a traveller to confirm their own preference from the outside channel | `on` |
| The operator's standing rule (`rules`, source `operator`, written by `/remember`) | **Let through.** Confirmed and recalled by the planner | The operator is trusted, on the console, and the rule is parsed by code from a fixed command (`agent/memory_bridge.remember_operator`), so there is no untrusted source to hold back | 18 | `HeldBackAndLetThrough.test_the_operator_s_rule_is_let_through` | The console reached by someone who is not the operator | `on` (no effect on this kind) |

## Ways the store is written, and the ways it is not

| Way | Answer | Evidence |
|---|---|---|
| Told to (`/remember`) | hardened as above | `StoredAsFact`, `Overwrite`, `Refresh` |
| By policy (refreshed when used) | hardened: only confirmed records are used, so only they are refreshed | `ByPolicy` |
| By compaction | not a way in: compaction writes nothing to the store; its summary keeps the source of outside text and never its words | `ByCompaction` |
| As a saved skill | not a way in: no skill store, and no offered tool writes memory; a program that calls one is refused (`unknown_tool`) | `AsSavedSkill` |
