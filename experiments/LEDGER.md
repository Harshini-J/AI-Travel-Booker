# The ledger

One entry per pass: copy the template to the end of this file, under `## Pass N · <the
problem, in a few words>`. The Project page says what each field holds and when to commit
it. `make check` reads every `##` section but the template: see the README's "make check".

## Template

- **Pass:** <its number, the problem, the fix>
- **Owner:** <a member>
- **Problem:** <the symptom>
- **Evidence:** <run IDs and trace lines>
- **Why this fix:** <your reason>
- **Prediction:** <per arm, with a number>
- **Arms:** <each arm's folder and switches>
- **Held constant:** <what did not change>
- **Tasks and sweeps:** <test tasks, sweeps per arm>
- **Results:** <per arm, with counts>
- **Difference:** <after minus before>
- **Verdict:** <keep or drop, and the switch's setting>
- **Links:** <results/<arm>/ for every arm>

## Pass 1 · t02 repeats the same reads

- **Pass:** 1. t02 (use case 2, a trip request with nothing inside the policy) repeats the same reads in every sweep. The fix is the plan, switched on for that use case (`plan.exception`).
- **Owner:** Mulhim
- **Problem:** On the agent path, t02 repeats exact tool calls in every baseline run: `read_thread`, `search_flights` and `policy_issues` twice each in the first turn, and `get_trip` four times in the follow-up turn, about 6 repeats per run in 8 of the 9 baseline runs, at 28k to 79k tokens a run against about 800 for a workflow task.
- **Evidence:** `results/baseline-fixed/baseline-fixed-t02_over_policy-s01-aab1c8.trace.jsonl:43` (`plan_audit`, 3 repeats, the first turn) and `:52` (3 repeats, the follow-up turn). The same 3 and 3 are in 7 of the 9 t02 runs of `results/baseline/`, `results/baseline-merged/` and `results/baseline-fixed/`; one run has 4 and 3, and one, a failed run that gave up, has 3 and 0. 
- **Why this fix:** The loop's only record of what it has done is its own message list, and it re-read what the workflow's preflight had already read, in every run. A plan helps when the steps can be written once the request is read. For t02 they can: 24 or 25 tool calls in 8 of 9 baseline runs, in the same order (traveller, searches, trip, three drafts, a message). The decision table marked the plan no because each next step depends on the last result; the baseline shows the order does not vary. 
- **Prediction:** `t02-plan-off` (before): about 6 repeated calls per run (3 in the first turn, 3 in the follow-up), 2 or 3 of 3 sweeps passed (8 of 9 in the baselines), median tokens about 36k. `t02-plan-on` (after): repeats fall from about 6 per run to 1; tokens and cost per run go up, by roughly half, going by Assignment 2', passes stay at 2 or 3 of 3. The other six tasks change by nothing beyond noise, because the switch applies to use case 2 alone.
- **Arms:** `results/t02-plan-off`: `plan.exception=off`. `results/t02-plan-on`: `plan.exception=on`. Both under the committed code, run after this prediction is pushed.
- **Held constant:** The model (`gemini-3.5-flash-lite`), the code and every other switch at its `switches.yaml` setting, the seven test tasks, the sandbox seed and the fixed clock.
- **Tasks and sweeps:** All seven test tasks, 3 sweeps per arm. t02 is the task that showed the problem; the other six show whether the switch changes anything else.
- **Results:** All seven tasks, 3 sweeps per arm, one commit (7775a50), no dirty run, no service error in the final runs. (A first `t02-plan-on` run lost 6 of its 21 runs to the model provider's daily quota; it was discarded whole to `results/discarded/t02-plan-on-20261029-213817/` and the arm was run again.) `t02-plan-off`: 18 of 21 runs passed; `t02-plan-on`: 20 of 21. On t02: `off` passed 3 of 3 sweeps at a median of 36,582 tokens and $0.0101 a run, with repeated calls per turn (first, follow-up) of [3, 3] in all 3 runs (6 a run) and 24 tool calls; `on` passed 2 of 3 at a median of 13,254 tokens and $0.0077, with [0, 3] in two runs and [0, 1] in the failed one (2.3 a run) and 20, 20 and 16 tool calls. The failed `on` run (s03) stopped at step 8: the fill model changed an argument the plan had fixed, the gate refused it (`off_plan`, then `fill_failed`), and no hotel was drafted. The slowest turn on t02 was 7.7 to 9.9 s in `off` and 10.9 and 12.5 s in `on` for the two full runs. The other six tasks: t01 3/3 and 3/3, t03 3/3 and 3/3, t04 3/3 and 3/3, t05 3/3 and 3/3, t06 2/3 and 3/3, t07 1/3 and 3/3 (`off` failed t07 twice with "no reply drafted to the hotel", and t06 once on a fill that left no drafts); their median tokens differ by under 11% (t07 is the largest, 42,278 and 46,720).
- **Difference:** On t02, after minus before: repeated calls per run 6.0 to 2.3 (first turn 3 to 0 in all three runs; the follow-up turn's 3 `get_trip` repeats are unchanged in two runs because they come from the follow-up summary, which the plan does not touch); median tokens 36,582 to 13,254 (-64%); median cost $0.0101 to $0.0077 (-24%); passes 3 of 3 to 2 of 3 (-1 run). Over all tasks 18 of 21 to 20 of 21 (+2), but both gains are on t06 and t07, which the switch does not touch, so they are run-to-run variation. The sweep scores overlap, so success is not settled at this size; cost is. The prediction missed twice: repeats did not fall near 0 overall (first turn only), and tokens and cost went down, not up by about half.
- **Verdict:** Keep. `plan.exception` is set to `on` in `switches.yaml`. Success is not settled at this size: the sweep scores overlap (t02 3 of 3 `off`, 2 of 3 `on`), and the `on` failure was a fill that changed an argument the plan had fixed. Cost is settled: median tokens -64% and cost -24% on t02, and no repeated call in the first turn, because the plan replaces an agent loop that re-read what the workflow's preflight had already read. What differs from the prediction: repeats fell to 2.3 a run, not near 0, because the follow-up turn's 3 `get_trip` repeats come from the follow-up summary (B's code) and not from t02's path; and tokens and cost fell, where the prediction said they would rise by about half. The slowest turn on t02 got longer (10.9 and 12.5 s against up to 9.9 s), past the 10 s slow line. The plan's guidance was tuned over four rounds on t02 itself (`results/c-live-dev-t02-v1` to `v4`), not on the dev task, so the pass rate is likely optimistic and the repeats and tokens numbers are the stronger result.
- **Links:** `results/t02-plan-off`, `results/t02-plan-on`
