"""The claim file: one suspected bug, with everything needed to recheck it."""
from __future__ import annotations

import hashlib
import json
import re
import shlex
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

VERDICTS = {"reproduced", "not-reproduced", "partly", "pending"}
# Fields a reviewer fills in after the run; they are left out of the claim's hash so that
# recording a verdict or a decision does not invalidate the run record.
REVIEW_FIELDS = {"verdict", "reviewed_run", "decision", "decided_by", "decided_run", "filed_url"}
DECISIONS = {"pending", "file", "do-not-file"}
PLACEHOLDERS = {"", "pending", "tbd", "todo", "none", "null", "n/a", "na", "?", "-", "unknown"}
TEXT_FIELDS = ("id", "repo", "summary", "expected", "observed", "filed_url", "verdict", "reviewed_run", "decision",
               "decided_run")
# Words that mean a decision or a refusal, not a person's name.
NOT_A_NAME = {"file", "filed", "filing", "submit", "submitted", "not", "no", "dont", "don't", "do", "decline", "declined",
              "reject", "rejected", "refuse", "refused", "false", "true", "yes", "none", "null", "nil", "pending", "tbd",
              "todo", "skip", "skipped", "hold", "later", "nobody", "noone", "unknown", "approve", "approved", "ok", "n/a",
              "denied", "deny", "withheld", "withhold", "permission", "approval", "wait", "waiting", "undecided"}
FAMILIES = {"claude", "gpt", "gemini", "grok", "llama", "mistral", "deepseek", "qwen", "human", "other"}


@dataclass
class Agent:
    family: str = ""          # one of FAMILIES
    model: str = ""           # free text, e.g. "Opus 5.5"


@dataclass
class Repro:
    setup: list[str] = field(default_factory=list)   # shell commands run once in the checkout
    run: str = ""                                      # the command that shows the bug
    expect_exit: int | None = None                     # exit code the bug produces
    expect_stdout_contains: list[str] = field(default_factory=list)
    expect_stdout_regex: list[str] = field(default_factory=list)
    control_run: str = ""                              # a command that should NOT show the bug
    control_expect_stdout_contains: list[str] = field(default_factory=list)  # output showing the control really ran
    timeout_s: int = 600
    image: str = ""                                    # container image (default python:3.12-slim)

    def has_output_expectations(self) -> bool:
        return any(s.strip() for s in self.expect_stdout_contains) or any(s.strip() for s in self.expect_stdout_regex)


@dataclass
class Claim:
    id: str
    repo: str                  # owner/name on GitHub, or a local git path
    commit: str                # exact commit the claim is pinned to
    summary: str
    expected: str              # what correct behaviour would be
    observed: str              # what the software actually does
    repro: Repro
    finder: Agent
    rechecker: Agent = field(default_factory=Agent)
    verdict: str = "pending"
    keywords: list[str] = field(default_factory=list)
    reviewed_run: str = ""     # run id (from `recheck run`) the rechecker read before setting the verdict
    decision: str = "pending"  # the person's decision: pending, file or do-not-file
    decided_by: str = ""       # the person who made the decision (must be listed in approvers.txt)
    decided_run: str = ""      # run id the person read before deciding; must match the current run
    filed_url: str = ""
    source_sha256: str = ""    # hash of the claim (review fields excluded); binds run records to it

    @classmethod
    def load(cls, path: str | Path) -> "Claim":
        text = Path(path).read_text()
        data: dict[str, Any] = _load_strict(text)
        for k in ("repro", "finder", "rechecker"):
            if data.get(k) is not None and not isinstance(data[k], dict):
                raise ValueError(f"{k} must be a mapping of fields (key: value), not a list or text")
        _check_keys(data)
        try:
            # Lone surrogates (e.g. "\uD83D\uDE00" in YAML) are not text; refuse them before hashing,
            # or two different claims could share one hash.
            json.dumps(data, ensure_ascii=False).encode("utf-8")
        except (UnicodeEncodeError, ValueError, TypeError) as e:
            raise ValueError(f"claim file holds text that is not valid Unicode: {e}") from None
        unknown = set(data) - {f for f in cls.__dataclass_fields__} - {"repro", "finder", "rechecker"}
        if unknown:
            raise ValueError(f"unknown fields in claim file: {sorted(unknown)}")
        # YAML reads an unquoted all-digit hash as a number (0123456 even becomes octal 42798),
        # so the text is already lost. Refuse it rather than guess.
        unquoted_commit = not isinstance(data.get("commit", ""), str)
        data["commit"] = str(data.get("commit", ""))
        bad_types = [k for k in ("decided_by",) if data.get(k) is not None and not isinstance(data[k], str)]
        data["decided_by"] = data.get("decided_by") if isinstance(data.get("decided_by"), str) else ""
        for k in TEXT_FIELDS:
            v = data.get(k)
            if v is not None and not isinstance(v, str):
                raise ValueError(f"{k} must be text (quote it), not {type(v).__name__}")
            data[k] = ("pending" if k in ("verdict", "decision") else "") if v is None else v
        repro = dict(data.get("repro") or {})
        list_errors = []
        for k in ("expect_stdout_contains", "expect_stdout_regex", "setup", "control_expect_stdout_contains"):
            v = repro.get(k)
            if v is not None and not (isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v)):
                list_errors.append(f"repro.{k} must be a list of non-empty strings, e.g. [\"score 1.0\"]")
                repro[k] = []
        for k in ("run", "control_run", "image"):
            v = repro.get(k)
            if v is not None and not isinstance(v, str):
                raise ValueError(f"repro.{k} must be text (quote it), not {type(v).__name__}")
            repro[k] = "" if v is None else v
        for who in ("finder", "rechecker"):
            for k, v in (data.get(who) or {}).items():
                if v is not None and not isinstance(v, str):
                    raise ValueError(f"{who}.{k} must be text (quote it), not {type(v).__name__}")
        repro["setup"] = list(repro.get("setup") or [])
        data["repro"] = Repro(**repro)
        data["finder"] = Agent(**(data.get("finder") or {}))
        data["rechecker"] = Agent(**(data.get("rechecker") or {}))
        c = cls(**data)
        core = {k: v for k, v in _load_strict(text).items() if k not in REVIEW_FIELDS}
        c.source_sha256 = hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()
        c._unquoted_commit = unquoted_commit
        c._path = Path(path)
        ee = (data["repro"].expect_exit)
        c._bad_exit = ee is not None and (isinstance(ee, bool) or not isinstance(ee, int))
        c._bad_types = bad_types + list_errors
        return c

    def problems(self) -> list[str]:
        """Reasons the claim file cannot be run as it stands. Empty list means it can."""
        p = []
        for name in ("id", "repo", "commit", "summary", "expected", "observed"):
            if not str(getattr(self, name)).strip():
                p.append(f"missing {name}")
        if getattr(self, "_unquoted_commit", False):
            p.append("commit was read as a number: put it in quotes in the YAML file")
        elif self.commit.strip() and not re.fullmatch(r"[0-9a-f]{7,40}", self.commit.strip()):
            p.append("commit must be an exact hash (7+ hex characters, quoted in YAML), not a branch name")
        if not _has_command(self.repro.run):
            p.append("missing repro.run (a command, not only comments)")
        if _has_command(self.repro.run) and command_problem(self.repro.run, "repro.run"):
            p.append(command_problem(self.repro.run, "repro.run"))
        if self.repro.expect_exit in (126, 127):
            p.append("repro.expect_exit 126/127 cannot be told apart from a program that never started")
        if getattr(self, "_bad_exit", False):
            p.append("repro.expect_exit must be a whole number such as 1, not true/false or text")
        if not self.repro.has_output_expectations():
            p.append("no output expectation: set repro.expect_stdout_contains or expect_stdout_regex to the output "
                     "that shows the bug (an exit code alone shows nothing about behaviour)")
        for rx in self.repro.expect_stdout_regex:
            try:
                re.compile(rx)
            except re.error as e:
                p.append(f"bad regex {rx!r}: {e}")
            else:
                if re.search(rx, "", re.M):
                    p.append(f"regex {rx!r} matches empty output, so it shows nothing")
        if self.repro.control_run.strip():
            if command_problem(self.repro.control_run, "repro.control_run"):
                p.append(command_problem(self.repro.control_run, "repro.control_run"))
            elif not command_problem(self.repro.run, "repro.run") and \
                    parse_command(self.repro.run) == parse_command(self.repro.control_run):
                p.append("repro.control_run is the same command as repro.run, so it cannot tell bug from correct behaviour")
            if not self.repro.control_expect_stdout_contains:
                p.append("no control expectation: set repro.control_expect_stdout_contains to output the control prints "
                         "when it runs correctly (for example the correct score), so a control that silently failed "
                         "cannot pass")
        if self.repro.timeout_s < 1:
            p.append("repro.timeout_s must be at least 1")
        for role in ("finder", "rechecker"):
            a = getattr(self, role)
            if norm(a.family) == "human" and name_problem(a.model):
                p.append(f"{role}.model: {name_problem(a.model)} (for a person, put their name here)")
        if norm(self.finder.family) == "human" == norm(self.rechecker.family):
            if not self.finder.model.strip() or not self.rechecker.model.strip():
                p.append("when finder and rechecker are both human, put each person's name in their model field")
        for role in ("finder", "rechecker"):
            fam = norm(getattr(self, role).family)
            if role == "finder" and not fam:
                p.append("missing finder.family")
            if fam and fam not in FAMILIES:
                p.append(f"{role}.family {fam!r} is not one of {sorted(FAMILIES)}")
        for k in getattr(self, "_bad_types", []):
            p.append(k if k.startswith("repro.") else f"{k} must be text (a name), not a YAML true/false or number")
        if self.decision == "pending" and self.decided_by.strip():
            p.append("decided_by must be empty while decision is 'pending'")
        elif self.decided_by.strip() and name_problem(self.decided_by):
            p.append("decided_by: " + name_problem(self.decided_by))
        if self.decision not in DECISIONS:
            p.append(f"decision must be one of {sorted(DECISIONS)}")
        if self.verdict not in VERDICTS:
            p.append(f"verdict must be one of {sorted(VERDICTS)}")
        return p


def is_placeholder(x: str) -> bool:
    return x.strip().lower() in PLACEHOLDERS


def name_problem(x: str) -> str:
    """Why x is not a person's name ('' if it may be one). Checks form only, not identity."""
    x = x.strip()
    if is_placeholder(x):
        return "no person named"
    if not re.fullmatch(r"[^\W\d_][^\W\d_ .'\-]*(?:[ .'\-]+[^\W\d_][^\W\d_.'\-]*)*\.?", x) or len(x) > 80:
        return f"{x!r} does not look like a person's name"
    words = {w.lower().strip(".'") for w in re.split(r"[ \-]+", x)}
    if words & NOT_A_NAME:
        return f"{x!r} reads as a decision, not a person's name"
    return ""


def _has_command(cmd: str) -> bool:
    return any(line.strip() and not line.strip().startswith("#") for line in cmd.splitlines())


PRINTERS = {"echo", "printf", "true", "false", "cat", "yes", ":", "test", "["}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish", "csh", "tcsh", "env", "xargs", "eval", "exec", "time", "nohup"}


OPERATOR_CHARS = set("();<>|&")


def parse_command(cmd: str) -> list[str]:
    """The argument list a signable command runs as. No shell, and no comment stripping: what you
    write is what runs, and the draft shows exactly this list."""
    return shlex.split(cmd, comments=False)


def command_problem(cmd: str, what: str) -> str:
    """The bug run and the control run as one process, without a shell, so its exit code is the one
    recorded. A shell as the program, or shell operators, would bring back ways to hide a failure."""
    if not _has_command(cmd):
        return f"{what} has no command (only comments or blanks)"
    try:
        argv = parse_command(cmd)
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        lex.commenters = ""
        tokens = list(lex)
    except ValueError as e:
        return f"{what} cannot be split into a command: {e}"
    ops = [t for t in tokens if t and set(t) <= OPERATOR_CHARS]
    if ops:
        return (f"{what} uses shell operators {ops}: there is no shell, so write one command; quote the "
                "character if it is part of an argument, and put preparation in repro.setup")
    if Path(argv[0]).name in SHELLS:
        return (f"{what} starts a shell ({argv[0]}): run the program directly, one command "
                "(put preparation in repro.setup)")
    if Path(argv[0]).name in PRINTERS:
        return f"{what} only prints text ({argv[0]}): it must run the code being checked"
    return ""


def norm(x: str) -> str:
    """Unicode NFC, whitespace collapsed and case folded, for comparing names and families
    (composed and decomposed spellings of one name compare equal)."""
    return unicodedata.normalize("NFC", " ".join(x.split()).casefold())


class _StrictLoader(yaml.SafeLoader):
    pass


def _no_duplicates(loader, node, deep=False):
    seen = set()
    for k, _ in node.value:
        key = loader.construct_object(k, deep=deep)
        if key in seen:
            raise ValueError(f"duplicate key {key!r} in claim file (line {k.start_mark.line + 1})")
        seen.add(key)
    return loader.construct_mapping(node, deep=deep)


_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_duplicates)


def _check_keys(node: Any, where: str = "claim") -> None:
    """Every mapping key must be text: YAML turns `1:` or `true:` into other types silently."""
    if isinstance(node, dict):
        for k, v in node.items():
            if not isinstance(k, str):
                raise ValueError(f"{where} has a non-text key {k!r}; quote it")
            _check_keys(v, f"{where}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _check_keys(v, f"{where}[{i}]")
    elif node is not None and not isinstance(node, (str, int, float, bool)):
        raise ValueError(f"{where} holds an unsupported value type {type(node).__name__}")


def _load_strict(text: str) -> dict:
    """safe_load that refuses duplicate keys at any level (plain YAML keeps the last one silently)."""
    data = yaml.load(text, Loader=_StrictLoader) or {}
    if not isinstance(data, dict):
        raise ValueError("claim file must be a YAML mapping")
    return data


def load_approvers(path: str | Path | None) -> set[str]:
    """Names allowed to decide to file: one per line, # for comments."""
    if path is None or not Path(path).exists():
        return set()
    names = set()
    # Split on newline only: splitlines() also splits on form feed, vertical tab and other
    # separators, which would turn text inside a comment line into an approver.
    # read_bytes, not read_text: text mode turns a lone carriage return into a newline.
    for ln in Path(path).read_bytes().decode("utf-8").replace("\r\n", "\n").split("\n"):
        ln = ln.strip(" \t")
        if not ln or ln.startswith("#"):
            continue
        if any(ord(ch) < 32 or 0x7f <= ord(ch) <= 0x9f or ch in "\u2028\u2029\x85" for ch in ln):
            raise ValueError(f"approvers file has a control character in line {ln!r}")
        names.add(ln)
    return names
