# PZ: Hardening & Demo (all, from ~07:30, after FEATURE FREEZE)

1. `make reset` from a clean DB; run every named seed scenario (docs/07) and walk the demo script (docs/11). Fix only bugs; no features.
2. `make check` green on `main`; run `make race` and keep the output for the video.
3. Capture `EXPLAIN ANALYZE` for availability search, queue, dashboard → `docs/explain/*.txt`; summarise in README.
4. README (top-level): what/why, 5-command setup, architecture diagram, ER diagram (mermaid or image), constraint list, test commands, demo accounts, mock-vs-real table, growth path, honest limitations (docs/12).
5. Verify: all members have commits; `temo-odoo` is collaborator; `.env` not committed; `v1.0-submission` tag; `main` runs from a fresh clone (test in a temp dir).
6. Rehearse demo twice (6 min). Record the backup video. Submit video links by 10:30.
7. Prepare answers for the Q&A list in docs/11; each person re-reads their `docs/modules/*.md`.
