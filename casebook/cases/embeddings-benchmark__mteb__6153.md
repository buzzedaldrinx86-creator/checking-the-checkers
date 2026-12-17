# Retrieval: a query the model returns nothing for is left out of every average, so leaving it out scores NDCG@10 1.0 where an empty ranking scores 0.5

- Report: [embeddings-benchmark/mteb#6153](https://github.com/embeddings-benchmark/mteb/issues/6153) (issue, bug)
- Opened 2026-12-08, closed 2026-12-12 (3.5 days)
- GitHub status: **Issue closed as completed**
- What happened: fixed: closed when PR #6182 (this project's) was merged
- Failure type: `undefined-to-definite`: An undefined or missing value (NaN, empty input, no reference) is silently turned into a definite score such as 0 or 1.
- Labels: single family (Claude), from title; not yet checked by another family
- Same underlying problem as: embeddings-benchmark/mteb#6154, embeddings-benchmark/mteb#6182
- First reply from someone else after 0.1 days (MEMBER)

## Case study

**What was claimed.** In MTEB retrieval scoring, a query the model returns nothing for was left out of every average, instead of counting as a miss. The report's example at commit `ac71a36` built synthetic search results that covered only two of four query IDs (no model was called). The two missing queries were simply not scored, so the score was higher than if they had counted as misses. (The pull request's test used a smaller two-query case: NDCG@10 of 1.0 with the empty query left out, 0.5 with it scored as an empty ranking.)

**What happened.** This is three linked reports.
1. The issue (#6153, 8 Dec 2026) was followed about ten minutes later by a pull request (#6154) that scored such queries as empty rankings.
2. A maintainer closed the pull request that day: a change like this should be discussed in the issue first. The reporter apologised for skipping that step.
3. In the issue, the maintainer said current MTEB code paths do not hit this in practice, and that raising an error is better than scoring silently. They agreed to a pull request for that.
4. The second pull request (#6182) raises a `ValueError` when a searched query is missing from the results. The maintainer edited it, approved it, and said they don't like generated pull requests but found this change helpful overall. Another maintainer merged it on 12 Dec 2026, which closed the issue.
5. A later change by another contributor (#6239), edited and merged by a maintainer, adjusted scores with a reference to #6182.

**What it teaches.** The first fix was the reporter's guess at the right behaviour. The maintainer chose a different one: fail loudly rather than pick a score. Asking in the issue first could have avoided a closed pull request. The project's practice now is to propose the behaviour in the issue and wait for agreement before opening a pull request. The case also shows a maintainer accepting an AI-generated change while saying plainly that they don't like generated pull requests. The pull request was disclosed as AI-generated, small and tested; whether that is why it was accepted cannot be told from the thread.

Links: [#6153](https://github.com/embeddings-benchmark/mteb/issues/6153), [#6154](https://github.com/embeddings-benchmark/mteb/pull/6154), [#6182](https://github.com/embeddings-benchmark/mteb/pull/6182), [#6239](https://github.com/embeddings-benchmark/mteb/pull/6239).
