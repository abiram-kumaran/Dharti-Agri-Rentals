@AGENTS.md

# Claude Code specifics
- Plan before coding on any task touching >3 files; keep the plan in your reply, then execute.
- Use `docs/` as source of truth; if code and docs disagree, fix the code or log the deviation in `docs/DECISIONS.md` (date, decision, reason).
- Prefer running tests over reasoning about correctness. Run `make check` after each module.
- If blocked >10 minutes on one problem, log it in `docs/PROGRESS.md` under "Blocked", pick the next task, and tell the human.
