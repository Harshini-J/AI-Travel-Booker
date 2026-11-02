# Person B validation — historical 2026-10-27 snapshot

Current verification: see `M1-final-review.md` (2026-11-01). The dated
pending lists below are historical and do not supersede that review.

- Final full suite in the actual checkout: 321 tests passed (41.627s).
- Targeted tests before final full verification: 35 passed (8.692s).
- The actual make app command started on localhost with isolated synthetic data
  and a free model; /, /console, /traces, /threads and /pending returned HTTP 200.
  The temporary server was then stopped; existing app data was not reset.
- All four harness.check checks pass: one entry path, switch recording, task formats, ledger structure.
- Seven tasks run through the real service and sandbox checks with a free scripted
  model, plus plan-off rebooking, never-stops, and all-tool bad-argument diagnostics.
- Tests do not establish Gemini quality. No live Gemini run, baseline, improvement
  pass or API-measured definition-token result has been produced by B's work.
- A temporary isolated environment installed the repository's requirements; no
  system Python or existing assignment environment was modified.

Commands: make test; make check (or use PY=/path/to/environment/bin/python).
The key is expected in GEMINI_API_KEY. Both assignment configurations reference
that variable; no stored key was found. Do not paste credentials into chat or Git.

Known limit: wall/token budgets check call boundaries; an in-flight model request
can finish after the wall limit. No more tool work starts after that limit is seen.
Review gate-4 assumptions and provider strict behavior before a submission claim.

## Live verification update — 2026-10-27

The locally saved key works and remains excluded from Git. Connection test: two
calls, 165 prompt tokens and 14 output tokens, approximately $0.0000845; Gemini
requested the echo tool. The tool-surface script made three calls:
first-draft overhead 2,229 input tokens, rewritten overhead 3,451 (difference
1,222). See docs/evidence/tool-surface.json. This measures cost, not quality.

One live development run initially failed: b-live-dev-omar_request-s01-7a62d9.
The extractor guessed ORD as both origin and destination. Ordinary development
fix: supply existing-trip route/date context and reject equal-airport trip routes.
One rerun passed: b-live-dev-context-omar_request-s01-c90272, 914 total tokens,
approximately $0.0005, 1.59 seconds. Both records/traces are retained in results/.
These are dirty-working-tree development runs, not baseline or pass evidence.
Seven targeted routing/integration tests pass after the fix; all four project
checks pass. The earlier full suite passed 321 tests; two router tests are new.

Still pending: broader live agent/planner/critique checks, strict-mode enforcement
verification, team review of economic assumptions, baseline and the improvement
pass. One passing development case is not a reliability estimate.
