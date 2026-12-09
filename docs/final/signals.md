# Signals and the spend ceiling

Owner: Harshini. Part 3. The code is `harness/signals.py`; the signals are shown at the top of the `/alerts` page (the
console sessions, or any arm in `results/`), and from the command line: `python -m harness.signals [ARM]`. Tests:
`tests/test_signals.py`. Jess's spans carry the same fields (`release`, times, cost, policy decisions); these read the
trace lines, so they work on every run recorded before the spans too.

## The signals

| Signal | What it counts | Where it is recorded |
|---|---|---|
| Cost per run, P50 and P99, and the count over the ceiling | the priced cost of every model call in a run, summed | `model_call.cost_usd` in the trace; `cost_usd` on the run record |
| Latency P50 and P99 | the run's latency without the time spent waiting on a person | `run_end.latency_s - wait_s`; a console session's `reply` lines |
| Grounded outcome | the share of runs whose grounded check passed (the check reads the sandbox, not the agent's account) | `run_end.passed`; run.py runs only, a console session has no check |
| Denies | calls the policy hook refused, and calls it put to approval | `policy_decision.column` (`prohibited`, `requires_approval`) |
| First-seen destinations | destinations searched or booked for the first time in the window, and any the sandbox does not hold | `tool_call` for `search_flights` and `create_trip`, `input.destination`; the sandbox's `airports` table |

Over whole arms, on the current model:

| Arm | Runs | Cost P50 | Cost P99 | Over $0.20 | Latency P50 | Latency P99 | Grounded | Refused | To approval | Not in the sandbox |
|---|---|---|---|---|---|---|---|---|---|---|
| `pilot-golden-v2` | 114 | $0.0014 | $0.0484 | 0 | 9.2 s | 160.8 s | 69 of 114 | 3 | 21 | CHI, IAD, MUC, XXX, XYZ |
| `model-current` | 344 | $0.0014 | $0.0473 | 0 | 17.2 s | 133.6 s | 251 of 344 | 13 | 84 | CHI |
| `date-rule-stated-4` | 42 | $0.0009 | $0.0010 | 0 | 7.2 s | 21.1 s | 39 of 42 | 0 | 42 | CHI |
| the final runs, five arms (`final-*`, release `r-c5070cfd1e59`) | 388 | $0.0015 | $0.0486 | 0 | 18.4 s | 151.2 s | 265 of 388 | 21 | 87 | CHI |

**What first-seen destinations found.** `CHI` (a city code the router chose, Pass 8's 5 failures and t21) and, in t18,
four airports the agent made up (`XYZ`, `XXX`, `IAD`, `MUC`) while it searched for a flight that does not exist until
the token limit stopped it. Neither is an error the hook can see, and both show on this signal before any check runs.
Grounded outcome is on checks alone; for the judged tasks the judge's verdict is applied in `eval/report.py`.

## The spend ceiling, from our own P99

The harness reserves money before each model call and settles it to the measured cost after (`harness/spend.py`,
Jess's): the reservation is the request's size at the input rate plus the configured output limit (8,000 tokens) at the
output rate. So a session's ceiling must cover what it spent **plus** its next call's reservation, or a long session is
cut at its last call. Over the current model's 2,100 recorded runs:

| | Cost per run | Spend plus the next reservation, at its peak |
|---|---|---|
| P50 | $0.0009 | — |
| P99 | $0.0485 | $0.094 |
| Largest | $0.073 | $0.101 (a long session, `m2-build-2`); $0.156 in one long session a provider error cut off (`c-live-dev-s01`) |

**Session ceiling: $0.20** (`session_spend_usd` in `settings.yaml`), twice the P99 peak, rounded up. No recorded run,
the one cut off by a provider error included, would have hit it, and it is a fifth of the starting default ($1.00). **Day ceiling: $5.00** (`daily_spend_usd`), about
twice our busiest day ($2.40, 548 runs on 2026-12-06, Pass 9). Jess's ledger enforces both; a refused call is traced as
`spend_denied` and the run ends on `spend_limit`, which the "runs hit the limit" alert counts.

*What would change it:* a different model (the candidate's P99 cost was similar but its runs were longer), a larger
`max_tokens`, or a session longer than any we recorded. The game-day rounds are the first check outside our arms. The final runs kept to it: P99 $0.0486 a run, the largest $0.0487, none over $0.20, and $1.68 for all 388, under
the day's $5.00.

## Readiness rows 1 and 4

*1, a grounded signal*: the grounded outcome above, the share of runs whose check passed, read from the sandbox's end
state and not from the agent's own account, on every run record (`passed`) and on the `/alerts` page; evidence,
`tests/test_signals.py` and the arms above. It covers run.py runs only: a live console session has no check, so in
production the grounded signal is the operator's review on the approvals page. *Confirmed* by Mulhim at game day
round 1 (2026-12-08, 12:55 CST): no alert fired, and the grounded outcome is what showed the fault, 8 of 10 runs failing
their checks, the 2 that passed being the runs that never search flights (`ops/gameday/round-1-postmortem.md`).

*4, alerts*: three composite alerts (`docs/final/alerts.md`), each with its two signals, what it means and the first
action, shown on `/alerts`; evidence, `tests/test_alerts.py`, `tests/test_signals.py`, and the recorded arms (no alarm
on the current model in 415 windows; the slow candidate sets one off in every window). *Confirmed* by Jess at game day
round 2 (2026-12-08): "Denies drop to zero" was firing when she opened the round's arm, 37 seconds after she began
(17 gateable calls, none gated, over 12 runs); the other two stayed clear (`ops/gameday/round-2-postmortem.md`). The
rounds were run one after the other, not live, so the time from the plant (Dec 7, 15:20) is not an alert's delay.
Round 1 is the gap: `search_flights` failed on every call (14 of 14, `try_again`) and none of the three fired, because
none counts tool errors; the capture it needed is the share of recent runs that end on a tool error, with the first
action of checking the release and rolling back.
