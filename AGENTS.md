# Instructions for coding agents working in this repository

- Before proposing that any third-party library has a bug, follow `skills/reproduce-before-reporting/SKILL.md`.
- Casebook data comes only from public GitHub fields (`scripts/fetch_cases.py`). Do not add report bodies, comment text or private correspondence.
- Case studies live in `casebook/notes/` and are written by hand from the public threads, with links. Quote briefly; do not reproduce threads.
- `casebook/annotations.yaml` says who labelled each report. A model's label stays marked as unchecked until a different model family or a person has checked it.
- Run `pytest -q` (it includes `python scripts/build_casebook.py --check`) before committing.
