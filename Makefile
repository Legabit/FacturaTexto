.PHONY: up down migrate backend-lint backend-test schema frontend-lint frontend-test security

up:
	docker compose up -d --build

down:
	docker compose down

migrate:
	cd backend && uv run python manage.py migrate --database=migrator

backend-lint:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy apps config

backend-test:
	cd backend && uv run pytest

schema:
	cd backend && uv run python manage.py spectacular --validate --fail-on-warn --file schema.yaml
	cd frontend && pnpm generate:api

frontend-lint:
	cd frontend && pnpm lint && pnpm typecheck

frontend-test:
	cd frontend && pnpm test && pnpm build

security:
	cd backend && uv run bandit -r apps config -ll && uv run pip-audit
	cd frontend && pnpm audit --audit-level=high
	uvx semgrep --config p/owasp-top-ten --config .semgrep/facturatexto-security.yml --exclude .venv --exclude node_modules --exclude dist --error backend frontend
	uvx checkov -f backend/Dockerfile -f frontend/Dockerfile -f docker-compose.yml -f .github/workflows/ci.yml
