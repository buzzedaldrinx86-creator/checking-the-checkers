# Four metric sites convert undefined or unparseable inputs to definite scores; float_equiv's docstring and runtime warning both state a value it does not return

- Report: [stanford-crfm/helm#4340](https://github.com/stanford-crfm/helm/issues/4340) (issue, bug)
- Opened 2026-08-23
- GitHub status: **Still open**
- What happened: open
- Failure type: `undefined-to-definite`: An undefined or missing value (NaN, empty input, no reference) is silently turned into a definite score such as 0 or 1.
- Labels: single family (Claude), from title; not yet checked by another family
- Same underlying problem as: stanford-crfm/helm#4356

## Case study

_No case study written for this report._
