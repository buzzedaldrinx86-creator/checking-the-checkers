"""recheck: rerun a suspected bug from a clean checkout before anyone reports it.

  recheck validate CLAIM.yaml              is the claim file complete?
  recheck run CLAIM.yaml --out REC.json    rerun it at its commit and record what happened
  recheck signoff CLAIM.yaml REC.json      may it go upstream? (add --filing to need a person's decision)
  recheck draft CLAIM.yaml REC.json        print an issue draft (only from a passing record)
  recheck dups CLAIM.yaml                  search GitHub for existing reports (needs gh)
  recheck demo                             run the whole flow on a toy metric
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import draft, dups, runner
from .claim import Claim
from .claim import load_approvers
from .signoff import signoff_problems


def _report(p: list[str]) -> int:
    for x in p:
        print("-", x)
    print("OK" if not p else f"{len(p)} problem(s)")
    return 0 if not p else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="recheck", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["validate", "run", "signoff", "draft", "dups", "demo"])
    ap.add_argument("claim", nargs="?")
    ap.add_argument("record", nargs="?")
    ap.add_argument("--out", help="run: where to write the run record (default CLAIM_ID.run.json)")
    ap.add_argument("--filing", action="store_true", help="signoff: also require a person's decision")
    ap.add_argument("--local", action="store_true",
                    help="run: on this machine instead of in containers (quick check; cannot be signed off)")
    ap.add_argument("--allow-local", action="store_true",
                    help="signoff/draft: accept a local run (the draft then says it was not isolated)")
    ap.add_argument("--approvers", help="file of names allowed to decide to file (default: approvers.txt beside the claim)")
    a = ap.parse_args(argv)
    if a.command == "demo":
        from .demo import main as demo
        return demo()
    if not a.claim:
        ap.error("this command needs a claim file")
    try:
        c = Claim.load(a.claim)
    except (ValueError, TypeError) as e:
        print("cannot read claim file:", e)
        return 2
    if a.command == "validate":
        return _report(c.problems())
    if a.command == "run":
        rec = runner.run_claim(c, isolate="none" if a.local else "docker")
        out = Path(a.out or f"{c.id}.run.json")
        runner.save(rec, out)
        print(f"status {rec.status}; matched the declared bug output: {rec.matched_expectations}; "
              f"control also matched: {rec.control_matched}; run id {runner.run_id(rec)}; record: {out}")
        for n in rec.expectation_notes:
            print(" -", n)
        return 0 if rec.matched_expectations else 1
    if a.command == "dups":
        for d in dups.search(c):
            print(f"{d['state']:6} {d['url']}  {d['title']}")
        return 0
    rec = runner.RunRecord.load(a.record) if a.record else None
    appr = load_approvers(a.approvers) if a.approvers else None
    if a.command == "signoff":
        return _report(signoff_problems(c, rec, filing=a.filing, approvers=appr, allow_local=a.allow_local or None))
    try:
        print(draft.render(c, rec, approvers=appr, allow_local=a.allow_local or None))
        return 0
    except draft.NotReproduced as e:
        print(e)
        return 1


if __name__ == "__main__":
    sys.exit(main())
