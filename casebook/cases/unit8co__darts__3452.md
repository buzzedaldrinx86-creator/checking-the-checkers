# [BUG] Adding an all-NaN actual component halves WMAPE from 100% to 50%

- Report: [unit8co/darts#3452](https://github.com/unit8co/darts/issues/3452) (issue, bug)
- Opened 2026-12-16
- GitHub status: **Still open**
- What happened: open
- Failure type: `undefined-to-definite`: An undefined or missing value (NaN, empty input, no reference) is silently turned into a definite score such as 0 or 1.
- Labels: single family (Claude), from title; not yet checked by another family
- First reply from someone else after 2.8 days (NONE)

## Case study

_No case study written for this report._
