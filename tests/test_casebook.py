import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_generated_files_are_current():
    r = subprocess.run([sys.executable, "scripts/build_casebook.py", "--check"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_raw_data_has_no_report_bodies():
    import json
    d = json.loads((ROOT / "casebook/raw/reports.json").read_text())
    allowed = {"key", "repo", "number", "kind", "title", "url", "state", "state_reason", "created_at", "closed_at",
               "merged_at", "comments", "closed_by", "merged_by", "first_reply_at", "first_reply_by",
               "first_reply_association", "details_error"}
    for r in d["reports"]:
        assert set(r) <= allowed, set(r) - allowed
