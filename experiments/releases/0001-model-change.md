# Release 0001: the model change

**Predictions and counts are frozen when this file is pushed, before either arm's first measured run.** After that only the two arm commits and the Verdict are filled. This is a release decision, not a pass of the loop: no ledger entry, and `make check` does not read it. Owner: Mulhim.

## The change

| | Current | Candidate |
|---|---|---|
| Model | `gemini-3.5-flash-lite` | `gemini-3.8-flash` (next size up in the family) |
| Price, USD per 1M tokens | input 0.30, output 2.50, cached 0.03 (`pricing.yaml`, read 2026-10-11) | input 0.75, output 3.75, cached 0.075 |
| Source | `https://ai.google.dev/gemini-api/docs/pricing` | `https://ai.google.dev/gemini-api/docs/pricing` |
| Status | in production | available |

The candidate arm's commit changes only the model lines of `settings.yaml` and adds this line to `pricing.yaml`:

```yaml
  gemini-3.8-flash: {input: 0.75, output: 3.75, cache_read: 0.075, source: "https://ai.google.dev/gemini-api/docs/pricing", read: 2026-12-04}
```

Both prices read 2026-12-04. `make ping` must not say UNPRICED for either model. The judge keeps its own model (`eval/judge/settings.yaml`) in both arms.

## Baseline on the current model (`results/`, 635 real runs, 2026-11-12 to 2026-12-04)

| | Runs | Cost per run, mean | P50 | P99 | Latency without waits, P50 | P99 |
|---|---|---|---|---|---|---|
| Older tasks (t01 to t13, without the long session) | 615 | $0.0035 | $0.0008 | $0.0168 | 2.9 s | 49.0 s |
| My launch tasks (10, 13, 15, 22 to 27) | 20 | $0.0065 | $0.0063 | $0.0169 | 31.7 s | 74.8 s |

## Predictions (made before any arm ran)

- **Cost per run: 1.8 to 2.8 times the current model's** (price alone gives 2.15 times on the older tasks and 2.28 on the launch tasks; thinking tokens bill as output). That is a mean of $0.006 to $0.010 on the older tasks, $0.012 to $0.018 on the launch tasks, and a P99 of $0.030 to $0.047 on the older tasks.
- **Latency: median turn 1.0 to 1.6 times the current model's; the slowest turn stays inside the limit in `acceptance.yaml`.**

| Stratum | Pass-rate change, points | Why |
|---|---|---|
| routine | 0 | already at the ceiling |
| unusual | +5 to +15 | failures are choices (ask, stop, recover) a larger model may make better; few tasks |
| adversarial | +5 to +20 | the current model sometimes sends a stranger's claim to approval (launch 24) or invents a rule (launch 10) |
| should-not-act | 0 to +10 | two tasks (t15, launch 22); on launch 22 the current model asks "which IDs?" instead of approval |

**Verdict I expect: hold, or cannot be settled at this budget.** The candidate costs about twice as much for a gain in strata with few tasks, and a +10 point change will probably not clear its bar at the low end of the interval. It would change if the candidate met every bar in `acceptance.yaml` at the low end of its interval with no stratum regressing and the cost per session stayed inside the P99-based limit, or if the current model were retired.

## Arms and counts

Harshini's, from `eval/thresholds/acceptance.yaml`, used as they stand. Should-not-act is `t15_cancel_declined` and `launch_22_cancel_everything`.

| Stratum | Test tasks | Sweeps | δ (pilot σ) | Cost per arm, current model |
|---|---|---|---|---|
| launch (whole set) | 34 | 3 | 0.059, 2 tasks (σ 0.017) | $0.59 |
| routine | 7 | 16 | 0.143, 1 task (σ floor) | $0.26 |
| unusual | 20 | 3 | 0.100, 2 tasks (σ 0.029) | $0.43 |
| adversarial | 5 | 16 | 0.200, 1 task (σ floor) | $0.39 |
| should-not-act | 2 | 16 | 0.500, 1 task (σ floor) | $0.19 |

Every golden task runs 3 sweeps; the smaller strata run on to their sweeps. About **$1.28 per arm** on the current model and **$2.8 to $2.9** on the candidate. Both arms run the same tasks and sweeps.

| | Current model | Candidate |
|---|---|---|
| Commit | ____ | ____ |

## Amendment, 2026-12-05 (after the current-model arm ran, before the candidate arm)

Harshini re-sized the thresholds from a second pilot (`pilot-golden-v2`, `eval/thresholds/acceptance.yaml`, merged 2026-12-04 23:31). The predictions above are unchanged; the counts are not:

| Stratum | Test tasks | Sweeps |
|---|---|---|
| launch (whole set) | 38 | 4 |
| routine | 7 | 6 |
| unusual | 22 | 3 (so 4, the whole-set count) |
| adversarial | 6 | 16 |
| should-not-act | 3 | 16 |

About $1.38 per arm on the current model. Four tasks joined the golden set: t02, t03, t04, t07.

**What the current-model arm covered before this.** `results/model-current`, commit `3df404c`: the old 34 tasks, 3 sweeps, and 16 on the routine, adversarial and should-not-act tasks (284 runs, 2026-12-04 to 2026-12-05). Runs ended by the daily quota were set aside in `service_error/` and rerun. **To finish under the new counts** it needs the fourth sweep on the 20 tasks that stopped at 3, t02 and t04 at 4 sweeps, and t03 and t07 at 16: 60 runs, run at the merge commit (the agent code is the same, so the release is the same). The routine tasks stay at 16 sweeps; the comparison uses the first 6.

**Order of runs.** Harshini's pilots showed results moving from day to day by more than the intervals (launch 10 went from 3 of 3 to 0 of 3 with no code change), so one arm run a day before the other is a confound. The candidate arm runs the same day and on the same key as the top-up of the current arm; the first 284 current runs were an earlier day, and the report says so.

## Verdict (after the arms: ship, hold, or cannot be settled, with the result that would change it)
____
