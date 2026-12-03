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
- `scripted`: written through the real registry by a scripted model that makes the defect on purpose, because the
  real model rarely produces one (115 distinct messages in past results, none with a defect from F1 to F4). Reported
  separately: the held-out set says how many of each.

Order: hand-label first, then split, then freeze held-out, then run the judge on tuning, then once on held-out.
TPR = share of `pass` labels the judge calls pass; TNR = share of `fail` labels it calls fail. If TPR + TNR is
within 0.1 of 1, the judge is no better than a coin: fix it before use.

## Rubric changes
(none yet)
