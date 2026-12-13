.PHONY: up down migrate test lint typecheck invariants api ocr-data fixtures graph-goldens

up: ocr-data
	uv sync --all-packages
	docker compose up -d --wait

down:
	docker compose down

ocr-data:
	uv run python scripts/fetch_ocr_model.py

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

fixtures:
	uv run python packages/ingest/tests/fixtures/build_fixtures.py

graph-goldens:
	uv run python scripts/build_graph_goldens.py

api:
	uv run uvicorn --factory legal_api.app:create_app --reload
