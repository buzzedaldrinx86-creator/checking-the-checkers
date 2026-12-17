---
name: reproduce-before-reporting
description: Use before reporting a bug you found in someone else's research or evaluation software. Makes you pin a commit, rerun it from a fresh clone, check it behaviourally, search for duplicates and intended behaviour, and hand it to a different model family and a person before anything is filed.
---

# Reproduce before reporting

You think you found a bug in a library you don't maintain. A report costs the maintainers time even when it is right. Do these steps in order, and stop at the first one that fails.

1. **Write the claim file** (`examples/claim_template.yaml`). Pin an exact commit hash, in quotes, never a branch. State what correct behaviour is and where that is written down (docstring, documentation, paper, statute). If you can't say where, you have an opinion, not a bug. Set at least one expectation that the output must meet, and a control command (the same check on input that should be fine) with the output it prints when correct (`control_expect_stdout_contains`). Both are single commands run without a shell: no pipes, `;` or `bash -c`; preparation goes in `setup`.
2. **Rerun from a fresh clone.** Run `recheck run claim.yaml --out run.json`. Don't reuse your working directory, cached outputs or an environment you have already edited. Keep the record, including if it fails.
3. **Check behaviour, not code.** Where the bug is about a score, use `recheck.invariance`. Does the score survive reordering and duplication? Does undefined input give NaN or an error, while valid input of the same shape still scores? A failed property is stronger evidence than a reading of the code.
4. **Check it is a bug and still matters.** Is the behaviour documented as intended? Is the code path still maintained, or frozen? Run `recheck dups claim.yaml` and also check the project's open pull requests.
5. **Hand it to a different model family.** It must rerun the claim itself. `recheck signoff claim.yaml run.json` refuses a same-family sign-off, and it refuses a run record from a different version of the claim or one that did not show the bug.
6. **A person decides.** Only a person files. `recheck signoff --filing` refuses unless `decision: file`, `decided_by` names a person listed in `approvers.txt`, and `decided_run` names the run they read. `recheck draft` writes the report from the recorded run and says plainly how AI was used; keep that line.
7. **Before opening a pull request, propose the fix in the issue** unless the project asks for pull requests directly.

Never file from a summary of a run instead of the run. Never widen a claim beyond what the reproduction shows. Never say "fixed" for anything a maintainer has not merged.

If a report turns out to be overstated, correct it in public on the thread as soon as you know.
