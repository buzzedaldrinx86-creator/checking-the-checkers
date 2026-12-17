# `agreement_measure`: the response is appended to the judge prompt with no label, so an empty response is never shown to the judge

- Report: [truera/trulens#2830](https://github.com/truera/trulens/issues/2830) (issue, bug)
- Opened 2026-09-26, closed 2026-09-26 (0.6 days)
- GitHub status: **Issue closed as completed**
- What happened: fixed: contributor PR #2835 merged by maintainer; then the reporter closed the issue
- Failure type: `judge-prompt-construction`: The prompt sent to a judge model is built so the judge cannot see or tell apart what it is grading.
- Labels: corrected after outside-family (GPT) review

## Case study

**What was claimed.** TruLens's `agreement_measure` added the response being graded to the end of the judge prompt, after the final instruction, with no label. With an empty response, the judge got the question, the expected answer and the instructions, and nothing to grade. Whatever number it returned was parsed, normalised and reported as the agreement score. The report included a network-free reproducer that records the prompt. It also described a run with a local judge model, where 42 of 50 empty responses scored 1.0. It labelled that run an illustration, not the evidence, and disclosed one wiring change it made for that model.

**What happened.** The report was opened on 26 Sep 2026. A contributor opened a fix (#2835) the same day, and a maintainer merged it within hours. The fix scores a blank response directly, and labels and delimits the response in the prompt. The reporter then closed the issue, thanking both. Two companion reports about a parse-failure sentinel leaking into scores, in different functions (#2831, #2832), were fixed by the same contributor the same day in separate pull requests (#2833, #2834).

**What it teaches.** "Closed by the reporter" can mean fixed. In this casebook it means fixed only when a merged change is linked on GitHub, as here. Separating "the evidence" (prompt construction, the same for every judge) from "an illustration" (one judge's behaviour) kept the claim to what could be checked.

Links: [#2830](https://github.com/truera/trulens/issues/2830), [#2835](https://github.com/truera/trulens/pull/2835).
