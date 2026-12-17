# fix: keep LLMEvaluator meta aligned with results

- Report: [deepset-ai/haystack#13904](https://github.com/deepset-ai/haystack/pull/13904) (pull request, bug)
- Opened 2026-11-24, closed 2026-12-03 (8.6 days)
- GitHub status: **Pull request merged**
- What happened: merged by maintainer, who extended the change
- Failure type: `silent-drop-or-double-count`: Rows, questions or models are dropped or counted twice without warning, changing aggregates.
- Labels: single family (Claude), from title; not yet checked by another family
- First reply from someone else after 8.6 days (MEMBER)

## Case study

**What was claimed.** `LLMEvaluator.run` added an entry to `meta` only for successful replies that had metadata, while `results` had one entry per input. With `raise_on_failure=False`, after an input where the chat generator raised an error, or after a reply without metadata, the two lists no longer lined up. (A reply that failed JSON parsing kept its metadata.) Code that paired them by position, for example to read token usage per input, could credit one input's metadata to another without any warning.

**What happened.** No existing issue was found, so the report came as a pull request (24 Nov 2026). It made `meta` one entry per input (an empty dictionary where there was none), but kept `meta` as `None` when no reply had metadata, with unit tests that fail before the change and pass after it. It said the pull request was fully generated with an AI assistant and had been reviewed and tested. A maintainer reviewed it on 3 Dec, agreed with the fix, and took it one step further: `meta` now always returns a list of dictionaries, never `None`. They merged it the same day.

**What it teaches.** The fix that landed was better than the one proposed, because the maintainer knew which interface they wanted to keep. A small pull request with tests that fail before the change gave them something concrete to improve, not only a problem to diagnose. Silent misalignment of this kind is in the casebook's `silent-drop-or-double-count` family.

Link: [#13904](https://github.com/deepset-ai/haystack/pull/13904).
