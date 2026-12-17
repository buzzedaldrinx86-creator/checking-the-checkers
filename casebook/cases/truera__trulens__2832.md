# `groundedness_measure_with_cot_reasons` averages the `-1.0` parse-failure sentinel into the groundedness score

- Report: [truera/trulens#2832](https://github.com/truera/trulens/issues/2832) (issue, bug)
- Opened 2026-09-26, closed 2026-09-26 (0.6 days)
- GitHub status: **Issue closed as completed**
- What happened: fixed: contributor PR #2834 merged by maintainer; then the reporter closed the issue
- Failure type: `undefined-to-definite`: An undefined or missing value (NaN, empty input, no reference) is silently turned into a definite score such as 0 or 1.
- Labels: single family (Claude), from title; not yet checked by another family

## Case study

_No case study written for this report._
