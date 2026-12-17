"""Search GitHub for existing reports of the same bug before filing."""
from __future__ import annotations

import json
import subprocess

from .claim import Claim


def query(c: Claim) -> str:
    words = c.keywords or c.summary.split()[:6]
    return f"repo:{c.repo} " + " ".join(words)


def search(c: Claim, limit: int = 10) -> list[dict]:
    out = subprocess.run(["gh", "api", "-X", "GET", "search/issues", "-f", f"q={query(c)}",
                          "-f", f"per_page={limit}"], check=True, capture_output=True, text=True).stdout
    return [{"url": i["html_url"], "title": i["title"], "state": i["state"]} for i in json.loads(out)["items"]]
