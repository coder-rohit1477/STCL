# STCL developer tasks. Run `make help` for the list.

SHELL := /bin/bash
BACKEND := backend/api
ADMIN := apps/admin
MOBILE := apps/mobile
PY := $(BACKEND)/.venv/bin/python
PIP := $(BACKEND)/.venv/bin/pip
RUFF := $(BACKEND)/.venv/bin/ruff
PG_BIN := /opt/homebrew/opt/postgresql@18/bin

.DEFAULT_GOAL := help
.PHONY: help setup setup-backend setup-admin setup-mobile backend admin \
        test test-all test-backend test-admin test-mobile lint lint-backend \
        lint-admin lint-mobile lint-scripts format migrate migrations \
        superuser gen mobile-web \
        verify-phase3 verify-phase4 verify-phase5 verify-phase6 \
        verify-all demo-reset docker-up docker-seed docker-down docker-logs \
        gen-check clean

help: ## Show this help
	@grep -hE '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

setup: setup-backend setup-admin setup-mobile ## Full local setup (all three apps)
	@echo ""
	@echo "Setup complete. Next:"
	@echo "  make backend   # Django on :8000"
	@echo "  make admin     # admin panel on :5175"
	@echo "  make test-all  # every test suite"

setup-backend: ## Create the venv, install deps, run migrations
	@test -d $(BACKEND)/.venv || python3 -m venv $(BACKEND)/.venv
	@$(PIP) install --quiet --upgrade pip
	@$(PIP) install --quiet -r $(BACKEND)/requirements-dev.txt
	@test -f $(BACKEND)/.env || cp $(BACKEND)/.env.example $(BACKEND)/.env
	@$(MAKE) migrate

setup-admin: ## Install admin dependencies
	@cd $(ADMIN) && npm install --silent
	@test -f $(ADMIN)/.env.local || cp $(ADMIN)/.env.example $(ADMIN)/.env.local

setup-mobile: ## Fetch Flutter packages (skipped if the SDK is absent)
	@if command -v flutter >/dev/null 2>&1; then \
		cd $(MOBILE) && flutter pub get; \
	else \
		echo "flutter not found — skipping. See docs/SETUP.md section 4."; \
	fi

backend: ## Run the Django dev server
	@PATH="$(PG_BIN):$$PATH" $(PY) $(BACKEND)/manage.py runserver

admin: ## Run the admin dev server
	@cd $(ADMIN) && npm run dev

migrate: ## Apply database migrations
	@PATH="$(PG_BIN):$$PATH" $(PY) $(BACKEND)/manage.py migrate

migrations: ## Generate new migrations
	@PATH="$(PG_BIN):$$PATH" $(PY) $(BACKEND)/manage.py makemigrations

superuser: ## Create an admin account
	@PATH="$(PG_BIN):$$PATH" $(PY) $(BACKEND)/manage.py createsuperuser

test: test-backend test-admin ## Run backend + admin test suites

test-all: test-backend test-admin test-mobile ## Run every test suite

test-backend: ## Run backend tests
	@cd $(BACKEND) && PATH="$(PG_BIN):$$PATH" .venv/bin/python -m pytest

test-admin: ## Run admin tests
	@cd $(ADMIN) && npm test

test-mobile: ## Run Flutter tests (requires the Flutter SDK)
	@cd $(MOBILE) && flutter test

mobile-web: ## Build the Flutter app for the browser and serve it on :5180
	@cd $(MOBILE) && flutter build web --release --no-web-resources-cdn --dart-define=API_BASE_URL=$${API_BASE_URL:-http://127.0.0.1:8000/api/v1}
	@echo "STCL app: http://localhost:5180  (Ctrl+C to stop)"
	@cd $(MOBILE)/build/web && python3 -m http.server 5180 --bind 127.0.0.1

lint: lint-backend lint-scripts lint-admin lint-mobile ## Lint everything

lint-backend: ## Lint the backend
	@cd $(BACKEND) && .venv/bin/ruff check .

lint-scripts: ## Lint the repo scripts
	@$(RUFF) check scripts/

lint-admin: ## Lint + typecheck the admin panel
	@cd $(ADMIN) && npm run lint && npm run typecheck

lint-mobile: ## Analyse the Flutter app
	@cd $(MOBILE) && flutter analyze

format: ## Format backend code
	@cd $(BACKEND) && .venv/bin/ruff format .

verify-phase3: ## Run the Phase 3 acceptance checks (needs a running backend)
	@python3 scripts/verify_phase3.py

verify-phase4: ## Run the Phase 4 acceptance checks (needs a running backend)
	@python3 scripts/verify_phase4.py

verify-phase5: ## Run the Phase 5 acceptance checks (needs a running backend)
	@python3 scripts/verify_phase5.py

verify-phase6: ## Run the Phase 6 demo-readiness checks (needs a seeded, running backend)
	@python3 scripts/verify_phase6.py

verify-all: ## Every acceptance script, each with the seed state it expects
	# Phases 3-5 were written against an accounts-only database, which is what
	# seed_demo produced at the time. Their assertions are unchanged; only the
	# precondition is restored. Phase 6 needs the full dataset instead.
	@PATH="$(PG_BIN):$$PATH" $(PY) $(BACKEND)/manage.py seed_demo --reset --accounts-only
	@python3 scripts/verify_phase3.py
	@python3 scripts/verify_phase4.py
	@python3 scripts/verify_phase5.py
	@$(MAKE) demo-reset
	@python3 scripts/verify_phase6.py
	@$(MAKE) demo-reset
	@echo ""
	@echo "All acceptance scripts passed, and the demo dataset is clean."

demo-reset: ## Rebuild the clean demonstration dataset
	@PATH="$(PG_BIN):$$PATH" $(PY) $(BACKEND)/manage.py seed_demo --reset

docker-up: ## Run db + backend + web panel in Docker (production images)
	@docker compose up --build -d
	@echo "Panel http://localhost:5175  API http://localhost:8000/api/v1/  (make docker-seed for data)"

docker-seed: ## Build the demonstration dataset inside the Docker stack
	@docker compose exec backend python manage.py seed_demo --reset

docker-down: ## Stop the Docker stack (data is kept; add -v by hand to wipe it)
	@docker compose down

docker-logs: ## Follow the Docker stack's logs
	@docker compose logs -f

gen: ## Regenerate the shared domain constants
	@python3 scripts/gen_shared.py

gen-check: ## Fail if the generated constants are stale
	@python3 scripts/gen_shared.py --check

clean: ## Remove build artefacts and caches
	@rm -rf $(ADMIN)/dist $(ADMIN)/node_modules/.vite
	@find . -name __pycache__ -type d -prune -exec rm -rf {} +
	@find . -name .pytest_cache -type d -prune -exec rm -rf {} +
	@find . -name .ruff_cache -type d -prune -exec rm -rf {} +
