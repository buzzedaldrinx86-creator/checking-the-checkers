# Filtering an unregistered model can leave rank 2 out of 1

- Report: [embeddings-benchmark/mteb#6351](https://github.com/embeddings-benchmark/mteb/issues/6351) (issue, bug)
- Opened 2026-12-16, closed 2026-12-16 (0.1 days)
- GitHub status: **Issue closed as completed**
- What happened: fixed: maintainer PR #6353 merged and closed it
- Failure type: `silent-drop-or-double-count`: Rows, questions or models are dropped or counted twice without warning, changing aggregates.
- Labels: corrected after outside-family (GPT) review

## Case study

_No case study written for this report._
