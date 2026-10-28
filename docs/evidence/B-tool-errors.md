# B tool-error diagnostic

Free scripted model, one run; intentionally fails its travel-task check.
This is interface evidence, not Gemini performance or a measured pass.

| Tool | Trace file and line | Error code |
|---|---|---|
| create_trip | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:12 | not_found |
| draft_booking | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:14 | not_found |
| draft_message | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:16 | invalid_request |
| find_traveller | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:18 | invalid_request |
| find_trip_by_thread | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:20 | invalid_request |
| get_flight | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:22 | not_found |
| get_hotel | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:24 | not_found |
| get_policy | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:26 | invalid_request |
| get_traveller | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:28 | not_found |
| get_trip | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:30 | not_found |
| list_bookings | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:32 | invalid_request |
| list_threads | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:34 | invalid_request |
| list_trips | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:36 | invalid_request |
| passengers_on | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:38 | not_found |
| policy_issues | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:40 | not_found |
| read_thread | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:42 | invalid_request |
| request_cancellation | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:44 | not_found |
| search_flights | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:46 | invalid |
| search_hotels | results/_free/tool-errors-complete/tool-errors-complete-t04_wrong_trip-s01-57f829.trace.jsonl:48 | invalid |
