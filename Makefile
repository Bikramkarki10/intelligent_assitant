.PHONY: up down migrate test lint typecheck invariants api

up:
	uv sync --all-packages
	docker compose --profile storage up -d --wait

down:
	docker compose --profile storage down

migrate:
	uv run alembic upgrade head

test:
	uv run pytest -m "not invariant"

lint:
	uv run ruff check .
	uv run ruff format --check .

typecheck:
	uv run mypy

invariants:
	uv run pytest -m invariant

api:
	uv run uvicorn --factory legal_api.app:create_app --reload
