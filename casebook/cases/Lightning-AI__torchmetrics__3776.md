# binary_logauc returns infinity with no negative samples, also affecting multiclass macro scores

- Report: [Lightning-AI/torchmetrics#3776](https://github.com/Lightning-AI/torchmetrics/issues/3776) (issue, bug)
- Opened 2026-12-16
- GitHub status: **Still open**
- What happened: open
- Failure type: `undefined-to-definite`: An undefined or missing value (NaN, empty input, no reference) is silently turned into a definite score such as 0 or 1.
- Labels: single family (Claude), from title; not yet checked by another family
- First reply from someone else after 0.0 days (NONE)

## Case study

_No case study written for this report._
