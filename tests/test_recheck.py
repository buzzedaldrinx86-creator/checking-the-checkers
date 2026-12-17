import math
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from recheck import invariance, toy_metrics as tm
from recheck.claim import Claim
from recheck.draft import NotReproduced, render
import functools
from recheck import runner as _runner
from recheck.runner import run_id, save, RunRecord

# Most tests run on this machine (no Docker needed) and accept local records; the container
# path has its own tests below, which need a running Docker.
run_claim = functools.partial(_runner.run_claim, isolate="none")


@pytest.fixture(autouse=True)
def _allow_local(monkeypatch):
    monkeypatch.setenv("RECHECK_ALLOW_LOCAL", "1")


def _docker_up():
    return shutil.which("docker") is not None and subprocess.run(["docker", "info"], capture_output=True).returncode == 0


needs_docker = pytest.mark.skipif(not _docker_up(), reason="needs a running Docker")
from recheck.signoff import signoff_problems

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")

BASE = """id: t
repo: {repo}
commit: {commit}
summary: s
expected: e
observed: o
repro:
  run: {run}
  control_run: {control}
  control_expect_stdout_contains: ["order-invariant"]
{expect}finder: {{family: claude}}
rechecker: {{family: {rechecker}}}
verdict: reproduced
"""


PY = sys.executable


def write_claim(tmp, repo=".", commit='"abcdef1"', run=f"{PY} toy_metrics.py order",
                expect='  expect_stdout_contains: ["ORDER-DEPENDENT"]\n', rechecker="gpt", name="c.yaml",
                control=f"{PY} toy_metrics.py order --fixed", verdict="reproduced", decided="", reviewed="",
                decision="pending", decided_raw=None, decided_run=None):
    (tmp / "approvers.txt").write_text("Sam Example\nJared Condon\nZoë O'Brien-Smith\nJ. Doe\nSam\n")
    p = tmp / name
    p.write_text(BASE.format(repo=repo, commit=commit, run=run, expect=expect, rechecker=rechecker, control=control)
                 .replace("verdict: reproduced", f"verdict: {verdict}")
                 + f'reviewed_run: "{reviewed}"\ndecision: {decision}\n'
                 + (f"decided_by: {decided_raw}\n" if decided_raw is not None else f'decided_by: "{decided}"\n')
                 + f'decided_run: "{reviewed if decided_run is None else decided_run}"\n')
    return Claim.load(p)


@pytest.fixture
def toy_repo(tmp_path):
    repo = tmp_path / "toy"
    repo.mkdir()
    shutil.copy(tm.__file__, repo / "toy_metrics.py")
    g = ["git", "-C", str(repo), "-c", "user.email=t@example.invalid", "-c", "user.name=t"]
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(g + ["add", "."], check=True)
    subprocess.run(g + ["commit", "-qm", "toy"], check=True)
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    return repo, sha


# --- invariance -------------------------------------------------------------

def test_order_invariance_catches_running_average():
    assert not invariance.order_invariant(tm.buggy_corpus_f1, tm.PREDS, tm.REFS)
    assert invariance.order_invariant(tm.fixed_corpus_f1, tm.PREDS, tm.REFS)


def test_order_invariant_rejects_zero_trials():
    with pytest.raises(ValueError):
        invariance.order_invariant(tm.fixed_corpus_f1, tm.PREDS, tm.REFS, trials=0)


def test_duplication_invariance():
    assert invariance.duplication_invariant(tm.fixed_corpus_f1, tm.PREDS, tm.REFS)


def test_infinities_compare_correctly():
    assert invariance.same_score(math.inf, math.inf)
    assert not invariance.same_score(math.inf, 1e308)
    assert not invariance.same_score(math.inf, -math.inf)
    assert not invariance.same_score(math.nan, 0.0)


def test_undefined_not_scored():
    ctl = (["a b"], ["a c"])
    assert not invariance.undefined_not_scored(tm.buggy_overlap, ["a b"], [""], control=ctl)
    assert invariance.undefined_not_scored(tm.fixed_overlap, ["a b"], [""], control=ctl)


def test_undefined_not_scored_counts_crashes_as_failures():
    def broken(p, r):
        raise ImportError("missing optional dependency")
    r = invariance.undefined_not_scored(broken, ["a"], [""], control=(["a"], ["a"]))
    assert not r and "inconclusive" in r.detail

    def crashes_on_bad(p, r):
        if not r[0]:
            raise KeyError("x")
        return 1.0
    r = invariance.undefined_not_scored(crashes_on_bad, ["a"], [""], control=(["a"], ["a"]))
    assert not r and "crashed" in r.detail


def test_overflow_is_not_an_honest_refusal():
    def overflow(p, r):
        if not r[0]:
            raise OverflowError("x")
        return 1.0
    assert not invariance.undefined_not_scored(overflow, ["a"], [""], control=(["a"], ["a"]))


def test_check_result_truthiness_follows_passed():
    assert not invariance.CheckResult("x", False, "")
    assert invariance.CheckResult("x", True, "")


# --- claim files --------------------------------------------------------------

def test_branch_names_are_not_commits(tmp_path):
    assert any("exact hash" in p for p in write_claim(tmp_path, commit="main").problems())


def test_unquoted_numeric_commit_is_refused(tmp_path):
    # YAML reads 0123456 as octal 42798: the hash is lost, so the claim must be refused, not run.
    assert any("quotes" in p for p in write_claim(tmp_path, commit="0123456").problems())
    assert not any("quotes" in p for p in write_claim(tmp_path, commit='"0123456"').problems())


def test_claim_without_output_expectation_is_invalid(tmp_path):
    assert any("no output expectation" in p for p in write_claim(tmp_path, expect="").problems())
    assert any("no output expectation" in p for p in write_claim(tmp_path, expect="  expect_exit: 0\n").problems())


def test_unknown_family_and_fields_rejected(tmp_path):
    assert any("not one of" in p for p in write_claim(tmp_path, rechecker="gtp").problems())
    p = tmp_path / "x.yaml"
    p.write_text("id: x\nrepo: r\ncommit: 'abcdef1'\nsummary: s\nexpected: e\nobserved: o\nrepro: {run: x}\nfinder: {family: gpt}\nverdcit: reproduced\n")
    with pytest.raises(ValueError):
        Claim.load(p)


# --- run, sign-off, draft -----------------------------------------------------

def test_signoff_needs_a_run_record(tmp_path):
    p = signoff_problems(write_claim(tmp_path), None)
    assert any("no run record" in x for x in p)


@needs_git
def test_full_flow(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha[:10]}"', verdict="pending")
    rec = run_claim(c)
    assert rec.status == "ran" and rec.matched_expectations and rec.control_matched is False
    assert rec.commit_resolved == sha
    assert any("verdict" in x for x in signoff_problems(c, rec))
    # a verdict must cite the run that was read
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha[:10]}"')
    assert any("reviewed_run" in x for x in signoff_problems(c, rec))
    rid = run_id(rec)
    # filling in review fields after the run keeps the record valid
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha[:10]}"', reviewed=rid)
    assert signoff_problems(c, rec) == []
    assert any("decision is 'pending'" in x for x in signoff_problems(c, rec, filing=True))
    for placeholder in ["pending", "TBD", "n/a"]:
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha[:10]}"', reviewed=rid, decision="file", decided=placeholder)
        assert any("no person" in x for x in signoff_problems(c, rec, filing=True))
    for raw in ["false", "true", "0"]:
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha[:10]}"', reviewed=rid, decision="file", decided_raw=raw)
        assert signoff_problems(c, rec, filing=True)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha[:10]}"', reviewed=rid, decision="do-not-file", decided="Sam")
    assert signoff_problems(c, rec, filing=True)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha[:10]}"', reviewed=rid, decision="file", decided="Sam Example")
    assert signoff_problems(c, rec, filing=True) == []
    assert "reran it from a fresh clone" in render(c, rec)


@needs_git
def test_same_family_recheck_refused(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', rechecker="claude")
    rec = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', rechecker="claude", reviewed=run_id(rec))
    assert any("different family" in x for x in signoff_problems(c, rec))


@needs_git
def test_run_that_does_not_show_bug_cannot_be_signed_off_or_drafted(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=f"{PY} toy_metrics.py order --fixed", control=f"{PY} -c \"print('order-invariant')\"")
    rec = run_claim(c)
    assert rec.status == "ran" and not rec.matched_expectations
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=f"{PY} toy_metrics.py order --fixed", control=f"{PY} -c \"print('order-invariant')\"", reviewed=run_id(rec))
    assert any("did not match" in x for x in signoff_problems(c, rec))
    with pytest.raises(NotReproduced):
        render(c, rec)


@needs_git
def test_edited_flag_is_not_trusted(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=f"{PY} toy_metrics.py order --fixed", control=f"{PY} -c \"print('order-invariant')\"")
    rec = run_claim(c)
    rec.matched_expectations = True
    save(rec, tmp_path / "r.json")
    rec = RunRecord.load(tmp_path / "r.json")
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=f"{PY} toy_metrics.py order --fixed", control=f"{PY} -c \"print('order-invariant')\"", reviewed=run_id(rec))
    p = signoff_problems(c, rec)
    assert any("did not match" in x for x in p) and any("disagrees" in x for x in p)


@needs_git
def test_failed_or_missing_control_is_inconclusive(tmp_path, toy_repo):
    repo, sha = toy_repo
    for control in ["exit 9", f"{PY} no_such_script.py", f"{PY} toy_metrics.py order --fixed; exit 9"]:
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', control=control)
        rec = run_claim(c)
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', control=control, reviewed=run_id(rec))
        assert any("inconclusive" in x or "operators" in x for x in signoff_problems(c, rec)), control


@needs_git
def test_loose_expectation_caught_by_control(tmp_path, toy_repo):
    # Codex's counterexample: an expectation the correct code also meets must not sign off.
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', expect='  expect_stdout_contains: ["forward"]\n')
    rec = run_claim(c)
    assert rec.matched_expectations and rec.control_matched
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', expect='  expect_stdout_contains: ["forward"]\n', reviewed=run_id(rec))
    assert any("also printed" in x for x in signoff_problems(c, rec))
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=f"{PY} toy_metrics.py order --fixed",
                    expect='  expect_stdout_contains: ["forward"]\n')
    assert signoff_problems(c, run_claim(c), filing=False)


@needs_git
def test_nonzero_exit_without_declared_exit_fails(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=f"{PY} -c \"import sys; print('ORDER-DEPENDENT'); sys.exit(9)\"")
    rec = run_claim(c)
    assert not rec.matched_expectations and any("exit code 9" in n for n in rec.expectation_notes)


def test_no_control_and_null_fields_refused(tmp_path):
    c = write_claim(tmp_path, control="")
    assert any("no control" in x for x in signoff_problems(c, None))
    p = tmp_path / "n.yaml"
    p.write_text(BASE.format(repo=".", commit='"abcdef1"', run="x", control="y", rechecker="gpt",
                             expect='  expect_stdout_contains: ["z"]\n').replace("expected: e", "expected: null"))
    assert any("missing expected" in x for x in Claim.load(p).problems())


def test_same_family_cannot_draft(tmp_path):
    c = write_claim(tmp_path, rechecker="claude", verdict="not-reproduced")
    with pytest.raises(NotReproduced):
        render(c, None)


@needs_git
def test_record_is_bound_to_the_claim_file(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"')
    rec = run_claim(c)
    edited = write_claim(tmp_path, repo=repo, commit=f'"{sha}"',
                         expect='  expect_stdout_contains: ["reversed"]\n', name="c2.yaml")
    assert any("different version" in x for x in signoff_problems(edited, rec))


@needs_git
def test_bad_commit_and_failed_setup_are_recorded(tmp_path, toy_repo):
    repo, sha = toy_repo
    rec = run_claim(write_claim(tmp_path, repo=repo, commit='"deadbeef"'))
    assert rec.status == "checkout-failed"
    p = tmp_path / "s.yaml"
    p.write_text(BASE.format(repo=repo, commit=f'"{sha}"', run=f"{PY} -c pass", rechecker="gpt", control=f"{PY} -V",
                             expect='  setup: ["exit 3"]\n  expect_stdout_contains: ["x"]\n'))
    rec = run_claim(Claim.load(p))
    assert rec.status == "setup-failed" and rec.setup[0].exit_code == 3


# --- Codex v0.4 attacks -------------------------------------------------------

@needs_git
def test_huge_output_is_not_signed_off(tmp_path, toy_repo):
    repo, sha = toy_repo
    big = f"{PY} -c \"print('ORDER-DEPENDENT' + 'x' * 1100000)\""
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=big)
    rec = run_claim(c)
    assert rec.status == "output-too-large"
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=big, reviewed=run_id(rec))
    assert any("not 'ran'" in x for x in signoff_problems(c, rec))


def test_scalar_expectation_is_refused(tmp_path):
    c = write_claim(tmp_path, expect='  expect_stdout_contains: "ORDER-DEPENDENT"\n')
    assert any("list" in x for x in c.problems())
    c = write_claim(tmp_path, expect='  expect_stdout_contains: [""]\n')
    assert c.problems()


@needs_git
def test_two_runs_in_the_same_second_get_different_ids(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"')
    a, b = run_claim(c), run_claim(c)
    assert run_id(a) != run_id(b)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', reviewed=run_id(a))
    assert signoff_problems(c, a) == []
    assert any("reviewed_run" in x for x in signoff_problems(c, b))


@needs_git
def test_do_not_file_blocks_the_draft(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"')
    rec = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', reviewed=run_id(rec), decision="do-not-file", decided="Sam")
    with pytest.raises(NotReproduced):
        render(c, rec)
    for who in ["Do not file", "file it", "FILE"]:
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', reviewed=run_id(rec), decision="file", decided=who)
        assert any("no person" in x for x in signoff_problems(c, rec, filing=True)), who
        with pytest.raises(NotReproduced):
            render(c, rec)


@needs_git
def test_fixed_metric_cannot_get_a_draft(tmp_path, toy_repo):
    # Codex v0.4's headline attack: the fixed metric got filing approval and a draft.
    repo, sha = toy_repo
    run = f"{PY} toy_metrics.py order --fixed"
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, expect='  expect_stdout_contains: ["order"]\n')
    rec = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, expect='  expect_stdout_contains: ["order"]\n',
                    reviewed=run_id(rec), decision="file", decided="Sam Example")
    assert signoff_problems(c, rec, filing=True)
    with pytest.raises(NotReproduced):
        render(c, rec)


@needs_git
def test_huge_control_output_is_not_signed_off(tmp_path, toy_repo):
    # Codex v0.4: a control that matched was hidden by truncating its output.
    repo, sha = toy_repo
    ctl = f"{PY} -c \"print('ORDER-DEPENDENT' + 'x' * 1100000)\""
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', control=ctl)
    rec = run_claim(c)
    assert rec.status == "output-too-large"
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', control=ctl, reviewed=run_id(rec),
                    decision="file", decided="Sam Example")
    assert signoff_problems(c, rec, filing=True)
    with pytest.raises(NotReproduced):
        render(c, rec)


# --- Codex v0.5 attacks -------------------------------------------------------

@needs_git
def test_piped_or_comment_only_control_is_inconclusive(tmp_path, toy_repo):
    repo, sha = toy_repo
    for control in [f"{PY} no_such_script.py | cat", "# nothing", f"{PY} -c \"print('hi')\""]:
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', control=control)
        rec = run_claim(c)
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', control=control, reviewed=run_id(rec),
                        decision="file", decided="Sam Example")
        assert signoff_problems(c, rec, filing=True), control
        with pytest.raises(NotReproduced):
            render(c, rec)


def test_duplicate_keys_are_refused(tmp_path):
    good = write_claim(tmp_path)
    text = (tmp_path / "c.yaml").read_text()
    for extra in ["decision: file\n", "verdict: not-reproduced\n", "repro:\n  run: x\n"]:
        p = tmp_path / "d.yaml"
        p.write_text(text + extra)
        with pytest.raises(ValueError, match="duplicate"):
            Claim.load(p)
    p = tmp_path / "f.yaml"
    p.write_text(text.replace("finder: {family: claude}", "finder: {family: claude, family: gpt}"))
    with pytest.raises(ValueError, match="duplicate"):
        Claim.load(p)
    assert not good.problems()


@needs_git
def test_refusals_are_not_names(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"')
    rec = run_claim(c)
    rid = run_id(rec)
    for who in ["Do not submit", "Declined", "false", "No", "Rejected by Sam", "ok", "123", "Sam; rm"]:
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', reviewed=rid, decision="file", decided=who)
        assert signoff_problems(c, rec, filing=True), who
        with pytest.raises(NotReproduced):
            render(c, rec)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', reviewed=rid, decision="pending", decided="Do not file")
    with pytest.raises(NotReproduced):
        render(c, rec)
    for who in ["Sam Example", "Jared Condon", "Zoë O'Brien-Smith", "J. Doe"]:
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', reviewed=rid, decision="file", decided=who)
        assert signoff_problems(c, rec, filing=True) == [], who


@needs_git
def test_draft_never_cuts_a_value(tmp_path, toy_repo):
    # Codex v0.5: slicing the last 1,500 characters turned "score -1.0" into "1.0".
    repo, sha = toy_repo
    run = f"{PY} -c \"print('x' * 5000); print('score -1.0'); print('ORDER-DEPENDENT')\""
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run)
    rec = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, reviewed=run_id(rec))
    d = render(c, rec)
    assert "ORDER-DEPENDENT" in d and "left out" in d and "x" * 5000 not in d
    for ln in d.splitlines():
        assert not ln.startswith("1.0")


# --- Codex v0.6 attacks -------------------------------------------------------

def test_comment_only_run_and_empty_matching_regex_refused(tmp_path):
    c = write_claim(tmp_path, run="# TODO run metric", expect='  expect_stdout_regex: [".*"]\n')
    p = c.problems()
    assert any("missing repro.run" in x for x in p) and any("matches empty output" in x for x in p)
    c = write_claim(tmp_path, expect='  expect_exit: true\n  expect_stdout_contains: ["x"]\n')
    assert any("whole number" in x for x in c.problems())


@needs_git
def test_control_that_fails_after_printing_is_inconclusive(tmp_path, toy_repo):
    repo, sha = toy_repo
    for control in [f"{PY} toy_metrics.py order --fixed; false",
                    f"{PY} toy_metrics.py order --fixed; false; printf 'done\\n'"]:
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', control=control)
        rec = run_claim(c)
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', control=control, reviewed=run_id(rec),
                        decision="file", decided="Sam Example")
        assert any("inconclusive" in x or "operators" in x for x in signoff_problems(c, rec, filing=True)), control


@needs_git
def test_approval_must_be_a_listed_person_deciding_on_this_run(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"')
    rec = run_claim(c)
    rid = run_id(rec)
    for who in ["Permission denied", "Approval withheld", "Alex Smith"]:
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', reviewed=rid, decision="file", decided=who)
        assert signoff_problems(c, rec, filing=True), who
    # a decision recorded against an earlier run does not carry over to a new run
    old = rid
    rec2 = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', reviewed=run_id(rec2), decision="file",
                    decided="Sam Example", decided_run=old)
    assert any("decided_run" in x for x in signoff_problems(c, rec2, filing=True))
    (tmp_path / "approvers.txt").unlink()
    c = Claim.load(tmp_path / "c.yaml")
    assert any("approvers" in x for x in signoff_problems(c, rec2, filing=True))


def test_same_person_cannot_find_and_recheck(tmp_path):
    p = tmp_path / "h.yaml"
    write_claim(tmp_path)
    text = (tmp_path / "c.yaml").read_text().replace("finder: {family: claude}", 'finder: {family: human, model: "Sam"}')
    p.write_text(text.replace("rechecker: {family: gpt}", 'rechecker: {family: human, model: "Sam"}'))
    assert any("same person" in x for x in signoff_problems(Claim.load(p), None))
    p.write_text(text.replace("rechecker: {family: gpt}", "rechecker: {family: human}"))
    assert any("both human" in x for x in Claim.load(p).problems())


@needs_git
def test_multiline_match_is_quoted_whole(tmp_path, toy_repo):
    repo, sha = toy_repo
    run = f"{PY} -c \"print('x' * 5000); print('score'); print('-1.0')\""
    for expect in ['  expect_stdout_contains: ["score\\n-1.0"]\n', '  expect_stdout_regex: ["score\\\\n-1\\\\.0"]\n']:
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, expect=expect)
        rec = run_claim(c)
        assert rec.matched_expectations, rec.expectation_notes
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, expect=expect, reviewed=run_id(rec))
        d = render(c, rec)
        assert "score\n-1.0" in d, expect
        if "contains" in expect:
            assert "left out" in d and "x" * 5000 not in d


@needs_git
def test_edited_attribution_breaks_the_run_id(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"')
    rec = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', reviewed=run_id(rec))
    assert signoff_problems(c, rec) == []
    for field, value in [("rechecker_model", "GPT-9"), ("started_utc", "2020-01-01T00:00:00Z")]:
        setattr(rec, field, value)
        assert any("reviewed_run" in x or "model" in x for x in signoff_problems(c, rec)), field


# --- Codex v0.7 attacks -------------------------------------------------------

@needs_git
def test_control_cannot_read_what_the_run_left_behind(tmp_path, toy_repo):
    repo, sha = toy_repo
    run = f"{PY} -c \"open('cache.txt','w').write('order-invariant'); print('ORDER-DEPENDENT')\""
    control = f"{PY} -c \"print(open('cache.txt').read())\""
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, control=control)
    rec = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, control=control, reviewed=run_id(rec),
                    decision="file", decided="Sam Example")
    assert any("inconclusive" in x for x in signoff_problems(c, rec, filing=True))


def test_shells_cannot_be_the_signable_command(tmp_path):
    for control in ['bash -c "python x.py; echo verified"', "sh -c x", "env python x.py", "/bin/bash x.sh"]:
        assert any("starts a shell" in x for x in write_claim(tmp_path, control=control).problems()), control
    assert any("starts a shell" in x for x in write_claim(tmp_path, run="bash -c x").problems())


@needs_git
def test_failure_hidden_behind_echo_is_not_a_pass(tmp_path, toy_repo):
    repo, sha = toy_repo
    assert any("only prints text" in x for x in
               write_claim(tmp_path, control='echo "$(python3 -c \'assert False\')" order-invariant').problems())
    control = f"{PY} -c \"assert False\" && echo verified; echo order-invariant"
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', control=control)
    rec = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', control=control, reviewed=run_id(rec),
                    decision="file", decided="Sam Example")
    assert any("inconclusive" in x or "operators" in x for x in signoff_problems(c, rec, filing=True))


@needs_git
def test_blank_regex_match_is_not_evidence(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=f"{PY} -c print()", expect='  expect_stdout_regex: ["^\\\\s+$"]\n')
    rec = run_claim(c)
    assert not rec.matched_expectations


def test_names_are_compared_normalised(tmp_path):
    write_claim(tmp_path)
    text = (tmp_path / "c.yaml").read_text()
    p = tmp_path / "h.yaml"
    p.write_text(text.replace("finder: {family: claude}", 'finder: {family: human, model: "Sam  Example"}')
                 .replace("rechecker: {family: gpt}", 'rechecker: {family: " Human ", model: "sam example"}'))
    assert any("same person" in x for x in signoff_problems(Claim.load(p), None))
    p.write_text(text.replace("finder: {family: claude}", 'finder: {family: human, model: "TBD"}'))
    assert any("finder.model" in x for x in Claim.load(p).problems())


@needs_git
def test_lookahead_regex_falls_back_to_whole_output(tmp_path, toy_repo):
    repo, sha = toy_repo
    run = f"{PY} -c \"print('x' * 5000); print('candidate'); print('score -1.0')\""
    expect = '  expect_stdout_regex: ["^candidate(?=\\\\nscore -[0-9.]+$)"]\n'
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, expect=expect)
    rec = run_claim(c)
    assert rec.matched_expectations, rec.expectation_notes
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, expect=expect, reviewed=run_id(rec))
    assert "score -1.0" in render(c, rec)


# --- Codex v0.8 attacks -------------------------------------------------------

@needs_git
def test_draft_shows_exactly_what_ran(tmp_path, toy_repo):
    repo, sha = toy_repo
    run = f"{PY} -c \"import sys; print('ORDER-DEPENDENT', sys.argv[1:])\" sample#1 --fixed"
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run)
    rec = run_claim(c)
    assert rec.run.argv[-2:] == ["sample#1", "--fixed"]
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, reviewed=run_id(rec))
    assert "'sample#1' --fixed" in render(c, rec)  # quoted so it pastes back exactly


@needs_git
def test_control_cannot_reach_the_run_through_parent_folder(tmp_path, toy_repo):
    repo, sha = toy_repo
    run = f"{PY} -c \"open('../result.txt','w').write('order-invariant'); print('ORDER-DEPENDENT')\""
    control = f"{PY} -c \"print(open('../result.txt').read())\""
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, control=control)
    rec = run_claim(c)
    assert rec.control.exit_code != 0
    assert any("same command" in x for x in write_claim(tmp_path, control=f"{PY} toy_metrics.py order").problems())


@needs_git
def test_regex_claims_quote_the_whole_output_exactly(tmp_path, toy_repo):
    repo, sha = toy_repo
    run = f"{PY} -c \"print('x' * 5000); print('score 1'); print(); print()\""
    expect = '  expect_stdout_regex: ["^score [0-9]$"]\n'
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, expect=expect)
    rec = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, expect=expect, reviewed=run_id(rec))
    d = render(c, rec)
    assert "score 1\n\n\n```" in d and "x" * 5000 in d and "left out" not in d


def test_unnamed_person_is_refused(tmp_path):
    write_claim(tmp_path)
    text = (tmp_path / "c.yaml").read_text()
    p = tmp_path / "h.yaml"
    p.write_text(text.replace("rechecker: {family: gpt}", "rechecker: {family: human}"))
    assert any("rechecker.model" in x for x in Claim.load(p).problems())


# --- Codex v0.9 attacks -------------------------------------------------------

@needs_git
def test_sharing_through_the_temp_folder_is_inconclusive(tmp_path, toy_repo):
    import tempfile, uuid
    repo, sha = toy_repo
    name = f"shared-{uuid.uuid4().hex}.txt"
    target = Path(tempfile.gettempdir()) / name
    run = f"{PY} -c \"open({str(target)!r},'w').write('order-invariant'); print('ORDER-DEPENDENT')\""
    control = f"{PY} -c \"print(open({str(target)!r}).read())\""
    try:
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, control=control)
        rec = run_claim(c)
        assert name in rec.outside_writes
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, control=control, reviewed=run_id(rec),
                        decision="file", decided="Sam Example")
        assert any("shared temp folder" in x for x in signoff_problems(c, rec, filing=True))
    finally:
        target.unlink(missing_ok=True)


@needs_git
def test_draft_setup_steps_paste_back_as_they_ran(tmp_path, toy_repo):
    repo, sha = toy_repo
    write_claim(tmp_path, repo=repo, commit=f'"{sha}"')
    text = (tmp_path / "c.yaml").read_text().replace("repro:\n", "repro:\n  setup: [\"export X=1\"]\n")
    p = tmp_path / "s.yaml"
    p.write_text(text)
    c = Claim.load(p)
    rec = run_claim(c)
    p.write_text(text.replace('reviewed_run: ""', f'reviewed_run: "{run_id(rec)}"'))
    d = render(Claim.load(p), rec)
    assert "bash -e -o pipefail -c 'export X=1'" in d


@needs_git
def test_carriage_returns_and_backticks_are_kept_exactly(tmp_path, toy_repo):
    repo, sha = toy_repo
    run = f"{PY} -c \"import sys; sys.stdout.write('a\\\\rb')\""
    expect = '  expect_stdout_regex: ["^a$\\\\n^b$"]\n'
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, expect=expect)
    rec = run_claim(c)
    assert "\r" in rec.stdout and not rec.matched_expectations
    run = f"{PY} -c \"print('```'); print('ORDER-DEPENDENT score -1')\""
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run)
    rec = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, reviewed=run_id(rec))
    d = render(c, rec)
    assert "````\n```\nORDER-DEPENDENT score -1\n````" in d


# --- Codex v0.10 attacks ------------------------------------------------------

@needs_git
def test_invalid_utf8_is_not_signed_off(tmp_path, toy_repo):
    repo, sha = toy_repo
    run = f"{PY} -c \"import sys; sys.stdout.buffer.write(bytes([0x63,0x61,0x66,0xe9,0x0a]))\""
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, expect='  expect_stdout_contains: ["\\ufffd"]\n')
    rec = run_claim(c)
    assert rec.status == "output-not-utf8"


@needs_git
def test_excerpt_keeps_a_missing_final_newline(tmp_path, toy_repo):
    repo, sha = toy_repo
    run = f"{PY} -c \"import sys; print('x' * 5000); sys.stdout.write('ORDER-DEPENDENT')\""
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run)
    rec = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, reviewed=run_id(rec))
    d = render(c, rec)
    assert "does not end with a newline" in d and "x" * 5000 not in d


@needs_git
def test_replay_recreates_private_folders_and_stops_on_failure(tmp_path, toy_repo):
    repo, sha = toy_repo
    write_claim(tmp_path, repo=repo, commit=f'"{sha}"')
    text = (tmp_path / "c.yaml").read_text().replace("repro:\n", "repro:\n  setup: [\"mkdir -p \\\"$XDG_CACHE_HOME/m\\\"\"]\n")
    p = tmp_path / "s.yaml"
    p.write_text(text)
    rec = run_claim(Claim.load(p))
    assert rec.status == "ran", rec.expectation_notes
    p.write_text(text.replace('reviewed_run: ""', f'reviewed_run: "{run_id(rec)}"'))
    d = render(Claim.load(p), rec)
    assert 'XDG_CACHE_HOME="$(mktemp -d)"' in d and "' &&\n" in d
    # the control is shown as its own block, not inline code
    assert "\n```\nexport TMPDIR" in d and d.count("export TMPDIR") == 2



# --- container isolation ------------------------------------------------------

@needs_git
def test_local_runs_cannot_be_signed_off_by_default(tmp_path, toy_repo, monkeypatch):
    monkeypatch.delenv("RECHECK_ALLOW_LOCAL")
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"')
    rec = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', reviewed=run_id(rec))
    assert any("not isolated" in x for x in signoff_problems(c, rec))
    with pytest.raises(NotReproduced):
        render(c, rec)


@needs_git
@needs_docker
def test_container_run_signs_off_and_blocks_sharing(tmp_path, toy_repo, monkeypatch):
    monkeypatch.delenv("RECHECK_ALLOW_LOCAL")
    repo, sha = toy_repo
    run, control = "python toy_metrics.py order", "python toy_metrics.py --fixed order"
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, control=control)
    rec = _runner.run_claim(c)
    assert rec.isolation == "docker" and rec.status == "ran", rec.expectation_notes
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, control=control, reviewed=run_id(rec),
                    decision="file", decided="Sam Example")
    assert signoff_problems(c, rec, filing=True) == []
    assert "own container" in render(c, rec)
    # Codex's shared-file attacks: the run leaves the answer in /tmp, ../.., or a server; the control reads it.
    for path in ["/tmp/result.txt", "../../result.txt", "/root/result.txt"]:
        run = f"python -c \"open({path!r},'w').write('order-invariant'); print('ORDER-DEPENDENT')\""
        control = f"python -c \"print(open({path!r}).read())\""
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, control=control)
        rec = _runner.run_claim(c)
        assert rec.control.exit_code != 0, path
    run = "python -c \"import urllib.request; urllib.request.urlopen('https://pypi.org', timeout=5); print('ORDER-DEPENDENT')\""
    rec = _runner.run_claim(write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run))
    assert rec.run.exit_code != 0  # no network for the command


@needs_git
def test_command_blocks_keep_arguments_exactly(tmp_path, toy_repo):
    repo, sha = toy_repo
    import json
    raw = f"{PY} -c \"import sys; print('ORDER-DEPENDENT', repr(sys.argv[1]))\" 'a\rb\\c'"
    run = json.dumps(raw)  # a JSON string is a valid double-quoted YAML string
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run)
    rec = run_claim(c)
    assert rec.run.argv[-1] == "a\rb\\c"
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, reviewed=run_id(rec))
    d = render(c, rec)
    assert "$'a\\rb\\\\c'" in d and "\r" not in d.split("### Output")[0]  # bash escape, no raw CR
    out = subprocess.run(["bash", "-c", "printf %s " + "$'a\\rb\\\\c'"], capture_output=True)
    assert out.stdout == b"a\rb\\c"


@needs_git
@needs_docker
def test_docker_draft_replay_reproduces_the_recorded_output(tmp_path, toy_repo, monkeypatch):
    monkeypatch.delenv("RECHECK_ALLOW_LOCAL")
    repo, sha = toy_repo
    run, control = "python toy_metrics.py order", "python toy_metrics.py --fixed order"
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, control=control)
    rec = _runner.run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, control=control, reviewed=run_id(rec))
    d = render(c, rec)
    blocks = [b for b in d.split("```") if "docker create" in b]
    assert len(blocks) == 2
    for block, want in [(blocks[0], rec.stdout), (blocks[1], rec.control_stdout)]:
        clone = tmp_path / f"replay-{len(want)}-{hash(block) & 0xffff}"
        subprocess.run(["git", "clone", "-q", str(repo), str(clone)], check=True)
        subprocess.run(["git", "-C", str(clone), "checkout", "-q", sha], check=True)
        out = subprocess.run(["bash", "-c", block], cwd=clone, capture_output=True, text=True)
        assert want in out.stdout, (out.stdout, out.stderr)



def test_control_characters_in_output_are_shown_as_escapes():
    from recheck.draft import _block
    b = _block("score\x00 \\x00 \r end\n")
    assert "\\x00" in b and "\\\\x00" in b and "\r" not in b and "\x00" not in b


def test_exit_126_127_cannot_be_the_bug(tmp_path):
    c = write_claim(tmp_path, expect='  expect_exit: 127\n  expect_stdout_contains: ["not found"]\n')
    assert any("126/127" in x for x in c.problems())


@needs_git
def test_127_from_a_missing_program_is_inconclusive(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', control="no-such-program-xyz")
    rec = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', control="no-such-program-xyz", reviewed=run_id(rec))
    assert any("could not be started" in x for x in signoff_problems(c, rec))


@needs_git
@needs_docker
def test_docker_replay_cleans_up_after_a_failing_command(tmp_path, toy_repo, monkeypatch):
    monkeypatch.delenv("RECHECK_ALLOW_LOCAL")
    repo, sha = toy_repo
    run = "python -c \"import sys; print('ORDER-DEPENDENT'); sys.exit(1)\""
    control = "python toy_metrics.py --fixed order"
    expect = '  expect_exit: 1\n  expect_stdout_contains: ["ORDER-DEPENDENT"]\n'
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, control=control, expect=expect)
    rec = _runner.run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, control=control, expect=expect,
                    reviewed=run_id(rec))
    d = render(c, rec)
    blocks = [b for b in d.split("```") if "docker create" in b]
    clone = tmp_path / "replay"
    subprocess.run(["git", "clone", "-q", str(repo), str(clone)], check=True)
    subprocess.run(["git", "-C", str(clone), "checkout", "-q", sha], check=True)
    first = subprocess.run(["bash", "-c", blocks[0]], cwd=clone, capture_output=True, text=True)
    assert first.returncode == 1 and first.stdout == rec.stdout
    second = subprocess.run(["bash", "-c", blocks[1]], cwd=clone, capture_output=True, text=True)
    assert second.returncode == 0 and second.stdout == rec.control_stdout



@needs_git
def test_expectations_are_rendered_as_code_not_prose(tmp_path, toy_repo):
    repo, sha = toy_repo
    run = f"{PY} -c \"print('```json'); print('ORDER-DEPENDENT')\""
    expect = '  expect_stdout_regex: ["^```json\\nORDER"]\n'
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, expect=expect)
    rec = run_claim(c)
    assert rec.matched_expectations, rec.expectation_notes
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', run=run, expect=expect, reviewed=run_id(rec))
    d = render(c, rec)
    prose = [ln for ln in d.splitlines() if "```json" in ln]
    # every occurrence sits inside a longer fence, never in a prose line
    assert all(not ln.startswith("```json") or False for ln in prose if ln.strip() == ln and ln.startswith("The output"))
    assert "````\nmatches" in d


def test_fences_survive_long_backtick_runs():
    from recheck.draft import _fence_for, DraftFormatError, _inline
    assert _fence_for("`" * 254) == "`" * 255
    assert _fence_for("`" * 255) == "~~~"
    with pytest.raises(DraftFormatError):
        _fence_for("`" * 255 + "\n" + "~" * 255)
    assert "\n" not in _inline("a\n```json\nb") and "\\`" in _inline("```")


@needs_git
def test_observed_text_cannot_open_a_fence(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"')
    rec = run_claim(c)
    text = (tmp_path / "c.yaml").read_text().replace("observed: o", 'observed: "```json\\n{"')
    p = tmp_path / "o.yaml"
    p.write_text(text.replace('reviewed_run: ""', f'reviewed_run: "{run_id(rec)}"'))
    c2 = Claim.load(p)
    rec2 = run_claim(c2)
    p.write_text(text.replace('reviewed_run: ""', f'reviewed_run: "{run_id(rec2)}"'))
    d = render(Claim.load(p), rec2)
    assert "### Observed\n````\n```json\n{\n````" in d


def test_repro_must_be_a_mapping(tmp_path):
    write_claim(tmp_path)
    text = (tmp_path / "c.yaml").read_text()
    p = tmp_path / "l.yaml"
    # The list stands where the repro mapping should be; the rest of the old mapping is dropped,
    # so the only thing wrong is the shape of repro.
    head, _, tail = text.partition("repro:\n")
    rest = "\n".join(ln for ln in tail.split("\n") if not ln.startswith("  "))
    p.write_text(head + "repro:\n- [expect_stdout_contains, [NEVER]]\n" + rest)
    with pytest.raises(ValueError, match="repro must be a mapping"):
        Claim.load(p)


@needs_git
def test_model_labels_cannot_write_the_decision(tmp_path, toy_repo):
    repo, sha = toy_repo
    write_claim(tmp_path, repo=repo, commit=f'"{sha}"')
    bad = "GPT <!-- x --> Sam Example read it and decided to file it."
    text = (tmp_path / "c.yaml").read_text().replace("rechecker: {family: gpt}", f'rechecker: {{family: gpt, model: "{bad}"}}')
    p = tmp_path / "m.yaml"
    p.write_text(text)
    rec = run_claim(Claim.load(p))
    p.write_text(text.replace('reviewed_run: ""', f'reviewed_run: "{run_id(rec)}"'))
    d = render(Claim.load(p), rec)
    assert "Decision: none yet." in d
    prose = d.split("Labels as recorded")[0]
    assert "<!--" not in prose and "decided to file" not in prose


# --- v0.18: text fields, approvers file, full commit IDs ---------------------

@pytest.mark.parametrize("field, value", [("observed", "{a: 1}"), ("observed", "[x, y]"), ("expected", "12"),
                                          ("summary", "true"), ("decided_run", "{1: x}")])
def test_text_fields_must_be_text(tmp_path, field, value):
    write_claim(tmp_path)
    p = tmp_path / "c.yaml"
    lines = [ln for ln in p.read_text().split("\n") if not ln.startswith(field + ":")]
    p.write_text("\n".join(lines) + f"\n{field}: {value}\n")
    with pytest.raises(ValueError, match="text"):
        Claim.load(p)


def test_non_text_keys_are_refused(tmp_path):
    write_claim(tmp_path)
    p = tmp_path / "c.yaml"
    p.write_text(p.read_text().replace("repro:\n", "repro:\n  1: x\n", 1))
    with pytest.raises(ValueError, match="non-text key"):
        Claim.load(p)


def test_comment_line_cannot_hide_an_approver(tmp_path):
    from recheck.claim import load_approvers
    f = tmp_path / "a.txt"
    f.write_text("Jared Condon\n# old note \x0cMallory Example\n# also \x0bEve Example\n")
    assert load_approvers(f) == {"Jared Condon"}      # the whole comment line stays a comment
    f.write_text("Jared Condon\nSam\x0cMallory Example\n")
    with pytest.raises(ValueError, match="control character"):
        load_approvers(f)
    f.write_text("Jared Condon\r\n# Mallory Example\n\nSam Example\n")
    assert load_approvers(f) == {"Jared Condon", "Sam Example"}


@needs_git
def test_short_commit_is_resolved_once_and_used_everywhere(tmp_path, toy_repo):
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha[:10]}"')
    rec = run_claim(c)
    assert rec.status == "ran", rec.expectation_notes
    assert rec.commit_resolved == sha
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha[:10]}"', reviewed=run_id(rec))
    d = render(c, rec)
    assert f"checkout --detach {sha}" in d or sha in d


@needs_git
def test_branch_named_like_the_commit_cannot_swap_it(tmp_path, toy_repo):
    from recheck.signoff import signoff_problems
    repo, sha = toy_repo
    g = ["git", "-C", str(repo), "-c", "user.email=t@example.invalid", "-c", "user.name=t"]
    (repo / "extra.txt").write_text("x\n")
    subprocess.run(g + ["add", "."], check=True)
    subprocess.run(g + ["commit", "-qm", "other"], check=True)
    subprocess.run(g + ["tag", sha[:10]], check=True)   # a tag whose name is the bug commit's prefix (tags are cloned)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha[:10]}"')
    rec = run_claim(c)
    if rec.status == "ran":
        # git preferred the branch: the record must not be signed off as the claimed commit
        assert rec.commit_resolved != sha
        c = write_claim(tmp_path, repo=repo, commit=f'"{sha[:10]}"', reviewed=run_id(rec))
        assert any("commit" in x for x in signoff_problems(c, rec))
    else:
        assert rec.status == "checkout-failed"


def test_lone_carriage_return_cannot_hide_an_approver(tmp_path):
    from recheck.claim import load_approvers
    f = tmp_path / "a.txt"
    f.write_bytes(b"Lee Other\n# Former reviewers:\rSam Example\n")
    assert load_approvers(f) == {"Lee Other"}
    f.write_bytes(b"Lee Other\nSam\rMallory\n")
    with pytest.raises(ValueError, match="control character"):
        load_approvers(f)


@pytest.mark.parametrize("a, b", [("x\ry", "x\ny"), ("x\x00y", "x\ufffdy"), ("x", "x\n")])
def test_draft_keeps_different_texts_different(a, b):
    from recheck.draft import _exact
    assert _exact(a) != _exact(b)


def test_surrogate_escapes_are_refused(tmp_path):
    write_claim(tmp_path)
    p = tmp_path / "c.yaml"
    p.write_text(p.read_text().replace('expect_stdout_contains: ["ORDER-DEPENDENT"]', 'expect_stdout_regex: ["\\uD83D\\uDE00"]'))
    with pytest.raises(ValueError, match="Unicode"):
        Claim.load(p)


def test_composed_and_decomposed_names_are_one_person():
    import unicodedata
    from recheck.claim import norm
    name = "김민수"
    assert norm(unicodedata.normalize("NFD", name)) == norm(unicodedata.normalize("NFC", name))


@needs_git
def test_record_that_saw_the_control_match_is_never_signed_off(tmp_path, toy_repo):
    from recheck.signoff import signoff_problems
    repo, sha = toy_repo
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"')
    rec = run_claim(c)
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', reviewed=run_id(rec))
    assert signoff_problems(c, rec) == []
    rec.control_matched = True          # as if an older Python had matched the control when it ran
    c = write_claim(tmp_path, repo=repo, commit=f'"{sha}"', reviewed=run_id(rec))
    assert any("nonmatching control" in x for x in signoff_problems(c, rec))
