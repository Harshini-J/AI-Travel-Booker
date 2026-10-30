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
- **Problem:** On the agent path, t02 repeats exact tool calls in every baseline run: `read_thread`, `search_flights` and `policy_issues` twice each in the first turn, and `get_trip` four times in the follow-up turn, about 6 repeats per run in all 9 baseline runs, at 29k to 78k tokens a run against about 800 for a workflow task.
- **Evidence:** `results/baseline-fixed/baseline-fixed-t02_over_policy-s01-aab1c8.trace.jsonl:43` (`plan_audit`, 3 repeats, the first turn) and `:52` (3 repeats, the follow-up turn). The same 3 and 3 are in 8 of the 9 t02 runs of `results/baseline/`, `results/baseline-merged/` and `results/baseline-fixed/`; the ninth is a failed run that gave up after 3 and 0. 
- **Why this fix:** The loop's only record of what it has done is its own message list, and it re-read what the workflow's preflight had already read, in every run. A plan helps when the steps can be written once the request is read. For t02 they can: 24 or 25 tool calls in 8 of 9 baseline runs, in the same order (traveller, searches, trip, three drafts, a message). The decision table marked the plan no because each next step depends on the last result; the baseline shows the order does not vary. 
- **Prediction:** `t02-plan-off` (before): about 6 repeated calls per run (3 in the first turn, 3 in the follow-up), 2 or 3 of 3 sweeps passed (8 of 9 in the baselines), median tokens about 36k. `t02-plan-on` (after): repeats fall from about 6 per run to 1; tokens and cost per run go up, by roughly half, going by Assignment 2', passes stay at 2 or 3 of 3. The other six tasks change by nothing beyond noise, because the switch applies to use case 2 alone.
- **Arms:** `results/t02-plan-off`: `plan.exception=off`. `results/t02-plan-on`: `plan.exception=on`. Both under the committed code, run after this prediction is pushed.
- **Held constant:** The model (`gemini-3.5-flash-lite`), the code and every other switch at its `switches.yaml` setting, the seven test tasks, the sandbox seed and the fixed clock.
- **Tasks and sweeps:** All seven test tasks, 3 sweeps per arm. t02 is the task that showed the problem; the other six show whether the switch changes anything else.
- **Results:** pending
- **Difference:** pending
- **Verdict:** pending
- **Links:** `results/t02-plan-off`, `results/t02-plan-on`
