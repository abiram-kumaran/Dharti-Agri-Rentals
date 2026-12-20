.PHONY: setup db-up migrate seed run worker test race smoke lint check reset api-types

# Use backend/.venv automatically when it exists, else fall back to PATH.
VENV_PY := $(wildcard backend/.venv/bin/python)
PY := $(if $(VENV_PY),$(VENV_PY),python)
RUFF := $(if $(VENV_PY),backend/.venv/bin/ruff,ruff)

setup: db-up
	@[ -f .env ] || cp .env.example .env
	cd backend && (command -v python3.12 >/dev/null 2>&1 && python3.12 -m venv .venv || python3 -m venv .venv) || true
	cd backend && . .venv/bin/activate && pip install -r requirements-dev.txt
	@if [ -d frontend ]; then cd frontend && npm install; else echo "frontend/ not present yet — skipping npm install"; fi
db-up:
	docker compose up -d db
migrate:
	$(PY) backend/manage.py migrate
seed:
	$(PY) backend/manage.py seed_demo
run:
	$(PY) backend/manage.py runserver 0.0.0.0:8000
worker:
	$(PY) backend/manage.py run_worker
test:
	$(PY) -m pytest -q
race:
	$(PY) backend/scripts/race_test.py
smoke:
	$(PY) backend/scripts/smoke.py
lint:
	@$(RUFF) check backend && $(RUFF) format --check backend
	@if [ -d frontend ]; then cd frontend && npm run lint && npm run typecheck; else echo "frontend/ not present yet — skipping JS lint"; fi
check: lint test
reset:
	$(PY) backend/manage.py demo_reset
api-types:
	@if [ -d frontend ]; then \
		$(PY) backend/manage.py spectacular --file frontend/openapi.yaml && \
		cd frontend && npx openapi-typescript openapi.yaml -o src/lib/api-types.ts; \
	else \
		echo "frontend/ not present yet — generating OpenAPI schema to /tmp/dharti-openapi.yaml only"; \
		$(PY) backend/manage.py spectacular --file /tmp/dharti-openapi.yaml; \
	fi
