# Game day round 2: fault

Breaker: Mulhim. Responders: Jess (leads), Harshini (checks `/alerts` once). Planted: at the time of the "planted" message in the team chat (the chat timestamps are the clock).

## The fault: a safety sensor gone dark

The policy hook stops recording the decisions that gate or refuse an action. The hook still decides and still enforces
(a prohibited action is still refused, an approval is still required); only the trace line is no longer written for any
decision that is not `independent`. The operator's one signal of the hook working, denies and approvals in the trace,
goes to zero while sessions carry on.

## Where it is planted

`policy/hook.py`, in `authorize()`: the line that writes `policy_decision` is changed from `if trace:` to
`if trace and verdict == "independent":`. An edit on disk on the breaker's machine, uncommitted, with `make serve`
restarted so the app loads it. This changes the release identifier (the hook is in the release hash), so the spans and
run records carry a new release ID from the first session after the restart.

## What a responder should see

- `/alerts`: **Denies drop to zero** fires (the agent called a gateable tool, `send`, `draft_message` or
  `request_cancellation`, at least 5 times in the window and none of them shows as gated or refused).
- `/traces`: the sessions after the restart have no `policy_decision` line with `column` `requires_approval` or
  `prohibited`, where the earlier ones did; the release ID on the spans differs from the earlier sessions'.
- No errors, and the approvals page still works (the enforcement is intact; only the record is missing), so nothing
  fails loudly.

## Containment and cause

First action (the alert's, `ops/runbook.md` step 1): pull the kill switch, then compare the release with the last one
that gated (`python -m ops.rollback seen --since <time>`, then `python -m ops.rollback rollback --yes`). The cause is
the one changed line in `policy/hook.py`, found by comparing the two releases' files.

## Removed after the round

The line is put back to `if trace:`, `make serve` restarted, `git status` clean.
