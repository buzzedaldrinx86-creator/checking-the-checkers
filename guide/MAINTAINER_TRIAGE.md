# Triaging an AI-found bug report: a short guide for maintainers (draft v0)

Licence: CC BY 4.0. This is a draft from one reporter's side. It will be revised with maintainers' comments before v1.

AI tools make it cheap to produce bug reports. This guide draws on the 71 reports in `casebook/` and the six case studies. It is what the reporter learned about which reports were worth a maintainer's time.

## Four things to ask for

1. **An exact commit.** "On main" may not reproduce a week later.
2. **A run, not a reading.** A command you can paste, and its output. A report that only quotes code and reasons about it has not been reproduced.
3. **The stated behaviour it breaks.** Your docstring, your documentation, a paper, a statute. If the behaviour is documented as intended, it is a design question, not a bug ([Inspect #5003](../casebook/cases/UKGovernmentBEIS__inspect_ai__5003.md)).
4. **Whether the code path is still maintained.** A correct report against frozen code still costs you time ([LiveBench #597](../casebook/cases/LiveBench__LiveBench__597.md)).

## Quick ways to sort them

- **Behavioural claims are cheap to check.** Claims like "the score changes when I reorder the examples" or "an empty reference scores 0 instead of NaN" can be confirmed in a few lines. In this casebook, 23 of 71 reports are labelled `undefined-to-definite` or `order-or-tie-dependence` (see `casebook/STATS.md`).
- **Ask what the fix should be before reviewing a pull request.** The reporter's guess at the right behaviour may not be yours. In [MTEB #6153](../casebook/cases/embeddings-benchmark__mteb__6153.md), the maintainer preferred an error to a new score, and the second pull request was merged.
- **Ask how AI was used.** A good report says which tool found it, whether something independent reran it, and who decided to file it. That tells you how much checking happened before it reached you.

## What this project does as a reporter

The `recheck` tool and the `reproduce-before-reporting` skill in this repository encode the steps above. Each finding needs a pinned commit, a recorded rerun from a fresh clone and a rechecker from a different model family. It also needs a duplicate search and a person who decides whether to file.

## Still to do for v1

- Comments from maintainers on this draft.
- Which model found and which rechecked each past report.
