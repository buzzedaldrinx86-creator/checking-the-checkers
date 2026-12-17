"""`recheck demo`: the whole flow on a toy metric, in a temporary git repository.

The rechecker and the person deciding are simulated here; in real use they record their own
verdict and decision in the claim file. Shows the invariance checks catching two bug types, then a claim being refused until a
different family's recorded run shows the declared bug output and a control run does not.
Also shows two claims that must never be signed off: one whose run does not show the bug,
and one whose expectation is too loose to tell the bug from correct behaviour.
Needs git. Makes no network calls.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from . import invariance, toy_metrics as tm
from .claim import Claim
from .draft import NotReproduced, render
import os

from . import runner
from .runner import run_id
from .signoff import signoff_problems

CLAIM = """\
id: toy-order-dependence
repo: {repo}
commit: "{commit}"
summary: buggy_corpus_f1 gives a different corpus score when the same examples are reordered
expected: The corpus score is the same for any order of (prediction, reference) pairs.
observed: Reversing the three examples changes the score.
keywords: [corpus_f1, order]
repro:
  run: {py} toy_metrics.py order {flag}
  control_run: {py} toy_metrics.py --fixed order
  control_expect_stdout_contains: ["order-invariant"]
  expect_stdout_contains: [{expect}]
finder: {{family: claude, model: "Opus 5.5"}}
rechecker: {{family: {rechecker}, model: "{model}"}}
verdict: {verdict}
reviewed_run: "{reviewed}"
decision: {decision}
decided_by: "{decided}"
decided_run: "{decided_run}"
"""


def say(title: str) -> None:
    print(f"\n== {title}")


def show(label: str, problems: list[str]) -> None:
    print(f"   {label}: " + ("SIGNED OFF" if not problems else "refused\n     - " + "\n     - ".join(problems)))


def main() -> int:
    if shutil.which("git") is None:
        print("the demo needs git")
        return 2
    say("1. Invariance checks on two buggy metrics and their fixed versions")
    for name, fn in [("buggy_corpus_f1", tm.buggy_corpus_f1), ("fixed_corpus_f1", tm.fixed_corpus_f1)]:
        r = invariance.order_invariant(fn, tm.PREDS, tm.REFS)
        print(f"   {name:16} order_invariant: {'pass' if r else 'FAIL'} ({r.detail})")
    for name, fn in [("buggy_overlap", tm.buggy_overlap), ("fixed_overlap", tm.fixed_overlap)]:
        r = invariance.undefined_not_scored(fn, ["a b"], [""], control=(["a b"], ["a c"]))
        print(f"   {name:16} undefined_not_scored: {'pass' if r else 'FAIL'} ({r.detail})")

    with tempfile.TemporaryDirectory(prefix="recheck-demo-") as tmp:
        repo = Path(tmp) / "toy"
        repo.mkdir()
        shutil.copy(Path(tm.__file__), repo / "toy_metrics.py")
        g = ["git", "-C", str(repo), "-c", "user.email=demo@example.invalid", "-c", "user.name=demo"]
        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
        subprocess.run(g + ["add", "."], check=True)
        subprocess.run(g + ["commit", "-qm", "toy"], check=True)
        sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        docker_up = shutil.which("docker") is not None and \
            subprocess.run(["docker", "info"], capture_output=True).returncode == 0
        isolate = "docker" if docker_up else "none"
        if not docker_up:
            # A real sign-off needs containers; the demo shows the flow locally and says so.
            os.environ["RECHECK_ALLOW_LOCAL"] = "1"
            print("\n   (Docker is not running, so this demo runs both sides on this machine and accepts that;"
                  "\n    a real sign-off refuses local runs.)")
        py = "python3" if (docker_up or shutil.which("python3")) else sys.executable

        def run_claim(c):
            return runner.run_claim(c, isolate=isolate)
        (Path(tmp) / "approvers.txt").write_text("# names allowed to decide to file\nSam Example\n")

        def claim(name: str, rechecker="gpt", model="GPT-6.3", flag="", expect='"ORDER-DEPENDENT"',
                  verdict="pending", reviewed="", decision="pending", decided="", decided_run="") -> Claim:
            p = Path(tmp) / f"{name}.yaml"
            p.write_text(CLAIM.format(repo=repo, commit=sha[:12], py=py, flag=flag, expect=expect,
                                      rechecker=rechecker, model=model, verdict=verdict, reviewed=reviewed,
                                      decision=decision, decided=decided, decided_run=decided_run))
            return Claim.load(p)

        say("2. The finder's own family as rechecker, no run yet")
        show("sign-off", signoff_problems(claim("same", rechecker="claude", model="Opus 5.5"), None))

        say("3. A different family reruns it from a fresh clone; the run is recorded")
        c = claim("main")
        rec = run_claim(c)
        print(f"   run: status {rec.status}, commit {rec.commit_resolved[:12]}, bug output matched: "
              f"{rec.matched_expectations}, control matched: {rec.control_matched}")
        print(textwrap.indent(rec.run.stdout_tail.strip(), "   | "))
        rid = run_id(rec)
        print(f"   run id {rid} (the rechecker cites it when recording the verdict)")
        show("sign-off before the rechecker records a verdict", signoff_problems(c, rec))
        # Same claim with review fields filled in; review fields are outside the hash, so the record still fits.
        c = claim("main", verdict="reproduced", reviewed=rid)
        show("sign-off after the (simulated) rechecker's verdict", signoff_problems(c, rec))
        show("ready to file", signoff_problems(c, rec, filing=True))
        c = claim("main", verdict="reproduced", reviewed=rid, decision="file", decided="Sam Example", decided_run=rid)
        show("ready to file, after a (simulated) person decides to file", signoff_problems(c, rec, filing=True))

        say("4. The same claim run against the fixed metric: no bug output")
        c4 = claim("fixed", flag="--fixed")
        r4 = run_claim(c4)
        c4 = claim("fixed", flag="--fixed", verdict="reproduced", reviewed=run_id(r4))
        show("sign-off", signoff_problems(c4, r4))

        say("5. A loose expectation ('forward') that the correct code also prints")
        c5 = claim("loose", expect='"forward"')
        r5 = run_claim(c5)
        c5 = claim("loose", expect='"forward"', verdict="reproduced", reviewed=run_id(r5))
        show("sign-off", signoff_problems(c5, r5))
        try:
            render(c5, r5)
        except NotReproduced:
            print("   draft: refused")

        say("6. Issue draft, generated only from the passing record")
        print(textwrap.indent(render(c, rec), "   "))
    return 0


if __name__ == "__main__":
    sys.exit(main())
