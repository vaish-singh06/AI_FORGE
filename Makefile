# FORGE developer commands. Run `make help` to list them.
SHELL := /bin/bash
.DEFAULT_GOAL := help
COMPOSE := docker compose -f infra/docker-compose.yml --env-file .env
# Backend commands read connection strings from the repo-root .env when it exists.
UV_ENV := $(if $(wildcard .env),--env-file ../.env,)

.PHONY: worker schemas create-user help setup dev dev-backend dev-frontend down logs lint format typecheck test test-backend test-frontend e2e migrate migration psql reset-db gen-api audit clean

help: ## List available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-15s\033[0m %s\n",$$1,$$2}'

setup: ## Check tools, create .env, install dependencies and git hooks
	@./scripts/bootstrap.sh

dev: ## Start the full stack with Docker Compose
	@./scripts/check-env.sh
	GIT_SHA=$$(git rev-parse --short HEAD) $(COMPOSE) up --build

dev-backend: ## Run the backend locally with auto-reload
	cd backend && uv run $(UV_ENV) uvicorn forge.main:app --reload --port 8000

worker: ## Run the pipeline worker locally
	cd backend && uv run $(UV_ENV) python -m forge.worker

dev-frontend: ## Run the frontend dev server
	cd frontend && pnpm dev

down: ## Stop the stack
	$(COMPOSE) down

logs: ## Follow logs of the stack
	$(COMPOSE) logs -f

lint: ## Lint backend and frontend
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd frontend && pnpm lint && pnpm format:check

format: ## Auto-format backend and frontend
	cd backend && uv run ruff check --fix . && uv run ruff format .
	cd frontend && pnpm format

typecheck: ## Type-check backend (mypy) and frontend (tsc)
	cd backend && uv run mypy src
	cd frontend && pnpm typecheck

test: test-backend test-frontend ## Run all unit and integration tests

test-backend: ## Run backend tests with coverage
	cd backend && uv run $(UV_ENV) pytest

test-frontend: ## Run frontend unit tests
	cd frontend && pnpm test

e2e: ## Run Playwright tests against the running stack (starts the mock provider, throwaway user)
	$(COMPOSE) --profile e2e up -d --wait mock-llm
	eval "$$(./scripts/e2e-user.sh)" && cd frontend && pnpm e2e

migrate: ## Apply database migrations
	cd backend && uv run $(UV_ENV) alembic upgrade head

migration: ## Create a migration: make migration name=add_users
	@test -n "$(name)" || (echo "usage: make migration name=<slug>" && exit 1)
	cd backend && uv run $(UV_ENV) alembic revision --autogenerate -m "$(name)"

create-user: ## Create a user: make create-user email=a@b.c name="Alice" (prompts for password)
	@test -n "$(email)" -a -n "$(name)" || (echo 'usage: make create-user email=... name=...' && exit 1)
	cd backend && uv run $(UV_ENV) python -m forge.cli create-user "$(email)" "$(name)"

psql: ## Open psql in the database container
	$(COMPOSE) exec db psql -U forge_owner -d forge

reset-db: ## Delete the local database volume (asks first)
	@read -p "This deletes ALL local data. Type 'reset' to continue: " a && [ "$$a" = "reset" ]
	$(COMPOSE) down -v

schemas: ## Export contract JSON Schemas to docs/schemas/
	cd backend && uv run python -m forge.cli export-schemas

gen-api: ## Regenerate the frontend API client from the backend OpenAPI schema
	cd backend && uv run python -m forge.export_openapi > ../frontend/openapi.json
	cd frontend && pnpm gen:api

audit: ## Scan dependencies and secrets
	cd backend && uv export --frozen --no-hashes --no-emit-project --format requirements-txt > requirements.audit.txt && uv run pip-audit -r requirements.audit.txt; rm requirements.audit.txt
	cd frontend && pnpm audit --prod --audit-level=high
	cd backend && uvx bandit==1.8.6 -r src -q -ll
	./scripts/check-licenses.sh
	gitleaks git --no-banner .

clean: ## Remove caches and build output
	cd backend && rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov
	cd frontend && rm -rf dist node_modules/.vite
