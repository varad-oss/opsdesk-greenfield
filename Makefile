.DEFAULT_GOAL := help
SHELL := /bin/bash
COMPOSE := docker compose -f infra/docker-compose.yml
RUN := cd backend && uv run

AGENT_CORE := ai agent
OPS_PLATFORM := core iam cases routing sla insights exports platform
TRAVEL_DOMAIN := travel transactions supply knowledge documents seed
MODULES := $(AGENT_CORE) $(OPS_PLATFORM) $(TRAVEL_DOMAIN)

.PHONY: help dev db-up db-down migrate seed archive demo-reset test lint typecheck contracts contracts-check web-check \
	migrations-check e2e bootstrap-check check-agent-core check-ops-platform check-travel-domain $(MODULES:%=test-%)

help: ## List the targets
	@grep -hE '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-22s %s\n", $$1, $$2}'

dev: db-up migrate seed ## Run Postgres, the API on :8000 and the web app on :5173
	@trap 'kill 0' INT TERM EXIT; \
	(cd backend && uv run uvicorn opsdesk.main:app --reload --reload-dir opsdesk --port 8000) & \
	(cd web && npm run dev) & wait

db-up: ## Start Postgres and wait until it is healthy
	@$(COMPOSE) up -d --wait db

db-down: ## Stop Postgres (the data volume is kept)
	@$(COMPOSE) down

migrate: ## Apply every migration branch
	@$(RUN) alembic upgrade heads

seed: ## Load the demo scenario
	@$(RUN) python -m opsdesk.iam.demo_users
	@$(RUN) python -m opsdesk.cases.demo_tickets
	@$(RUN) python -m opsdesk.seed --scenario flagship

archive: ## Add 60,000 archived tickets, to try large exports
	@$(RUN) python -m opsdesk.cases.demo_tickets --archive-rows 60000

demo-reset: ## Reseed the demo world with T0 = now
	@$(RUN) python -m opsdesk.iam.demo_users
	@$(RUN) python -m opsdesk.cases.demo_tickets
	@$(RUN) python -m opsdesk.seed --scenario flagship

test: db-up ## Run all backend tests
	@$(RUN) pytest -q

$(MODULES:%=test-%): test-%: db-up
	@$(RUN) pytest -q tests/$*

lint: ## Lint backend and web
	@$(RUN) ruff check . && uv run ruff format --check . && uv run lint-imports
	@cd web && npm run lint

typecheck: ## Type-check backend and web
	@$(RUN) mypy opsdesk
	@cd web && npm run typecheck

contracts: ## Regenerate contracts/ and web/src/api/generated/
	@$(RUN) python -m opsdesk.contracts_export --out ../contracts
	@cd web && npm run gen:api

# Compares generated files with what was there before, so uncommitted work does not trip it.
GENERATED := contracts/openapi contracts/events contracts/tools web/src/api/generated
contracts-check: ## Fail if the generated contract files are stale
	@before=$$(find $(GENERATED) -type f | sort | xargs shasum); \
	$(MAKE) -s contracts; \
	after=$$(find $(GENERATED) -type f | sort | xargs shasum); \
	if [ "$$before" != "$$after" ]; then \
	  echo "Contract files were stale and have been regenerated. Review and commit them."; \
	  diff <(echo "$$before") <(echo "$$after"); exit 1; fi; echo "contracts: up to date"

# $(1) modules, $(2) web feature folder
define check_workstream
	@$(RUN) ruff check $(foreach m,$(1),opsdesk/$(m) tests/$(m)) && uv run ruff format --check $(foreach m,$(1),opsdesk/$(m) tests/$(m))
	@$(RUN) lint-imports
	@$(RUN) mypy $(foreach m,$(1),-p opsdesk.$(m))
	@$(RUN) pytest -q $(foreach m,$(1),tests/$(m))
	@cd web && npx eslint src/features/$(2) && npm run typecheck && npm run test -- --run src/features/$(2)
	@$(MAKE) -s contracts-check
endef

check-agent-core: db-up ## Checks for M1
	$(call check_workstream,$(AGENT_CORE),assist)

check-ops-platform: db-up ## Checks for M2
	$(call check_workstream,$(OPS_PLATFORM),ops)
	@$(RUN) pytest -q tests/integration
	@cd web && npm run lint && npm run test -- --run

check-travel-domain: db-up ## Checks for M3
	$(call check_workstream,$(TRAVEL_DOMAIN),travel)

# Uses its own database, because downgrading to base empties it.
MIGRATIONS_DB := opsdesk_migrations
migrations-check: db-up ## Upgrade, downgrade and upgrade a scratch database
	@$(COMPOSE) exec -T db createdb -U opsdesk_owner $(MIGRATIONS_DB) 2>/dev/null || true
	@export OPSDESK_DATABASE_ADMIN_URL=postgresql+psycopg://opsdesk_owner:opsdesk_owner@localhost:5432/$(MIGRATIONS_DB); \
	cd backend && uv run alembic upgrade heads && uv run alembic downgrade base && uv run alembic upgrade heads \
	&& uv run alembic check && uv run python ../scripts/check_alembic_heads.py

web-check: ## Lint, type-check, test and build the web app
	@cd web && npm run lint && npm run typecheck && npm run test -- --run && npm run build

e2e: db-up migrate seed ## Run the Playwright suites (starts the API and web app if needed)
	@cd web && npx playwright test -c ../e2e/playwright.config.ts

bootstrap-check: lint typecheck test migrations-check contracts-check web-check ## The main CI checks, locally
	@echo "bootstrap-check: all green"
