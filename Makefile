.PHONY: install lint format typecheck test check eval run migrate ingest fe-install fe-check up down

PY ?= python
BACKEND = backend

install:
	cd $(BACKEND) && $(PY) -m pip install -e ".[dev]"

lint:
	cd $(BACKEND) && ruff check . && ruff format --check .

format:
	cd $(BACKEND) && ruff format . && ruff check . --fix

typecheck:
	cd $(BACKEND) && mypy app

test:
	cd $(BACKEND) && pytest --cov=app -q

check: lint typecheck test

migrate:
	cd $(BACKEND) && alembic upgrade head

ingest:
	cd $(BACKEND) && $(PY) -m app.cli ingest data/sample_policies

run:
	cd $(BACKEND) && uvicorn app.main:create_app --factory --reload

fe-install:
	cd frontend && npm ci

fe-check:
	cd frontend && npm run lint && npm run typecheck

eval:
	cd $(BACKEND) && $(PY) -m evals.run

up:
	docker compose up --build

down:
	docker compose down
