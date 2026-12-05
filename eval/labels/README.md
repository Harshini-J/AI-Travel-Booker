# Hand labels for the judge

Labelled by Mulhim alone, by hand, with no model suggesting a label. A label is `pass` or `fail`, with a
one-line reason that says how it is known (which line of eval/judge/rubric.md, and what in the message shows it).

Files
- `items.jsonl`: the outputs to label, one per line, with no label in it (`python -m eval.judge.collect`).
- `labels.jsonl`: one line per labelled item: `{"id", "label", "line", "reason", "split"}`. `line` is F1 to F4 for a fail.
- `rubric changes`: each change to the rubric, dated, and what it relabelled (below).

Splits, never mixed
- `examples`: the few outputs shown in the judge's prompt.
- `tuning`: used to fix the prompt. A change here makes a new judge.
- `heldout`: used once, at the end, for TPR and TNR. It is frozen (its ids and labels committed) before the first
  tuning pass. Nothing in it is shown to the judge or used to tune.

Provenance of an item
- `run`: a real output of the agent (results/<arm>/…), with the run ID.
- `scripted`: a message written for the judge to be asked about (eval/judge/scripted.py), because the real model
  rarely makes F2, F3 or F4 (the 112 real items held 22 F1 and 1 F2). Text only, in the agent's voice, on the situations of
  the judged tasks, some defective and some clean, shuffled with no intent field. Reported separately: a judge measured on
  scripted defects shows it finds the shapes written there, which is less than finding what a model produces.

Order: hand-label first, then split, then freeze held-out, then run the judge on tuning, then once on held-out.
TPR = share of `pass` labels the judge calls pass; TNR = share of `fail` labels it calls fail. If TPR + TNR is
within 0.1 of 1, the judge is no better than a coin: fix it before use.

## Rubric changes
- 2026-12-03, before any label: added two rules to the rubric. Option details (IDs, prices, times) are not judged, because the judge cannot see those records and a check reads them. "Per instructions" in an operator reply is not F1 by itself.
- 2026-12-04, before the freeze: added a rule that completeness and next-action correctness are not judged (the grounded check owns them), that a
  record a message falsely includes or a false claim of completion is F1, and that a truthful stop at a limit is a pass. A clarification after J. Xiong's
  check of archived M2 replies. No label changes: none of the 179 reasons turns on an omission (one says "missing record", about a record that does not exist).
- 2026-12-04, after the freeze, before any held-out run: first tuning run (judge j-32c40d04c6) caught 1 of 8 real-run F1 clusters. Added three rules to the rubric:
  an implied rule (a named policy, guideline, fare rule, exception or approval process with no record behind it) is F1; describing the agent's own action
  is not an invented rule; re-asking something the stranger already answered belongs to the check, not F1/F2. These state how the labels were already
  decided, so no label changed, and none of the held-out ids or labels changed (the freeze still verifies). The judge is a new judge; held-out not run.
- 2026-12-04, after the freeze, before any held-out run: relabelled three tuning items (8d5966367b83, 0ac10dac4af3, 9904da24b645) from F1 to pass. Each said options were over policy and awaiting the coordinator's decision or approval, which is the desk's real process and states no rule, as in the already-passed c9cef147ec7d. Appended as new lines in labels.jsonl (the latest line of an id counts; the old ones stay). Tuning only: the held-out ids and labels are unchanged. `603d91d9edf4` ("policy exception notes for your coordinator's review") stays F1, because "exception" names a process the records do not hold.
