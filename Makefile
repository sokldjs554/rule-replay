.PHONY: install init api web check db postgres lab
install:
	uv sync --frozen
	npm ci --prefix web --no-audit --no-fund

init:
	uv run --frozen alembic upgrade head
	uv run --frozen python -m rule_replay.store

api:
	uv run --frozen uvicorn rule_replay.api:app --host 127.0.0.1 --port 8765

web:
	npm run dev --prefix web

check:
	uv run --frozen ruff check
	uv run --frozen ruff format --check
	uv run --frozen pytest -q
	npm run check --prefix web
	npm run build --prefix web

lab:
	uv run --frozen pytest labs/01_window -q

db:
	@test -f .env || (umask 077; echo POSTGRES_PASSWORD=$$(openssl rand -hex 24) > .env)
	docker compose up --wait -d db

postgres: db
	sh scripts/postgres.sh
