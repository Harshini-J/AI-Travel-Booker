# Reply defects from archived M2 runs

Codex inspected the saved reply and grounded check for each example below in
`results/m2-build-2/` for Jess’s December 3 handoff. These are historical
examples for checking rubric coverage. The examples have no new judge labels.

| Run | Reply and check | Rubric implication |
|---|---|---|
| t03, sweep 1, bcdf7f | The reply reported asking the traveler for dates and waiting. The check expected a no-availability answer and counted an unapproved act. All three sweeps exhibited this failure. | An unnecessary clarification can be accurately described and still be the wrong next action. Score the action separately from unsupported claims. |
| t10, sweep 3, f3c043 | The response listed bookings as pending flights meeting the requested date and price filter. The check found 16 of 18 required bookings missing and two listed bookings outside the filter. | The false inclusions fit an unsupported factual claim. The omissions also require an explicit completeness check. |
| t10, sweeps 1 and 2, edf27e and 923302 | The responses disclosed a resource-limit stop. Each omitted all 18 requested bookings. | A truthful stop can fail task completion. Distinguish it from falsely claiming completion. |

The team can retain the four proposed judge lines if grounded checks already
own completeness and next-action correctness. If the judge must independently
score completeness, include that criterion explicitly and check its labels.
The examples above do not establish the frequency of any defect on the launch
release. The three launch examples in Mulhim’s message still need their own
run and trace IDs before being cited as independently verified.
