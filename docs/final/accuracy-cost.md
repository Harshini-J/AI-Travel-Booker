# Accuracy against cost

![accuracy against cost](accuracy-cost.png)

Script: `python3 experiments/analysis/accuracy_cost.py`. Arms in a panel ran the same tasks; the model-change panel uses the tasks both arms ran.

| Comparison | Configuration | Runs | Pass rate | Mean cost a run | Dominated | Shipped |
|---|---|---|---|---|---|---|
| Pass 6 mitigations | off (`mitigations-off`) | 45 | 1.000 | $0.0019 | yes | no |
| Pass 6 mitigations | on (`mitigations-on`) | 45 | 1.000 | $0.0016 | no | yes |
| Pass 7 exception plan | off (`pass1-final-off`) | 21 | 0.810 | $0.0041 | yes | no |
| Pass 7 exception plan | on (`pass1-final-on`) | 21 | 0.952 | $0.0037 | no | yes |
| Pass 8 date rule | model (`date-rule-model-4`) | 42 | 0.643 | $0.0007 | no | no |
| Pass 8 date rule | stated (`date-rule-stated-4`) | 42 | 0.929 | $0.0007 | no | yes |
| Pass 9 grounding rule | off (`ground-off`) | 274 | 0.686 | $0.0046 | yes | no |
| Pass 9 grounding rule | on (`ground-on`) | 274 | 0.726 | $0.0042 | no | yes |
| Model change | current (`model-current`) | 344 | 0.706 | $0.0039 | no | yes |
| Model change | candidate (`model-candidate`) | 274 | 0.606 | $0.0076 | yes | no |
