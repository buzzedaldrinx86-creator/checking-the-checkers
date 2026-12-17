# NOANSWER and INCORRECT share reduced numeric output; frequency() preserves refusal share separately

- Report: [UKGovernmentBEIS/inspect_ai#5003](https://github.com/UKGovernmentBEIS/inspect_ai/issues/5003) (issue, bug)
- Opened 2026-08-23, closed 2026-09-01 (9.5 days)
- GitHub status: **Issue closed as not planned**
- What happened: withdrawn in part: reporter posted a correction narrowing the claim; collaborator closed it as a narrowed duplicate of #4981 (not planned)
- Failure type: `other`: Anything else.
- Labels: corrected after outside-family (GPT) review
- First reply from someone else after 0.9 days (CONTRIBUTOR)

## Case study

**What was claimed.** That Inspect's reduced numeric output gives a model's refusals (NOANSWER) the same value as wrong answers (INCORRECT), and that this hides refusal behaviour.

**What happened.** The report was opened on 23 August 2026. Early the next day an outside contributor reproduced the mapping and traced it in the scorer code. Later that day the reporter posted a public correction: the first version had claimed more than the code supported, including a claim about variance, and the correction withdrew those parts. On 1 September a collaborator closed the issue as not planned, as a narrowed duplicate of #4981. They cited the reporter's follow-up and said the NOANSWER/INCORRECT mapping is documented and intended, and that `frequency()` already keeps the refusal share separately.

**What it teaches.** An AI-assisted report can be partly wrong while the behaviour under it is real. The closing comment cited the reporter's correction. Two habits from this case are now rules in this project: check whether the behaviour is documented as intended before calling it a bug, and correct an overclaim in public as soon as it is found. This is why `recheck` asks for an `expected` field the reporter must justify, and why the casebook records "withdrawn in part" rather than counting this as a rejection of a correct report.

Links: [#5003](https://github.com/UKGovernmentBEIS/inspect_ai/issues/5003), [#4981](https://github.com/UKGovernmentBEIS/inspect_ai/issues/4981).
