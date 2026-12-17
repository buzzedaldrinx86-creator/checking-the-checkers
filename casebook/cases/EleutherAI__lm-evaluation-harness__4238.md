# leaderboard/math: `process_results` bare `except` turns the ImportError that `is_equiv` re-raises into `exact_match_original = 0`

- Report: [EleutherAI/lm-evaluation-harness#4238](https://github.com/EleutherAI/lm-evaluation-harness/issues/4238) (issue, bug)
- Opened 2026-09-26
- GitHub status: **Still open**
- What happened: open
- Failure type: `undefined-to-definite`: An undefined or missing value (NaN, empty input, no reference) is silently turned into a definite score such as 0 or 1.
- Labels: single family (Claude), from title; not yet checked by another family

## Case study

_No case study written for this report._
