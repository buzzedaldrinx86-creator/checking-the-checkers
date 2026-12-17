"""Refresh casebook/raw/reports.json from GitHub.

Needs the GitHub CLI (`gh`) signed in. Only public repositories are searched, and only the
fields in FIELDS are kept: report bodies and comment text are never stored or published.
Reports whose annotation has scope "out" are dropped. New reports must be annotated in
casebook/annotations.yaml before scripts/build_casebook.py will run.

Usage:  python scripts/fetch_cases.py [--author LOGIN]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import yaml

CB = Path(__file__).resolve().parent.parent / "casebook"
DEFAULT_AUTHOR = "buzzedaldrinx86-creator"
EXCLUDED = CB / "excluded.txt"   # keys of out-of-scope reports, one per line


def gh(path: str, *fields: str) -> object:
    args = ["gh", "api", "-X", "GET", path] + [a for f in fields for a in ("-f", f)]
    return json.loads(subprocess.run(args, check=True, capture_output=True, text=True).stdout)


def is_bot(user: dict) -> bool:
    login = (user or {}).get("login", "")
    return ((user or {}).get("type") == "Bot" or login.lower().endswith("bot") or login.endswith("[bot]")
            or login in {"CLAassistant", "vercel", "codecov", "coveralls"})


def search(author: str, kind: str) -> list[dict]:
    items, page = [], 1
    while True:
        res = gh("search/issues", f"q=author:{author} is:{kind} is:public", "per_page=100", f"page={page}")
        if res.get("incomplete_results"):
            sys.exit("GitHub returned incomplete search results; try again later")
        items += res["items"]
        if len(res["items"]) < 100:
            if len(items) != res["total_count"]:
                sys.exit(f"got {len(items)} {kind}s but GitHub reports {res['total_count']}")
            return items
        page += 1


def record(i: dict, author: str) -> dict:
    repo = i["repository_url"].split("repos/")[1]
    n = i["number"]
    pr = "pull_request" in i
    r = {"key": f"{repo}#{n}", "repo": repo, "number": n, "kind": "pull_request" if pr else "issue",
         "title": i["title"], "url": i["html_url"], "state": i["state"], "state_reason": i.get("state_reason"),
         "created_at": i["created_at"], "closed_at": i["closed_at"],
         "merged_at": (i.get("pull_request") or {}).get("merged_at"), "comments": i["comments"],
         "closed_by": None, "merged_by": None, "first_reply_at": None, "first_reply_by": None,
         "first_reply_association": None, "details_error": None}
    try:
        r["closed_by"] = (gh(f"repos/{repo}/issues/{n}").get("closed_by") or {}).get("login")
        if pr:
            r["merged_by"] = (gh(f"repos/{repo}/pulls/{n}").get("merged_by") or {}).get("login")
        comments = gh(f"repos/{repo}/issues/{n}/comments", "per_page=100")
        replies = [(c["created_at"], c["user"], c.get("author_association")) for c in comments]
        if pr:  # a review counts as a reply
            replies += [(v["submitted_at"], v["user"], v.get("author_association"))
                        for v in gh(f"repos/{repo}/pulls/{n}/reviews", "per_page=100") if v.get("submitted_at")]
        others = sorted((x for x in replies if x[1]["login"] != author and not is_bot(x[1])), key=lambda x: x[0])
        if others:
            r["first_reply_at"], user, r["first_reply_association"] = others[0]
            r["first_reply_by"] = user["login"]
        elif len(comments) == 100:
            r["details_error"] = "more than 100 comments; first reply not determined"
    except subprocess.CalledProcessError as e:
        r["details_error"] = (e.stderr or "request failed").strip()[:200]
    return r


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--author", default=DEFAULT_AUTHOR)
    a = ap.parse_args()
    excluded = set(EXCLUDED.read_text().split()) if EXCLUDED.exists() else set()
    items = search(a.author, "issue") + search(a.author, "pull-request")
    recs = [record(i, a.author) for i in items]
    recs = sorted((r for r in recs if r["key"] not in excluded), key=lambda r: (r["repo"].lower(), r["number"]))
    known = yaml.safe_load((CB / "annotations.yaml").read_text())["cases"]
    new = [r["key"] for r in recs if r["key"] not in known]
    (CB / "raw" / "reports.json").write_text(json.dumps(
        {"source": f"GitHub search API, author:{a.author}, public repositories only; fields allowlisted (no bodies)",
         "reports": recs}, indent=1))
    print(f"{len(recs)} reports kept, {len(excluded)} excluded keys, "
          f"{sum(bool(r['details_error']) for r in recs)} with incomplete details")
    if new:
        print("Annotate these before building:", *new, sep="\n  ")


if __name__ == "__main__":
    main()
