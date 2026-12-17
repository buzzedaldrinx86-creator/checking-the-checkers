# fix: score queries the model returns nothing for as empty rankings

- Report: [embeddings-benchmark/mteb#6154](https://github.com/embeddings-benchmark/mteb/pull/6154) (pull request, bug)
- Opened 2026-12-08, closed 2026-12-08 (0.0 days)
- GitHub status: **Pull request closed without merging**
- What happened: closed unmerged by maintainer: issue to be discussed before a PR; replaced by #6182
- Failure type: `undefined-to-definite`: An undefined or missing value (NaN, empty input, no reference) is silently turned into a definite score such as 0 or 1.
- Labels: single family (Claude), from title; not yet checked by another family
- Same underlying problem as: embeddings-benchmark/mteb#6153, embeddings-benchmark/mteb#6182
- First reply from someone else after 0.0 days (MEMBER)

## Case study

Part of the MTEB empty-query case: see [the case study on #6153](embeddings-benchmark__mteb__6153.md).
