"""Build the casebook tables, per-case pages, statistics and site data.

Usage:  python scripts/build_casebook.py [--check]
Inputs: casebook/raw/reports.json (allowlisted GitHub fields, no report bodies),
        casebook/annotations.yaml (hand labels and dispositions),
        casebook/notes/*.md (hand-written case studies; never touched by this script).
Outputs: casebook/cases.csv, casebook/cases.jsonl, casebook/cases/*.md, casebook/STATS.md, site/data.js
--check: build into memory and fail if any output on disk differs (used by CI).
"""
from __future__ import annotations

import csv
import io
import json
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CB = ROOT / "casebook"
REPORTER = "buzzedaldrinx86-creator"

STATUS_TEXT = {
    "merged": "Pull request merged",
    "closed-unmerged": "Pull request closed without merging",
    "closed-completed": "Issue closed as completed",
    "closed-not-planned": "Issue closed as not planned",
    "closed-duplicate": "Issue closed as a duplicate",
    "closed-no-reason": "Issue closed, no reason given",
    "open": "Still open",
}


def status(r: dict) -> str:
    if r["state"] == "open":
        return "open"
    if r["kind"] == "pull_request":
        return "merged" if r["merged_at"] else "closed-unmerged"
    return {"completed": "closed-completed", "not_planned": "closed-not-planned",
            "duplicate": "closed-duplicate"}.get(r["state_reason"], "closed-no-reason")


def days(a: str | None, b: str | None) -> float | None:
    if not a or not b:
        return None
    f = "%Y-%m-%dT%H:%M:%SZ"
    return round((datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds() / 86400, 1)


def note_name(key: str) -> str:
    return key.replace("/", "__").replace("#", "__") + ".md"


def load() -> tuple[list[dict], dict]:
    raw = json.loads((CB / "raw/reports.json").read_text())["reports"]
    ann = yaml.safe_load((CB / "annotations.yaml").read_text())
    cases, meta = ann["cases"], ann["_meta"]
    keys = [r["key"] for r in raw]
    dupes = sorted({k for k in keys if keys.count(k) > 1})
    if dupes:
        sys.exit(f"duplicate reports in raw data: {dupes}")
    missing = [r["key"] for r in raw if r["key"] not in cases]
    stale = sorted(set(cases) - {r["key"] for r in raw})
    if missing or stale:
        sys.exit(f"annotations out of step with data. Unannotated: {missing}. Annotated but absent: {stale}")
    rows = []
    for r in raw:
        a = cases[r["key"]]
        if a["mechanism"] not in meta["mechanisms"]:
            sys.exit(f"{r['key']}: unknown mechanism {a['mechanism']!r}")
        has_details = not r.get("details_error")
        closer = r.get("closed_by")
        rows.append({
            "key": r["key"], "repo": r["repo"], "number": r["number"], "kind": r["kind"],
            "type": a["type"], "title": r["title"], "url": r["url"],
            "opened": r["created_at"], "closed": r["closed_at"], "status": status(r),
            "disposition": a["disposition"], "group": a.get("group", ""),
            "days_open_to_close": days(r["created_at"], r["closed_at"]),
            "comments": r["comments"], "mechanism": a["mechanism"],
            "annotation_status": a["annotation_status"],
            "closed_by": closer, "merged_by": r.get("merged_by"),
            "closed_by_reporter": None if (r["closed_at"] is None or not closer) else closer == REPORTER,
            "first_reply_by": r.get("first_reply_by"),
            "first_reply_association": r.get("first_reply_association"),
            "days_to_first_reply": days(r["created_at"], r.get("first_reply_at")),
            "details_complete": has_details,
            "has_case_study": (CB / "notes" / note_name(r["key"])).exists(),
        })
    rows.sort(key=lambda x: (x["repo"].lower(), x["number"]))
    return rows, meta


def render_tables(rows: list[dict]) -> dict[str, str]:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return {"casebook/cases.csv": buf.getvalue(),
            "casebook/cases.jsonl": "".join(json.dumps(r) + "\n" for r in rows)}


def render_pages(rows: list[dict], meta: dict) -> dict[str, str]:
    out = {}
    for r in rows:
        lines = [
            f"# {r['title']}", "",
            f"- Report: [{r['key']}]({r['url']}) ({r['kind'].replace('_', ' ')}, {r['type']})",
            f"- Opened {r['opened'][:10]}" + (f", closed {r['closed'][:10]} ({r['days_open_to_close']} days)" if r["closed"] else ""),
            f"- GitHub status: **{STATUS_TEXT[r['status']]}**",
            f"- What happened: {r['disposition']}",
            f"- Failure type: `{r['mechanism']}`: {meta['mechanisms'][r['mechanism']]}",
            f"- Labels: {r['annotation_status']}",
        ]
        if r["group"]:
            lines.append(f"- Same underlying problem as: " + ", ".join(
                x["key"] for x in rows if x["group"] == r["group"] and x["key"] != r["key"]))
        if r["first_reply_by"]:
            lines.append(f"- First reply from someone else after {r['days_to_first_reply']} days ({r['first_reply_association'] or 'role unknown'})")
        elif not r["details_complete"]:
            lines.append("- First reply: not known (details incomplete)")
        note = CB / "notes" / note_name(r["key"])
        lines += ["", "## Case study", ""]
        lines += [note.read_text().strip()] if note.exists() else ["_No case study written for this report._"]
        out[f"casebook/cases/{note_name(r['key'])}"] = "\n".join(lines) + "\n"
    return out


def render_stats(rows: list[dict]) -> str:
    st = Counter(r["status"] for r in rows)
    issues = [r for r in rows if r["kind"] == "issue"]
    prs = [r for r in rows if r["kind"] == "pull_request"]
    fixed_issues = [r for r in issues if r["disposition"].startswith("fixed")]
    by_rep_unlinked = [r for r in issues if r["closed_by_reporter"] and not r["disposition"].startswith("fixed")]
    merged = [r for r in prs if r["status"] == "merged"]
    # A "problem" is a group (several reports about one thing) or an ungrouped report.
    probs: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        probs[r["group"] or r["key"]].append(r)
    fixed_probs = [p for p, rs in probs.items()
                   if any(x["disposition"].startswith("fixed") or x["status"] == "merged" for x in rs)]
    closed = [r["days_open_to_close"] for r in rows if r["days_open_to_close"] is not None]
    med = statistics.median(closed) if closed else None
    by_mech: dict[str, Counter] = defaultdict(Counter)
    by_repo: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        by_mech[r["mechanism"]][r["status"]] += 1
        by_repo[r["repo"]][r["status"]] += 1
    cols = list(STATUS_TEXT)

    def table(d: dict[str, Counter], label: str) -> list[str]:
        t = [f"| {label} | total | " + " | ".join(cols) + " |", "|---|---|" + "---|" * len(cols)]
        for k, c in sorted(d.items(), key=lambda kv: (-sum(kv[1].values()), kv[0].lower())):
            t.append(f"| {k} | {sum(c.values())} | " + " | ".join(str(c[x]) for x in cols) + " |")
        return t

    incomplete = sum(not r["details_complete"] for r in rows)
    return "\n".join([
        "# Casebook statistics", "",
        f"{len(rows)} public reports ({len(issues)} issues, {len(prs)} pull requests) in {len(by_repo)} repositories, "
        f"in {len(probs)} report groups (editorial: an issue and the pull request that fixed it count once). Reports about tools outside research and evaluation software are not included.", "",
        "GitHub status is what GitHub shows. The disposition column says what happened next (who closed it, and which merged change, if any, fixed it); neither settles who was right.", "",
        "| GitHub status | count |", "|---|---|", *[f"| {STATUS_TEXT[k]} | {st[k]} |" for k in cols], "",
        "## What happened", "",
        f"- Pull requests merged: {len(merged)} of {len(prs)}.",
        f"- Issues closed after a fix was merged (linked on GitHub or named in the closing comment): {len(fixed_issues)} of {len(issues)}"
        f" ({sum(1 for r in fixed_issues if r['closed_by_reporter'])} closed by the reporter after someone else's fix was merged).",
        f"- Issues closed by the reporter with no merged fix found: {len(by_rep_unlinked)}.",
        f"- Report groups with a merged fix: {len(fixed_probs)} of {len(probs)}.",
        f"- Median days from opening to closing, among the {len(closed)} closed reports: {med}", "",
        *( [f"Details (who closed it, first reply) are incomplete for {incomplete} report(s); those are shown as unknown, not as 'someone else'.", ""] if incomplete else [] ),
        "## By failure type", "", *table(by_mech, "failure type"), "",
        "## By repository", "", *table(by_repo, "repository"), "",
    ])


README_START, README_END = "<!-- record:start -->", "<!-- record:end -->"


def render_readme(rows: list[dict]) -> str:
    text = (ROOT / "README.md").read_text()
    a, b = text.index(README_START) + len(README_START), text.index(README_END)
    st = Counter(r["status"] for r in rows)
    issues = [r for r in rows if r["kind"] == "issue"]
    prs = [r for r in rows if r["kind"] == "pull_request"]
    fixed = [r for r in issues if r["disposition"].startswith("fixed")]
    unlinked = [r for r in issues if r["closed_by_reporter"] and not r["disposition"].startswith("fixed")]
    probs: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        probs[r["group"] or r["key"]].append(r)
    fixed_probs = sum(any(x["disposition"].startswith("fixed") or x["status"] == "merged" for x in rs) for rs in probs.values())
    block = "\n".join([
        "", "| | |", "|---|---|",
        f"| Public reports to research and evaluation software | **{len(rows)}** ({len(issues)} issues, {len(prs)} pull requests) in {len({r['repo'] for r in rows})} repositories ({len(probs)} report groups) |",
        f"| Pull requests merged | **{st['merged']}** of {len(prs)} |",
        f"| Issues closed after a fix was merged (the fix is linked on GitHub or named in the closing comment) | **{len(fixed)}** of {len(issues)} ({sum(1 for r in fixed if r['closed_by_reporter'])} closed by the reporter after someone else's fix was merged) |",
        *( [f"| Issues closed by the reporter with no merged fix found | **{len(unlinked)}**, not counted as fixed |"] if unlinked else [] ),
        f"| Closed as not planned | **{st['closed-not-planned']}** |",
        *( [f"| Closed as duplicate | **{st['closed-duplicate']}** |"] if st["closed-duplicate"] else [] ),
        f"| Still open | **{st['open']}** |", "",
        f"Report groups with a merged fix: **{fixed_probs}** of {len(probs)}. A group is an editorial grouping (an issue and the pull request that fixed it count once); it is not an independent count of unique bugs. A merged fix shows the problem was changed upstream, not that the report alone caused the change.", ""])
    return text[:a] + block + text[b:]


def render_all() -> dict[str, str]:
    rows, meta = load()
    files = {**render_tables(rows), **render_pages(rows, meta), "casebook/STATS.md": render_stats(rows),
             "README.md": render_readme(rows)}
    files["site/data.js"] = ("window.CASES = " + json.dumps(rows) + ";\nwindow.MECHANISMS = "
                             + json.dumps(meta["mechanisms"]) + ";\n")
    return files


def main() -> None:
    files = render_all()
    if "--check" in sys.argv:
        stale = [p for p, text in files.items() if not (ROOT / p).exists() or (ROOT / p).read_text() != text]
        extra = [str(p.relative_to(ROOT)) for p in (CB / "cases").glob("*.md") if str(p.relative_to(ROOT)) not in files]
        if stale or extra:
            sys.exit(f"generated files out of date: {stale + extra}. Run python scripts/build_casebook.py")
        print("generated files up to date")
        return
    (CB / "cases").mkdir(exist_ok=True)
    for p in (CB / "cases").glob("*.md"):
        if str(p.relative_to(ROOT)) not in files:
            p.unlink()
    for p, text in files.items():
        (ROOT / p).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / p).write_text(text)
    print(f"{len(files)} files written")


if __name__ == "__main__":
    main()
