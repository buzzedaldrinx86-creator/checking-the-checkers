# multiclass_roc(average="macro") ends at (1, 0.667) when every class ends at (1, 1)

- Report: [Lightning-AI/torchmetrics#3775](https://github.com/Lightning-AI/torchmetrics/issues/3775) (issue, bug)
- Opened 2026-12-16
- GitHub status: **Still open**
- What happened: open
- Failure type: `order-or-tie-dependence`: The score changes when inputs are reordered or ties are broken differently, though it should not.
- Labels: single family (Claude), from title; not yet checked by another family
- First reply from someone else after 0.1 days (NONE)

## Case study

_No case study written for this report._
