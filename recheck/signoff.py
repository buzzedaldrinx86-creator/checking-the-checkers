"""The sign-off rule: a finding goes upstream only after a different model family (or a person)
has rerun it from a fresh clone, and the recorded run shows the declared bug output while a
control run (the same check on input that should be fine) does not.

Sign-off is bound to a run record of this claim (review fields such as the verdict and the
person's decision are excluded from the hash, so they can be filled in after the run).
"""
from __future__ import annotations

import hashlib
import os

from .claim import Claim, load_approvers, name_problem, norm
from .runner import RunRecord, check_expectations, control_problems, run_id


def signoff_problems(c: Claim, rec: RunRecord | None, *, filing: bool = False,
                     approvers: set[str] | None = None, allow_local: bool | None = None) -> list[str]:
    """Reasons this claim may not go upstream yet. Empty list means it passes."""
    p = list(c.problems())
    f = norm(c.finder.family)
    r = norm(c.rechecker.family)
    if not r:
        p.append("no rechecker: someone other than the finder must rerun it")
    elif r == f and f != "human":
        p.append(f"finder and rechecker are both '{f}': a different family must recheck")
    elif r == f == "human" and norm(c.finder.model) == norm(c.rechecker.model):
        p.append("the same person found and rechecked it: a different person or model family must recheck")
    if not c.repro.control_run.strip():
        p.append("no control: add repro.control_run, a command that should NOT show the bug "
                 "(for example the same check on valid input); it shows the expectations can tell the two apart")
    if c.verdict != "reproduced":
        p.append(f"verdict is '{c.verdict}': the rechecker must read the run record and set it to 'reproduced'")
    if rec is None:
        p.append("no run record: run `recheck run CLAIM --out RECORD.json` first")
    else:
        if rec.claim_sha256 != c.source_sha256:
            p.append("run record is for a different version of this claim; rerun it")
        if allow_local is None:
            allow_local = os.environ.get("RECHECK_ALLOW_LOCAL") == "1"
        for label, step in (("run", rec.run), ("control", rec.control)):
            if step is not None and step.exit_code in (126, 127):
                p.append(f"the {label} exited {step.exit_code}, which also means the program could not be started; "
                         "inconclusive (make the bug show in output, not a 126/127 exit)")
        if rec.isolation != "docker" and not allow_local:
            p.append("the run was not isolated: rerun with containers (the default) so the bug run and the "
                     "control cannot share files")
        if rec.outside_writes:
            p.append(f"new files appeared in the shared temp folder during the runs ({rec.outside_writes[:5]}): "
                     "the run and the control may have shared files; inconclusive (rerun when nothing else is writing there)")
        if rec.status != "ran":
            p.append(f"run record status is '{rec.status}', not 'ran'")
        else:
            # Recompute from the saved output rather than trusting the saved flags.
            if hashlib.sha256(rec.stdout.encode()).hexdigest() != rec.stdout_sha256:
                p.append("saved output does not match its hash (output over the size limit, or the record was edited)")
            ok, notes = check_expectations(c, rec.run, rec.stdout)
            if not ok:
                p.append("the recorded run did not match the declared bug output: " + "; ".join(notes))
            if ok != rec.matched_expectations:
                p.append("the record's matched_expectations flag disagrees with its saved output")
            if c.repro.control_run.strip():
                if hashlib.sha256(rec.control_stdout.encode()).hexdigest() != rec.control_stdout_sha256:
                    p.append("saved control output does not match its hash")
                p += control_problems(c, rec.control, rec.control_stdout)
                # Matching depends on the Python that runs it (Unicode tables change between versions),
                # so the record's own verdict at run time must also agree: a control that matched the
                # bug output when it ran is never signed off by recomputing it somewhere else.
                if rec.control_matched is not False:
                    p.append("the record does not confirm a nonmatching control; rerun before signing off")
        if c.verdict == "reproduced" and c.reviewed_run.strip() != run_id(rec):
            p.append(f"reviewed_run must name the run the rechecker read: set it to {run_id(rec)} "
                     "after reading that run record")
        if rec.rechecker_model.strip() != c.rechecker.model.strip():
            p.append(f"run record names rechecker model '{rec.rechecker_model}', claim names '{c.rechecker.model}'")
        if rec.rechecker_family != r:
            p.append(f"run record names rechecker '{rec.rechecker_family}', claim names '{r}'")
        if rec.commit_resolved and not rec.commit_resolved.startswith(c.commit.strip()):
            p.append("run record commit does not match the claim's commit")
    if filing:
        if c.decision != "file":
            p.append(f"decision is '{c.decision}': a person must set it to 'file'")
        why = name_problem(c.decided_by)
        if why:
            p.append(f"no person named in decided_by ({why}); it should hold a name, not a decision")
        allowed = approvers if approvers is not None else load_approvers(_approvers_path(c))
        if not allowed:
            p.append("no approvers list: put the names allowed to decide, one per line, in approvers.txt beside "
                     "the claim file (or pass --approvers FILE)")
        elif norm(c.decided_by) not in {norm(a) for a in allowed}:
            p.append(f"decided_by '{c.decided_by.strip()}' is not in the approvers list")
        if rec is not None and c.decided_run.strip() != run_id(rec):
            p.append(f"decided_run must name the run the person read before deciding: {run_id(rec)} "
                     "(a decision on an earlier run does not carry over)")
    return p


def _approvers_path(c: Claim):
    path = getattr(c, "_path", None)
    return None if path is None else path.parent / "approvers.txt"
