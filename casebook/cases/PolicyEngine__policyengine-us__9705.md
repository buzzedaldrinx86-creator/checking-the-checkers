# American Opportunity Credit is 40% refundable for a filer to whom section 1(g) applies (25A(i) bars it)

- Report: [PolicyEngine/policyengine-us#9705](https://github.com/PolicyEngine/policyengine-us/issues/9705) (issue, bug)
- Opened 2026-09-30, closed 2026-12-17 (77.9 days)
- GitHub status: **Issue closed as completed**
- What happened: fixed: closed by maintainer when PR #12014 (this project's) was merged
- Failure type: `rules-as-code`: Encoded law or policy disagrees with the statute or official worksheet.
- Labels: single family (Claude), from title; not yet checked by another family
- Same underlying problem as: PolicyEngine/policyengine-us#12014

## Case study

**What was claimed.** PolicyEngine-US made 40% of the American Opportunity Credit refundable for every filer. 26 U.S.C. 25A(i) says the refundable part does not apply to a taxpayer who is a child to whom section 1(g) applies. For a 17-year-old single filer in 2024 with a $2,500 credit, the model gave $1,000 refundable where the statute gives $0. The report quoted the statute, linked the code at a pinned commit, and said the case assumed section 1(g)(2) applies, since the model has no input for whether a parent is alive.

**What happened.** The issue was opened on 30 Sep 2026. Apart from the reporter's own AI-use note, nobody replied. On 8 Dec the reporter opened a fix (#12014). The fix reused the model's existing section 1(g)(2) test, which California's alternative minimum tax already uses. It added a failing-then-passing test case and a control case (the same filer aged 30, unchanged). It said plainly what it did not fix: the model assumes a living parent, and treats the support test as met when support costs are not reported, as the existing test already does. It listed the test suites run (more than 3,000 federal tests passing). A maintainer merged it on 17 Dec 2026, 78 days after the issue was opened and about eight days after the pull request, which closed the issue.

**What it teaches.** In rules-as-code, the reference is the statute, so a report can be checked by anyone who reads the cited subsection. A control case and a "not changed here" section made the limits of the fix visible to the reviewer. Of this project's nine PolicyEngine-US issues, seven were closed after a merged fix. For five of them, the reporter found the maintainer pull requests that fixed them (four distinct pull requests: #9702 and #9703 were both fixed by #10306), rechecked the example on main and named the pull request when closing the issue.

Links: [#9705](https://github.com/PolicyEngine/policyengine-us/issues/9705), [#12014](https://github.com/PolicyEngine/policyengine-us/pull/12014), [25A(i)](https://www.law.cornell.edu/uscode/text/26/25A#i).
