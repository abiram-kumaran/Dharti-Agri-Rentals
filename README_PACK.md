# Agent Pack: how to use (first 30 minutes)

1. Unzip **into the repo root** (AGENTS.md, CLAUDE.md, docs/, prompts/, docker-compose.yml, Makefile, .env.example, backend/requirements*.txt, pyproject.toml).
2. **Lead (Person A)** opens a CLI agent (Claude Code / Codex / Gemini CLI) in the repo and pastes `prompts/MASTER_PROMPT.md`, then `prompts/P0_bootstrap.md`. P0 creates the entire schema + migrations + seed skeleton + app skeleton, **pushes within ~60 min**, and adds evaluator `temo-odoo` as collaborator. (The event page currently says "no technology identified from your commits": push early.)
3. After P0 is merged, teammates pull and each runs the agent on their own branch:
   - A: `prompts/PA_scheduling_db.md`   - B: `prompts/PB_operations_tools_maintenance.md`
   - C: `prompts/PC_billing_notify_reporting.md`   - D: `prompts/PD_frontend.md`
   (If only 3 people: B takes C's P1/P2 items; see docs/09.)
4. Last 2.5 hours: `prompts/PZ_hardening_demo.md` (freeze, seed, rehearse, README, tag).

Windows without `make`: 
```
docker compose up -d db
cd backend && python -m venv .venv && .venv\Scripts\activate && pip install -r requirements-dev.txt
python manage.py migrate && python manage.py seed_demo && python manage.py runserver
python manage.py run_worker          # second terminal
cd frontend && npm i && npm run dev   # third terminal
pytest -q                             # tests;  python scripts/race_test.py  # race demo
```
Judges' phone test: run `cloudflared tunnel --url http://localhost:8000` (or ngrok) after `npm run build` (Django serves the build). PWA install needs HTTPS (tunnel) or localhost.
