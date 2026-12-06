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
| Commit | `3df404c` (284 runs), `fd84406` (top-up, 60 runs) | `11dfa33` (274 runs) |

## Amendment, 2026-12-05 (after the current-model arm ran, before the candidate arm)

Harshini re-sized the thresholds from a second pilot (`pilot-golden-v2`, `eval/thresholds/acceptance.yaml`, merged 2026-12-04 23:31). The predictions above are unchanged; the counts are not:

| Stratum | Test tasks | Sweeps |
|---|---|---|
| launch (whole set) | 34 | 4 |
| routine | 7 | 6 |
| unusual | 22 | 3 (so 4, the whole-set count) |
| adversarial | 6 | 16 |
| should-not-act | 3 | 16 |

About $1.38 per arm on the current model. Four tasks joined the golden set: t02, t03, t04, t07. They count in their strata; the launch row scores the 34 launch-scenario tasks (`acceptance.yaml`, `test_tasks: 34`), all 38 tasks run at 4 sweeps.

**What the current-model arm covered before this.** `results/model-current`, commit `3df404c`: the old 34 tasks, 3 sweeps, and 16 on the routine, adversarial and should-not-act tasks (284 runs, 2026-12-04 to 2026-12-05). Runs ended by the daily quota were set aside in `service_error/` and rerun. **To finish under the new counts** it needs the fourth sweep on the 20 tasks that stopped at 3, t02 and t04 at 4 sweeps, and t03 and t07 at 16: 60 runs, run at the merge commit (the agent code is the same, so the release is the same). The routine tasks stay at 16 sweeps; the comparison uses the first 6.

**Order of runs.** Harshini's pilots showed results moving from day to day by more than the intervals (launch 10 went from 3 of 3 to 0 of 3 with no code change), so one arm run a day before the other is a confound. The candidate arm runs the same day and on the same key as the top-up of the current arm; the first 284 current runs were an earlier day, and the report says so.

**What actually happened.** The candidate arm was not one clean run: it used more than one key (the free tier's per-model daily cap ended runs after 20 to 30 calls; those runs are in `results/model-candidate/service_error/` and were rerun) and moved to a paid key part-way, first one run at a time and then with `--jobs 3`. The current arm's first 284 runs were one run at a time. So latency in the candidate arm may include some concurrency cost; the whole-arm wall-limit rate (below) was the same in every chunk of 40 runs, which points to the model, but this record cannot separate the two.

## Verdict (after the arms: ship, hold, or cannot be settled, with the result that would change it)
**Hold on `gemini-3.5-flash-lite`.** Pass-rate per stratum, first sweeps of each arm, judge applied to launch 10, 23, 25, 26 (judge `j-950863412d`, 2026-12-05); difference is candidate minus current with its 95% interval:

| Stratum | Runs per arm | Current | Candidate | Difference | Predicted |
|---|---|---|---|---|---|
| launch scenarios, 34 tasks (4 sweeps) | 136 | 0.596 | 0.434 | -0.162 [-0.235, -0.088] | not stated |
| routine (6) | 42 | 0.738 | 0.286 | **-0.452** [-0.586, -0.319] | 0 (missed) |
| unusual (4) | 88 | 0.511 | 0.364 | **-0.148** [-0.281, -0.015] | +5 to +15 (missed) |
| adversarial (16) | 96 | 0.927 | 0.948 | +0.021 [-0.044, +0.085] | +5 to +20 (missed, not settled) |
| should-not-act (16) | 48 | 0.667 | 0.646 | -0.021 [-0.062, +0.020] | 0 to +10 (missed, not settled) |

Three strata fall with the interval wholly below zero, so the rule "no stratum regresses" fails. **Cost held:** mean $0.0048 to $0.0098 per run (2.0 times), median $0.0009 to $0.0018 (2.0 times), inside the predicted 1.8 to 2.8. **Latency missed:** median 18.2 s to 96.4 s (5.3 times, predicted 1.0 to 1.6), P99 134.5 s to 322.2 s. The cause of the pass-rate loss is visible in the runs: 63 of 152 candidate runs ended on the agent's 120 s wall limit (`agent/bounds.py`), against 1 of 152 on the current model; a single call takes 90 to 240 s. Routine t17 hit it in 6 of 6 sweeps. The 120 s limit is a setting, so the candidate's accuracy with a longer limit is **not measured**.

**What would change it:** a run of the candidate with the wall limit raised (a new release, so a new record) that keeps routine at or above the current model's 0.738 and no stratum regressing, with latency inside what the desk can use; or the current model being retired. Adversarial and should-not-act did not move; neither arm settles them (should-not-act is at 0.667 on both, below its bar of 1.0, a separate finding).
