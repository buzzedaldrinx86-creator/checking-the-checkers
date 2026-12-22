# Checking the checkers

**An open casebook of the bug reports one person filed against AI evaluation and research software with the help of AI models, what happened to each, and a small tool that makes a finding be rerun before it is filed.**

AI models now find bugs in research software. Some of what they find is real, some is overstated, and every report costs a maintainer time. This repository keeps the whole record, including reports that were wrong, out of scope or declined. It also keeps the checks this project now runs before filing.

## The record (public GitHub data, 17 Dec 2026)

<!-- record:start -->
| | |
|---|---|
| Public reports to research and evaluation software | **72** (63 issues, 9 pull requests) in 26 repositories (66 report groups) |
| Pull requests merged | **5** of 9 |
| Issues closed after a fix was merged (the fix is linked on GitHub or named in the closing comment) | **16** of 63 (8 closed by the reporter after someone else's fix was merged) |
| Closed as not planned | **2** |
| Still open | **48** |

Report groups with a merged fix: **18** of 66. A group is an editorial grouping (an issue and the pull request that fixed it count once); it is not an independent count of unique bugs. A merged fix shows the problem was changed upstream, not that the report alone caused the change.
<!-- record:end -->

Full tables by failure type and repository: [`casebook/STATS.md`](casebook/STATS.md). The table above is generated from [`casebook/raw/reports.json`](casebook/raw/reports.json) and [`casebook/annotations.yaml`](casebook/annotations.yaml); CI fails if they drift.

Repositories include PolicyEngine-US, OpenCompass, MTEB, TruLens, Arena-Hard-Auto, LlamaIndex, pingouin, torchmetrics, fairlearn, HELM, lm-evaluation-harness, lmms-eval, Haystack and Inspect. Four reports about other kinds of software are left out (listed in `casebook/excluded.txt`).

## Case studies

Six written from the public threads, each with what was claimed, what happened and what it teaches:

- [Inspect #5003](casebook/cases/UKGovernmentBEIS__inspect_ai__5003.md): an overclaim, corrected by the reporter, closed as intended behaviour.
- [MTEB #6153, #6154, #6182](casebook/cases/embeddings-benchmark__mteb__6153.md): a fix opened too early and closed, then the maintainer's preferred fix merged.
- [Haystack #13904](casebook/cases/deepset-ai__haystack__13904.md): a small tested fix that the maintainer improved and merged.
- [PolicyEngine-US #9705 and #12014](casebook/cases/PolicyEngine__policyengine-us__9705.md): a statute-checked fix, merged 78 days after the issue was opened.
- [LiveBench #597](casebook/cases/LiveBench__LiveBench__597.md): a reproduced bug in frozen code, declined.
- [TruLens #2830](casebook/cases/truera__trulens__2830.md): fixed by another contributor within hours.

## What's here

| Folder | What it is | Licence |
|---|---|---|
| `casebook/` | One row per report (`cases.csv`, `cases.jsonl`), a page per report, statistics, hand labels, case studies in `notes/` | CC BY 4.0 |
| `recheck/` | Python tool: claim files, recorded reruns from a fresh clone, sign-off rule, issue drafts, behavioural checks for metrics | Apache-2.0 |
| `skills/reproduce-before-reporting/` | An agent skill that tells coding agents to reproduce before they report | CC BY 4.0 |
| `guide/` | A short triage guide for maintainers receiving AI-found reports (draft) | CC BY 4.0 |
| `scripts/` | Refresh the data from GitHub and rebuild every generated file | Apache-2.0 |

The raw data holds titles, dates, states and who closed what. It holds no report bodies or comment text; read those on GitHub.

## Try it

```bash
pip install -e '.[test]'
recheck demo      # the whole flow on a toy metric (with Docker up, the first run pulls python:3.12-slim)
pytest -q
```

The demo uses simulated reviewers. It shows a finding refused (same family, no run, no verdict), rerun from a fresh clone and signed off by a (simulated) different family, and turned into an issue draft that quotes only the recorded output. It also shows two claims that can never be signed off: one whose run does not show the bug, and one whose expected output the correct code also prints (caught by the required control run).

## The method

1. One model family flags a possible bug.
2. The claim is written down ([template](examples/claim_template.yaml)): exact commit, expected and observed behaviour, a command, and what output shows the bug.
3. `recheck run` reruns it from a fresh clone at that commit. The bug command and the control each run in their own Docker container (default image `python:3.12-slim`, or `repro.image`): the clone is copied in, setup steps run in bash with `-e` and `pipefail`, then the network is cut and the command runs as one process without a shell (shell operators are refused). The containers share no files and are removed afterwards. Output must be valid UTF-8 and is kept exactly; a run whose output is over 1,000,000 characters is refused rather than cut. The record also keeps exit codes, timeouts, the image (pinned by digest) and the resolved commit, and the draft shows the same container steps so anyone can replay them. `recheck run --local` runs on this machine instead, for a quick look; sign-off refuses local runs unless you pass `--allow-local`, and then the draft says the run was not isolated.
4. `recheck signoff` passes only if a **different** model family (or a person) is named as rechecker and has recorded a verdict citing the run it read, and, recomputed from the saved output, the run printed the declared bug output while the control finished cleanly, printed its own expected output (`control_expect_stdout_contains`) and did not print the bug output. Who reviewed and who decided are self-declared in the claim file; the tool checks consistency, not identity, and run records are not tamper-proof.
5. `recheck dups` searches for existing reports; check too whether the behaviour is documented as intended and whether the code is still maintained.
6. A person records the decision: `decision: file`, `decided_by` (a name listed in `approvers.txt` beside the claim) and `decided_run` (the run id they read; a decision on an earlier run does not carry over). `recheck draft` writes the report only from a run that passes sign-off, with a plain AI-use line.

For metrics, `recheck.invariance` checks behaviour instead of code: does the score change when examples are reordered or duplicated, and does undefined input get a number when it should get NaN or an error?

## Limits

- This is one reporter's record, not a sample of AI-found bugs. It shows what happened, not how often things happen.
- The tool is new, and the cross-family rule was adopted during this work. Which model found and which rechecked each past report is not yet in the data. Some public reports say the same family found and reproduced them (TruLens #3201, #3202), and one says no simulation was run (PolicyEngine-UK #2914).
- Failure-type labels were assigned by one model family (Claude) from titles. Five were corrected after a review by another family (GPT); the rest are marked unchecked on each page.
- "Fixed" means a merged change is linked to the report on GitHub or named in its closing comment. It shows the problem was changed upstream, not that the report alone caused the change; several fixes were written by maintainers or other contributors.
- Containers stop the bug run and the control from sharing files or talking over the network while the command runs, but they are not a security boundary for hostile code, and setup steps have network access. What the command does inside its container (for example a script that swallows its own errors) is not checked, so the reviewer still has to read the commands.
- `recheck` uses the caller's environment. It records Python and Git details, but does not inventory every tool invoked. It is not a sandbox.

## How AI was used to make this

The reports were found and checked with AI models (Claude, Gemini, GPT). Jared Condon decided what was filed. This repository's code and text were drafted by Claude (Opus 5.5) and reviewed by GPT (Codex) in several rounds. Jared Condon owns it and decides what is published.

## Cite

See [`CITATION.cff`](CITATION.cff).
