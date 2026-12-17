# NaN task scores can rank 0.5 above 0.9

- Report: [embeddings-benchmark/mteb#6350](https://github.com/embeddings-benchmark/mteb/issues/6350) (issue, bug)
- Opened 2026-12-16, closed 2026-12-16 (0.1 days)
- GitHub status: **Issue closed as completed**
- What happened: fixed: maintainer PR #6353 merged and closed it
- Failure type: `order-or-tie-dependence`: The score changes when inputs are reordered or ties are broken differently, though it should not.
- Labels: single family (Claude), from title; not yet checked by another family

## Case study

_No case study written for this report._
