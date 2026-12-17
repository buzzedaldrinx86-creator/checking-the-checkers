# F1_score collapses nltk's undefined result onto zero, including when the gold reference is empty

- Report: [huggingface/lighteval#1353](https://github.com/huggingface/lighteval/issues/1353) (issue, bug)
- Opened 2026-08-23
- GitHub status: **Still open**
- What happened: open
- Failure type: `undefined-to-definite`: An undefined or missing value (NaN, empty input, no reference) is silently turned into a definite score such as 0 or 1.
- Labels: single family (Claude), from title; not yet checked by another family
- First reply from someone else after 0.4 days (NONE)

## Case study

_No case study written for this report._
