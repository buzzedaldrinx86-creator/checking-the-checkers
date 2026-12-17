# fix: raise an error when a searched query is missing from the search results

- Report: [embeddings-benchmark/mteb#6182](https://github.com/embeddings-benchmark/mteb/pull/6182) (pull request, bug)
- Opened 2026-12-09, closed 2026-12-12 (2.5 days)
- GitHub status: **Pull request merged**
- What happened: merged by maintainer after a member's edits
- Failure type: `silent-drop-or-double-count`: Rows, questions or models are dropped or counted twice without warning, changing aggregates.
- Labels: single family (Claude), from title; not yet checked by another family
- Same underlying problem as: embeddings-benchmark/mteb#6153, embeddings-benchmark/mteb#6154
- First reply from someone else after 1.0 days (MEMBER)

## Case study

Part of the MTEB empty-query case: see [the case study on #6153](embeddings-benchmark__mteb__6153.md).
