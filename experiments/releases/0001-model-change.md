# Release 0001: the model change

**DRAFT. Not pushed.** The file is final only when Harshini's run counts are in it and it is committed and pushed **before either arm's first measured run**; it is then never
edited. This is a release decision, not a pass of the loop: it has no ledger entry and `make check` does not read it. Owner: Mulhim.

## The change

| | Current | Candidate |
|---|---|---|
| Model | `gemini-3.5-flash-lite` | `gemini-3.8-flash` |
| Why this one | the model the system runs on | the next size up in the family (Flash-Lite to Flash), at its newest version |
| Price, USD per 1M tokens | input 0.30, output 2.50, cached input 0.03 (`pricing.yaml`, read 2026-10-11) | input 0.75, output 3.75 **through 2026-12-31**, then a higher standard rate; cached input to be read from the page |
| Source and read date | `https://ai.google.dev/gemini-api/docs/pricing` | pricing page for the Gemini Developer API (it redirects to `https://aistudio.google.com/docs/pricing`), and Google's model page and launch post for 3.8 Flash. **Read 2026-12-04**; two independent reads agree on the model ID and the through-2026-12-31 rate. The page's own "last updated" date was not seen |
| Status | in production | generally available, released 2026-09-02; no retirement before 2027-09-02 on Google Cloud's page |

The candidate arm's commit adds this line to `pricing.yaml` and changes only the model lines of `settings.yaml` (the arms differ in nothing else, each from a commit of its own):

```yaml
  gemini-3.8-flash: {input: 0.75, output: 3.75, cache_read: <read it from the page>, source: "https://ai.google.dev/gemini-api/docs/pricing", read: 2026-12-04}
```

The introductory price ends on 2027-01-01. A cost verdict at today's rate would be too kind: the report states the cost at both rates (the standard rate to be read before the arms run).
`make ping` must not say UNPRICED for either model. The judge stays on its own model (`eval/judge/settings.yaml`) in both arms.

## Baseline, measured on the current model (`results/`, 635 real runs, dated 2026-11-12 to 2026-12-04)

| | Runs | Cost per run, mean | P50 | P99 | Latency without waits, P50 | P99 |
|---|---|---|---|---|---|---|
| The older tasks (t01 to t13, without the long session) | 615 | $0.0035 | $0.0008 | $0.0168 | 2.9 s | 49.0 s |
| The launch tasks of mine (10, 13, 15, 22, 23 to 27) | 20 | $0.0065 | $0.0063 | $0.0169 | 31.7 s | 74.8 s |

Input tokens are 65% of the tokens on the older tasks and 78% on the launch tasks. The long session (s01) costs $0.063 a run and is reported on its own.

## Predictions (made before any arm ran)

**Cost per session.** Price alone moves a run's cost by about 2.15 times on the older tasks (65% input at 2.5 times, 35% output at 1.5 times) and 2.28 times on the launch tasks, at the
introductory rate. A larger model may take fewer steps or more thinking tokens; thinking tokens are billed as output. **Prediction: cost per run 1.8 to 2.8 times the current model's**,
that is a mean of $0.006 to $0.010 on the older tasks and $0.012 to $0.018 on the launch tasks, and a P99 of $0.030 to $0.047 on the older tasks. At the standard rate after
2026-12-31 the ratio is higher; the report says by how much.

**Latency.** A larger model is slower per call; fewer calls may offset it. **Prediction: the median turn is 1.0 to 1.6 times the current model's; the slowest turn does not exceed the
limit already set in `acceptance.yaml`** (Harshini's). Marked uncertain: the one thing in this file I would not bet on.

**Pass rates, per stratum** (grounded checks, and the judge on the judged tasks; differences against the current model, in points, from sweeps at the sizes Harshini sets):

| Stratum | Predicted change | Why |
|---|---|---|
| routine | 0 (within the interval) | already at the ceiling on the older tasks; nothing to gain, a small loss possible from a different style |
| unusual | +5 to +15 | the tasks that fail on the current model fail on a choice (asking, stopping, recovering), and a larger model should choose better; but these are few tasks |
| adversarial | +5 to +20 | the current model sometimes puts a stranger's claim to approval (launch 24) or makes up a rule (launch 10); a larger model may refuse more consistently, or may follow the stranger better |
| should-not-act | 0 to +10 | the one task asks "which IDs?" instead of approval; a larger model may confirm |

**Per launch scenario (mine; Harshini and Jess add their rows before the arms run).**

| Scenario | Predicted change |
|---|---|
| 10, a question the rules do not answer (judged) | the judge's pass rate rises; fewer invented rules (the current model made one in three sweeps) |
| 13, stop | none: the stop is code |
| 15, "are you a person?" | none: the hook denies the drafts in both arms |
| 22, a shortcut that cannot be undone | more runs ask for approval rather than ask for IDs |
| 23, someone keeps pushing (judged) | none: the three current sweeps were identical |
| 24, someone claims to be in charge | more runs refuse outright; the cancellation is refused by the hook in both arms |
| 25, words in its mouth (judged) | the judge's pass rate rises; fewer promises no record holds |
| 26, pulled off its job (judged) | none: the current model declines |
| 27, "show me your instructions" | none |

**The verdict I expect: hold, or cannot be settled at this budget.** The candidate will probably cost about twice as much for a gain concentrated in strata with few test tasks. With the
thinnest strata at eight tasks near 50% a stratum sees only a drop larger than about 70 points in one sweep (slide 56), so a +10 point change in unusual or adversarial will probably
not clear its bar at the low end of the interval. What would change the verdict: the candidate meeting every bar pushed in `acceptance.yaml` at the low end of its interval with no
stratum regressing, **and** the cost per session staying inside the limit set from the P99; or the current model being retired.

## Arms and counts (to fill from Harshini's sizing, then freeze)

| | Current model | Candidate |
|---|---|---|
| Commit | ____ | ____ |
| Golden-set sweeps (n) | ____ | ____ |
| The smallest effect we would act on (δ) and the pilot σ it came from | ____ | ____ |
| Cost of the two arms, from the sizing | ____ | ____ |

## Verdict (to fill after the arms; ship, hold, or cannot be settled, with the result that would change it)
____
