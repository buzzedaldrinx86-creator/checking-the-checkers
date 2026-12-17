# [Fix] RougeEvaluator: report the order-invariant mean of per-example ROUGE scores

- Report: [open-compass/opencompass#2809](https://github.com/open-compass/opencompass/pull/2809) (pull request, bug)
- Opened 2026-12-08
- GitHub status: **Still open**
- What happened: open
- Failure type: `order-or-tie-dependence`: The score changes when inputs are reordered or ties are broken differently, though it should not.
- Labels: single family (Claude), from title; not yet checked by another family
- Same underlying problem as: open-compass/opencompass#2734

## Case study

_No case study written for this report._
