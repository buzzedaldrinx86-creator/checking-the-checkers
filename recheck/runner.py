"""Rerun a claim from a clean checkout at its pinned commit and record exactly what happened.

The record is written whatever happens: a failed clone, setup step or timeout is recorded,
not hidden. The command runs in a fresh clone, but with the caller's Python and tools;
the record says which, so a reader can judge how far it carries.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .claim import Claim, norm, parse_command

TAIL = 4000
MAX_KEEP = 1_000_000
NOT_UTF8 = "\x00recheck: output was not valid UTF-8\x00"


@dataclass
class StepResult:
    command: str
    exit_code: int | None
    stdout_tail: str
    stderr_tail: str
    timed_out: bool = False
    argv: list[str] = field(default_factory=list)   # what actually ran, for the bug run and the control


@dataclass
class RunRecord:
    claim_id: str
    claim_sha256: str
    repo: str
    commit_requested: str
    commit_resolved: str
    status: str                       # "ran", "checkout-failed", "setup-failed", "invalid-claim", "output-too-large"
    finder_family: str
    rechecker_family: str
    rechecker_model: str
    setup: list[StepResult] = field(default_factory=list)
    control_setup: list[StepResult] = field(default_factory=list)   # setup repeated in the control's own checkout
    isolation: str = "none"           # "docker": each side ran in its own container; "none": on this machine
    image: str = ""                   # container image and its id, when isolated
    outside_writes: list[str] = field(default_factory=list)  # new entries in the shared temp folder during the runs
    run: StepResult | None = None
    control: StepResult | None = None
    control_stdout: str = ""
    control_stdout_sha256: str = ""
    nonce: str = ""                      # random per run, so two runs never share an id
    control_matched: bool | None = None   # True: the control also printed the declared bug output
    stdout: str = ""                      # full stdout of the run, up to MAX_KEEP characters
    stdout_sha256: str = ""
    matched_expectations: bool = False
    expectation_notes: list[str] = field(default_factory=list)
    seconds: float = 0.0
    python: str = platform.python_version()       # the Python running recheck
    python_executable: str = sys.executable
    command_python: str = ""                       # what `python3` resolves to inside the checkout
    platform: str = platform.platform()
    git: str = ""
    started_utc: str = ""

    @classmethod
    def load(cls, path: str | Path) -> "RunRecord":
        d = json.loads(Path(path).read_text())
        d["setup"] = [StepResult(**s) for s in d.get("setup", [])]
        d["control_setup"] = [StepResult(**s) for s in d.get("control_setup", [])]
        d["run"] = StepResult(**d["run"]) if d.get("run") else None
        d["control"] = StepResult(**d["control"]) if d.get("control") else None
        return cls(**d)


SHELL = shutil.which("bash")


def _argv(cmd: str) -> list[str]:
    # Setup steps only. bash -e with pipefail: `python missing.py | cat` or `false; echo done` fails.
    if SHELL is None:
        raise RuntimeError("recheck needs bash to run commands")
    return [SHELL, "-e", "-o", "pipefail", "-c", cmd]


def _private_env(home: Path) -> dict:
    """Each side gets its own temp and cache folders, so the control cannot read the bug run's files."""
    env = dict(os.environ)
    for k, sub in (("TMPDIR", "tmp"), ("TMP", "tmp"), ("TEMP", "tmp"), ("XDG_CACHE_HOME", "cache")):
        d = home / sub
        d.mkdir(parents=True, exist_ok=True)
        env[k] = str(d)
    return env


def _step(cmd: str, cwd: Path, timeout: int, env: dict | None = None) -> StepResult:
    try:
        r = subprocess.run(_argv(cmd), env=env, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return StepResult(cmd, r.returncode, r.stdout[-TAIL:], r.stderr[-TAIL:])
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        err = (e.stderr or b"").decode(errors="replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
        return StepResult(cmd, None, out[-TAIL:], err[-TAIL:], timed_out=True)


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def output_matches(c: Claim, stdout: str) -> tuple[bool, list[str]]:
    """Does the output contain everything the claim says shows the bug?"""
    notes = [f"stdout lacks {s!r}" for s in c.repro.expect_stdout_contains if s not in stdout]
    # A regex counts only if some match has visible characters: a blank line shows nothing.
    notes += [f"stdout has no non-blank match of /{rx}/" for rx in c.repro.expect_stdout_regex
              if not any(m.group().strip() for m in re.finditer(rx, stdout, re.M))]
    return not notes, notes


def check_expectations(c: Claim, run: StepResult, full_stdout: str) -> tuple[bool, list[str]]:
    """The bug run must finish, exit as declared (0 unless expect_exit says otherwise) and print the bug output."""
    if run is None or run.timed_out:
        return False, ["command did not finish"]
    notes = []
    want = c.repro.expect_exit if c.repro.expect_exit is not None else 0
    if run.exit_code != want:
        notes.append(f"exit code {run.exit_code}, expected {want}")
    notes += output_matches(c, full_stdout)[1]
    return not notes, notes


def control_problems(c: Claim, control: StepResult | None, control_stdout: str) -> list[str]:
    """The control must finish cleanly (exit 0), print its own expected output and NOT print the bug output;
    otherwise it is inconclusive."""
    if control is None:
        return ["no control run recorded"]
    if control.timed_out or control.exit_code != 0:
        return [f"control run did not finish cleanly (exit {control.exit_code}, timed out {control.timed_out}): inconclusive"]
    missing = [s for s in c.repro.control_expect_stdout_contains if s not in control_stdout]
    if not c.repro.control_expect_stdout_contains or missing:
        return [f"control output lacks its expected output {missing}: no evidence the control ran correctly; inconclusive"]
    if output_matches(c, control_stdout)[0]:
        return ["the control run also printed the declared bug output, so the expectations do not tell the bug "
                "apart from correct behaviour"]
    return []


def run_id(rec: "RunRecord") -> str:
    """Short id of a run, for a reviewer to cite in the claim's reviewed_run field. It covers the
    nonce, the claim, the commit, both commands, their exit codes, timeouts and outputs, the rechecker
    and the start time."""
    def step(s: StepResult | None) -> str:
        return "none" if s is None else f"{s.command}\x00{json.dumps(s.argv)}\x00{s.exit_code}\x00{s.timed_out}"
    key = "\x01".join([rec.isolation, rec.image, json.dumps(rec.outside_writes), rec.nonce, rec.claim_sha256, rec.commit_resolved, step(rec.run), rec.stdout_sha256,
                        step(rec.control), rec.control_stdout_sha256, rec.rechecker_family, rec.rechecker_model,
                        rec.started_utc])
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def _full(cmd: str, cwd: Path, timeout: int, env: dict | None = None) -> tuple[StepResult, str]:
    """Run a signable command (the bug run or the control) directly, without a shell: one process whose
    exit code is the one recorded, so no later command, pipe or subshell can hide its failure."""
    try:
        argv = parse_command(cmd)
    except ValueError as e:
        return StepResult(cmd, 2, "", f"could not split command: {e}"), ""
    if not argv:
        return StepResult(cmd, 2, "", "empty command"), ""
    try:
        # Bytes in, decoded without newline translation: a carriage return stays a carriage return.
        r = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=timeout, env=env)
        err = r.stderr.decode("utf-8", errors="replace")
        try:
            # Strict: invalid bytes are not replaced, so a replacement character in the record was
            # really printed, and the hash of the text is the hash of the bytes.
            out = r.stdout.decode("utf-8")
        except UnicodeDecodeError:
            note = "stdout is not valid UTF-8; recheck only signs off text output"
            return StepResult(cmd, r.returncode, "", (note + "\n" + err)[-TAIL:], argv=argv), NOT_UTF8
        return StepResult(cmd, r.returncode, out[-TAIL:], err[-TAIL:], argv=argv), out
    except subprocess.TimeoutExpired:
        return StepResult(cmd, None, "", "", timed_out=True, argv=argv), ""
    except OSError as e:
        return StepResult(cmd, 127, "", str(e), argv=argv), ""


def _clone_at(c: Claim, dest: Path, expected: str = "") -> tuple[str, str, str]:
    """Clone, resolve the claim's commit to its full ID once, check that ID out and confirm HEAD.
    A short or ambiguous name is resolved here, never passed on to git checkout, so both sides and
    the replay all use the same full ID. Returns (status, note, full_id); status '' means ready."""
    src = c.repo if Path(c.repo).exists() else f"https://github.com/{c.repo}.git"
    clone = _git("clone", "--quiet", src, str(dest))
    if clone.returncode != 0:
        return "checkout-failed", (clone.stderr or "git clone failed").strip()[-500:], ""
    rp = _git("-C", str(dest), "rev-parse", "--verify", "--quiet", "--end-of-options", c.commit + "^{commit}")
    full = rp.stdout.strip()
    if rp.returncode != 0 or len(full) not in (40, 64):
        return "checkout-failed", f"commit {c.commit!r} does not name exactly one commit in {c.repo}", ""
    if expected and full != expected:
        return "checkout-failed", f"commit resolved to {full} here but {expected} for the bug run", ""
    co = _git("-C", str(dest), "checkout", "--quiet", "--detach", full)
    head = _git("-C", str(dest), "rev-parse", "HEAD").stdout.strip()
    if co.returncode != 0 or head != full:
        return "checkout-failed", (co.stderr or f"HEAD is {head}, wanted {full}").strip()[-500:], ""
    return "", "", full


def _checkout(c: Claim, dest: Path, steps: list, env: dict | None = None, expected: str = "") -> tuple[str, str, str]:
    """Fresh clone at the claim's full commit ID, then the setup steps. Returns (status, note, full_id)."""
    status, note, full = _clone_at(c, dest, expected)
    if status:
        return status, note, full
    for s in c.repro.setup:
        st = _step(s, dest, c.repro.timeout_s, env)
        steps.append(st)
        if st.timed_out or st.exit_code != 0:
            return "setup-failed", f"setup step failed: {s}", full
    return "", "", full


def _temp_entries() -> set[str]:
    try:
        return set(os.listdir(tempfile.gettempdir()))
    except OSError:
        return set()


def _run_local(c: Claim) -> RunRecord:
    rec = RunRecord(claim_id=c.id, claim_sha256=c.source_sha256, repo=c.repo, commit_requested=c.commit,
                    commit_resolved="", status="invalid-claim", finder_family=norm(c.finder.family),
                    rechecker_family=norm(c.rechecker.family), rechecker_model=c.rechecker.model,
                    git=_git("--version").stdout.strip() if shutil.which("git") else "",
                    started_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), nonce=uuid.uuid4().hex)
    t0 = time.time()
    problems = c.problems()
    if problems:
        rec.expectation_notes = ["claim not run: " + p for p in problems]
        return rec
    # The bug run and the control each get their own disposable root (a fresh clone, setup repeated,
    # private temp and cache folders). The run's root is deleted before the control starts, so
    # nothing the run left inside its root survives for the control to read.
    before = _temp_entries()
    with tempfile.TemporaryDirectory(prefix="recheck-run-") as tmp:
        side = Path(tmp)
        env = _private_env(side / "private")
        dest = side / "checkout"
        status, note, full_id = _checkout(c, dest, rec.setup, env)
        if status == "checkout-failed":
            rec.status, rec.expectation_notes, rec.seconds = status, [note], round(time.time() - t0, 2)
            return rec
        rec.commit_resolved = full_id
        if status:
            rec.status, rec.expectation_notes, rec.seconds = status, [note], round(time.time() - t0, 2)
            return rec
        rec.command_python = _step("command -v python3 && python3 --version", dest, 30, env).stdout_tail.strip()
        rec.run, full = _full(c.repro.run, dest, c.repro.timeout_s, env)
    if c.repro.control_run.strip():
        with tempfile.TemporaryDirectory(prefix="recheck-control-") as ctmp:
            cside = Path(ctmp)
            cenv = _private_env(cside / "private")
            cdest = cside / "checkout"
            status, note, _ = _checkout(c, cdest, rec.control_setup, cenv, expected=rec.commit_resolved)
            if status:
                rec.status = "control-" + status
                rec.expectation_notes = [note]
                rec.seconds = round(time.time() - t0, 2)
                return rec
            rec.control, cfull = _full(c.repro.control_run, cdest, c.repro.timeout_s, cenv)
            rec.control_stdout = cfull
            rec.control_stdout_sha256 = hashlib.sha256(cfull.encode()).hexdigest()
            rec.control_matched = output_matches(c, cfull)[0]
    # A side could pass something to the other through the shared temp folder (../../file).
    # Anything new there, other than recheck's own roots, makes the run inconclusive.
    rec.outside_writes = sorted(e for e in _temp_entries() - before
                                if not e.startswith(("recheck-run-", "recheck-control-")))
    return _finish(c, rec, full, t0)


def _finish(c: Claim, rec: "RunRecord", full: str, t0: float) -> "RunRecord":
    if NOT_UTF8 in (full, rec.control_stdout):
        rec.status = "output-not-utf8"
        rec.stdout, rec.control_stdout = "", ""
        rec.expectation_notes = ["output was not valid UTF-8; recheck signs off text output only"]
        rec.seconds = round(time.time() - t0, 2)
        return rec
    rec.stdout = full
    rec.stdout_sha256 = hashlib.sha256(full.encode()).hexdigest()
    if len(full) > MAX_KEEP or len(rec.control_stdout) > MAX_KEEP:
        # Evidence is kept whole or not at all: a truncated output could hide or fake a match.
        rec.status = "output-too-large"
        rec.stdout, rec.control_stdout = "", ""
        rec.expectation_notes = [f"output over {MAX_KEEP:,} characters; make the command print less"]
        rec.seconds = round(time.time() - t0, 2)
        return rec
    rec.status = "ran"
    rec.matched_expectations, rec.expectation_notes = check_expectations(c, rec.run, full)
    rec.seconds = round(time.time() - t0, 2)
    return rec


def save(rec: RunRecord, path: Path) -> None:
    path.write_text(json.dumps(asdict(rec), indent=2))


DEFAULT_IMAGE = "python:3.12-slim"


def _docker(*args: str, timeout: int | None = None, input_bytes: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, timeout=timeout, input=input_bytes)


def _side_in_container(c: Claim, rec: RunRecord, cmd: str, host_checkout: Path, steps: list,
                       name: str) -> tuple[StepResult | None, str, str]:
    """One side in its own container: copy the fresh clone in, run setup with network, cut the
    network, run the command. Returns (result, stdout, failure status)."""
    image = rec.image
    cr = _docker("create", "--name", name, "-w", "/checkout", "--network", "bridge",
                 "-e", "HOME=/home/recheck", image, "sleep", "86400", timeout=600)
    if cr.returncode != 0:
        return None, "", "container-failed"
    try:
        if _docker("cp", str(host_checkout) + "/.", f"{name}:/checkout", timeout=600).returncode != 0 or \
                _docker("start", name, timeout=120).returncode != 0:
            return None, "", "container-failed"
        if _docker("exec", name, "mkdir", "-p", "/home/recheck", timeout=60).returncode != 0:
            return None, "", "container-failed"   # e.g. an image whose user cannot create HOME
        for st in c.repro.setup:
            try:
                r = _docker("exec", name, "bash", "-e", "-o", "pipefail", "-c", st, timeout=c.repro.timeout_s)
                res = StepResult(st, r.returncode, r.stdout.decode(errors="replace")[-TAIL:],
                                 r.stderr.decode(errors="replace")[-TAIL:])
            except subprocess.TimeoutExpired:
                res = StepResult(st, None, "", "", timed_out=True)
            steps.append(res)
            if res.timed_out or res.exit_code != 0:
                return None, "", "setup-failed"
        # No network for the command itself, so the two sides cannot meet through a server either.
        if _docker("network", "disconnect", "bridge", name, timeout=60).returncode != 0:
            return None, "", "container-failed"
        argv = parse_command(cmd)
        try:
            r = _docker("exec", name, *argv, timeout=c.repro.timeout_s)
        except subprocess.TimeoutExpired:
            return StepResult(cmd, None, "", "", timed_out=True, argv=argv), "", ""
        err = r.stderr.decode("utf-8", errors="replace")
        try:
            out = r.stdout.decode("utf-8")
        except UnicodeDecodeError:
            return StepResult(cmd, r.returncode, "", err[-TAIL:], argv=argv), NOT_UTF8, ""
        # docker exec reports 126/127 itself when the program cannot be started.
        return StepResult(cmd, r.returncode, out[-TAIL:], err[-TAIL:], argv=argv), out, ""
    finally:
        _docker("rm", "-f", name, timeout=120)


def _run_docker(c: Claim, rec: RunRecord) -> RunRecord:
    t0 = time.time()
    rec.isolation = "docker"
    image = c.repro.image or DEFAULT_IMAGE
    if shutil.which("docker") is None or _docker("info", timeout=60).returncode != 0:
        rec.status = "container-failed"
        rec.expectation_notes = ["docker is not available or not running; start it, or run with --local "
                                 "(a local run cannot be signed off)"]
        return rec
    if _docker("image", "inspect", image, timeout=60).returncode != 0:
        _docker("pull", image, timeout=1800)
    ins = _docker("image", "inspect", "--format", "{{if .RepoDigests}}{{index .RepoDigests 0}}{{else}}{{.Id}}{{end}}",
                  image, timeout=60)
    if ins.returncode != 0:
        rec.status = "container-failed"
        rec.expectation_notes = [f"could not get image {image}"]
        return rec
    # Pinned: a registry digest (repo@sha256:...) anyone can pull, or the local image id.
    rec.image = ins.stdout.decode().strip()
    full = ""
    sides = [("run", c.repro.run, rec.setup)]
    if c.repro.control_run.strip():
        sides.append(("control", c.repro.control_run, rec.control_setup))
    for label, cmd, steps in sides:
        with tempfile.TemporaryDirectory(prefix=f"recheck-{label}-") as tmp:
            dest = Path(tmp) / "checkout"
            # Clone only on this machine; setup runs inside the container.
            status, note, full_id = _clone_at(c, dest, rec.commit_resolved if label == "control" else "")
            if status:
                rec.status = status if label == "run" else "control-" + status
                rec.expectation_notes, rec.seconds = [note], round(time.time() - t0, 2)
                return rec
            if label == "run":
                rec.commit_resolved = full_id
            result, out, fail = _side_in_container(c, rec, cmd, dest, steps, f"recheck-{rec.nonce[:12]}-{label}")
        if fail:
            rec.status = fail if label == "run" else "control-" + fail
            rec.expectation_notes, rec.seconds = [f"{label}: {fail}"], round(time.time() - t0, 2)
            return rec
        if label == "run":
            rec.run, full = result, out
        else:
            rec.control, rec.control_stdout = result, out
            rec.control_stdout_sha256 = hashlib.sha256(out.encode()).hexdigest()
            rec.control_matched = output_matches(c, out)[0]
    rec.command_python = "inside " + rec.image
    return _finish(c, rec, full, t0)


def run_claim(c: Claim, isolate: str = "docker") -> RunRecord:
    """Rerun a claim. isolate="docker" (the default, and the only mode that can be signed off) runs the
    bug command and the control in separate containers; isolate="none" runs them on this machine."""
    if isolate == "none":
        rec = _run_local(c)
        rec.isolation = "none"
        return rec
    rec = RunRecord(claim_id=c.id, claim_sha256=c.source_sha256, repo=c.repo, commit_requested=c.commit,
                    commit_resolved="", status="invalid-claim", finder_family=norm(c.finder.family),
                    rechecker_family=norm(c.rechecker.family), rechecker_model=c.rechecker.model,
                    git=_git("--version").stdout.strip() if shutil.which("git") else "",
                    started_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), nonce=uuid.uuid4().hex)
    problems = c.problems()
    if problems:
        rec.expectation_notes = ["claim not run: " + p for p in problems]
        return rec
    return _run_docker(c, rec)
