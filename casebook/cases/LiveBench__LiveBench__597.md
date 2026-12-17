# AMC scorer: a wrong letter is credited, or a correct one rejected, depending on text around the answer

- Report: [LiveBench/LiveBench#597](https://github.com/LiveBench/LiveBench/issues/597) (issue, bug)
- Opened 2026-11-15, closed 2026-11-30 (15.6 days)
- GitHub status: **Issue closed as not planned**
- What happened: declined: code is in LiveBench v1, which is frozen (not planned)
- Failure type: `judge-output-misread`: A judge model's reply is parsed wrongly, so the wrong verdict or score is recorded.
- Labels: single family (Claude), from title; not yet checked by another family
- First reply from someone else after 15.6 days (CONTRIBUTOR)

## Case study

**What was claimed.** LiveBench's AMC answer scorer could credit a wrong letter, or reject a correct one, depending on text around the answer. There were three paths:
- the gold option's value appearing near the end of the response;
- a correct `\boxed{(A)}` counting only if it is on the last line;
- the last-line check reading the first parenthesised letter, not the last.

The report included a standard-library script with controls. On main at `1d1006a`, 5 of its 9 cases gave the wrong score. It said it made no claim about how often this affects published results.

**What happened.** On 30 Nov 2026 a contributor closed it as not planned. The scorer belongs to LiveBench v1, which is frozen; the current leaderboard is LiveBench 2.0.

**What it teaches.** A report with a working reproduction can still be out of scope, because the code it targets is no longer maintained. Before filing, check whether the code path is still used by the current release, and say so in the report. The report also cited two related pull requests: #581 on the same scorer and #582 on a helper it calls.

Link: [#597](https://github.com/LiveBench/LiveBench/issues/597).
