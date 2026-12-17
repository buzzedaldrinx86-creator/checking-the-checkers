"""Render an issue draft from a claim and its run record. Drafts only: a person files it.

It refuses unless the claim passes sign-off (different-family rechecker, verdict set,
recorded run matched the declared bug output, control did not). The draft quotes the
recorded output and states only what the record shows.
"""
from __future__ import annotations

import re
import shlex

from .claim import Claim, name_problem, norm
from .runner import RunRecord, output_matches, run_id
from .signoff import signoff_problems


class NotReproduced(Exception):
    pass


QUOTE_LIMIT = 4000


def quote_output(c: Claim, stdout: str) -> str:
    """The recorded output exactly, line breaks included. For literal expectations over the size limit,
    only the complete lines holding each expected text, with omission notes kept outside the quote."""
    if len(stdout) <= QUOTE_LIMIT or c.repro.expect_stdout_regex:
        return stdout
    lines = stdout.split("\n")
    starts, pos = [], 0
    for ln in lines:
        starts.append(pos)
        pos += len(ln) + 1
    keep = set()
    for lit in c.repro.expect_stdout_contains:
        i = stdout.find(lit)
        while i != -1:
            a, b = i, i + len(lit)
            keep |= {k for k, st in enumerate(starts) if st <= max(a, b - 1) and st + len(lines[k]) >= a}
            i = stdout.find(lit, i + 1)
    kept = [lines[k] for k in sorted(keep)]
    if not keep or not output_matches(c, "\n".join(kept))[0]:
        return stdout
    # The last element of split() is "" when the output ends with a newline; treat it as part of the
    # final line's ending rather than as a line.
    last = len(lines) - 1 if lines[-1] != "" else len(lines) - 2
    out, prev = [], -1
    for k in sorted(keep):
        if k != prev + 1:
            out.append(None)          # a gap; noted outside the quoted lines
        out.append(lines[k] + ("" if k == len(lines) - 1 else "\n"))
        prev = k
    if prev < last:
        out.append(None)
    return out


class DraftFormatError(NotReproduced):
    pass


MAX_FENCE = 255   # GitHub-Flavored Markdown stops treating longer runs as fences


def _fence_for(text: str) -> str:
    """A fence the text cannot close: backticks or tildes, longer than any run of that character in
    the text, and short enough that GitHub still renders it as a fence."""
    for ch in "`~":
        longest = max((len(m) for m in re.findall(re.escape(ch) + "+", text)), default=0)
        if longest + 1 <= MAX_FENCE:
            return ch * max(3, longest + 1)
    raise DraftFormatError("the text has runs of 255 or more backticks and tildes; it cannot be quoted safely")


def _inline(text: str) -> str:
    """One line of plain text for a heading: Markdown and HTML characters escaped."""
    one = " ".join(text.split())
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|<>~&])", r"\\\1", one)


def _visible(text: str) -> tuple[str, bool]:
    """Control characters other than newline and tab shown as escapes (\\r, \\x00 ...), with literal
    backslashes doubled first so the two cannot be confused. Markdown viewers rewrite such characters."""
    if not any((ord(ch) < 32 and ch not in "\n\t") or ord(ch) == 127 for ch in text):
        return text, False
    out = text.replace("\\", "\\\\")
    out = "".join("\\r" if ch == "\r" else (f"\\x{ord(ch):02x}" if (ord(ch) < 32 and ch not in "\n\t")
                                              or ord(ch) == 127 else ch) for ch in out)
    return out, True


def _block(text: str) -> str:
    notes = []
    text, escaped = _visible(text)
    if escaped:
        notes.append("The output contains control characters; below they are shown as escapes "
                     "(\\r, \\x00 ...) and literal backslashes are doubled.")
    f = _fence_for(text)
    if not text.endswith("\n"):
        notes.append("The output does not end with a newline.")
        text += "\n"
    return "\n".join(notes + [f + "\n" + text + f])


def _fence(quoted) -> list[str]:
    if isinstance(quoted, str):
        return [_block(quoted)]
    parts, buf = [], []
    for ln in quoted:
        if ln is None:
            if buf:
                parts.append(_block("".join(buf)))
                buf = []
            parts.append("(some lines of output left out here)")
        else:
            buf.append(ln)
    if buf:
        parts.append(_block("".join(buf)))
    return parts


def _code(text: str) -> str:
    """A command block, exactly as written (no escaping), in a fence it cannot close."""
    f = _fence_for(text)
    return f + "\n" + (text if text.endswith("\n") else text + "\n") + f


def bash_quote(x: str) -> str:
    """Quote for bash so the text survives Markdown: control characters become $'...' escapes."""
    if not any(ord(ch) < 32 or ord(ch) == 127 for ch in x):
        return shlex.quote(x)
    body = "".join({"\\": "\\\\", "'": "\\'", "\n": "\\n", "\r": "\\r", "\t": "\\t"}.get(ch, ch)
                   if ch in "\\'\n\r\t" else (f"\\x{ord(ch):02x}" if ord(ch) < 32 or ord(ch) == 127 else ch)
                   for ch in x)
    return "$'" + body + "'"


def bash_join(argv: list[str]) -> str:
    return " ".join(bash_quote(a) for a in argv)


def _replay_docker(image: str, setup: list[str], argv: list[str]) -> str:
    """The same container recipe the runner used, step for step, in a subshell that always removes
    its own container. Only the command writes to stdout; its exit status is the block's."""
    lines = [
        "# from a fresh clone at the commit above, in the repository root",
        "(",
        "set -e",
        f"cid=$(docker create -w /checkout --network bridge -e HOME=/home/recheck {bash_quote(image)} sleep 86400)",
        "trap 'docker rm -f \"$cid\" >/dev/null' EXIT",
        'docker cp ./. "$cid":/checkout >&2',
        'docker start "$cid" >/dev/null',
        'docker exec "$cid" mkdir -p /home/recheck',
    ]
    lines += [f'docker exec "$cid" bash -e -o pipefail -c {bash_quote(s)} >&2' for s in setup]
    lines += ['docker network disconnect bridge "$cid"',
              f'docker exec "$cid" {bash_join(argv)}',
              ")"]
    return "\n".join(lines) + "\n"


def _replay(setup: list[str], argv: list[str]) -> str:
    lines = ['export TMPDIR="$(mktemp -d)"; export TMP="$TMPDIR" TEMP="$TMPDIR" XDG_CACHE_HOME="$(mktemp -d)"']
    lines += [f"bash -e -o pipefail -c {bash_quote(s)} &&" for s in setup]
    lines.append(bash_join(argv))
    return "\n".join(lines) + "\n"


def _exact(text: str) -> list[str]:
    """Show text so that no two different values render the same. Plain printable lines with no
    final newline are shown as they are; anything else (carriage returns, NUL, other control or
    separator characters, a final newline) is shown as a Python string literal."""
    plain = text and not text.endswith("\n") and all(ch == "\n" or (ch.isprintable() and ch not in "\u2028\u2029") for ch in text)
    if plain:
        return [_code(text)]
    return ["Exact text, as a Python string literal:", _code(repr(text))]


def render(c: Claim, rec: RunRecord | None, approvers: set[str] | None = None,
           allow_local: bool | None = None) -> str:
    if c.decision == "do-not-file":
        raise NotReproduced("not drafting: the recorded decision is do-not-file")
    problems = signoff_problems(c, rec, filing=c.decision == "file", approvers=approvers, allow_local=allow_local)
    if problems:
        raise NotReproduced("not drafting; sign-off fails:\n- " + "\n- ".join(problems))
    exp = [f"contains {s!r}" for s in c.repro.expect_stdout_contains] + [f"matches {s!r}" for s in c.repro.expect_stdout_regex]
    rec_id = run_id(rec)

    def who(family: str) -> str:
        return "a person" if family == "human" else f"a {family} model"
    finder_family, rechecker_family = norm(c.finder.family), rec.rechecker_family
    lines = [
        f"## {_inline(c.summary)}", "",
        f"Commit: `{rec.commit_resolved}`", "",
        "### Expected", *_exact(c.expected), "",
        "### Observed", *_exact(c.observed), "",
        "### Reproduce",
        ("The same container steps the rerun used (the image is pinned by id):" if rec.isolation == "docker" else
         "From a fresh clone at the commit above, in the repository root. Each setup step ran in its own shell "
         "with its own temp and cache folders; the command then ran directly, not through a shell."), "",
        _code(_replay_docker(rec.image, c.repro.setup, rec.run.argv) if rec.isolation == "docker"
              else _replay(c.repro.setup, rec.run.argv)), "",
        "### Output", *_fence(quote_output(c, rec.stdout)), "",
        "The output meets each of these declared expectations (Python literals; `contains` is a substring, "
        "`matches` a regular expression):", "",
        *[_code(e) for e in exp], "",
        "A control command that should not show the bug, run the same way in its own fresh clone, did not:", "",
        _code(_replay_docker(rec.image, c.repro.setup, rec.control.argv) if rec.isolation == "docker"
              else _replay(c.repro.setup, rec.control.argv)), "",
        "---",
        f"How this was found: {who(finder_family)} flagged it. "
        f"{who(rechecker_family).capitalize()} reran it from a fresh clone "
        f"(plain `git clone`, then `git checkout --detach {rec.commit_resolved}`) on {rec.started_utc[:10]}"
        + (", the command and the control each in its own container (image below), "
           "with no network for the command; " if rec.isolation == "docker"
           else ", on one machine without container isolation; ")
        + "the output above is from that run.", "",
        "Labels as recorded in the claim (free text, shown as written):", "",
        _code(f"finder: {c.finder.model or '(not recorded)'}\nrechecker: {rec.rechecker_model or '(not recorded)'}\n"
              + (f"image: {rec.image}\n" if rec.isolation == "docker" else "")), "",
        (f"Decision: {_inline(c.decided_by.strip())}, listed as an approver, read run {rec_id} and decided to file it."
         if c.decision == "file" and not name_problem(c.decided_by)
         else "Decision: none yet. A person will read it and decide whether to file it."),
    ]
    return "\n".join(lines)
