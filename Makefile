.PHONY: install db-up migrate seed run test compile lint typecheck evaluate

install:
	python -m pip install -r requirements-dev.txt

db-up:
	docker compose up -d db

migrate:
	docker compose exec -T db psql -v ON_ERROR_STOP=1 -U proplens -d proplens < migrations/001_initial.sql

seed:
	python -m data.seed

run:
	uvicorn app.main:app --reload

test:
	python -m pytest -q

compile:
	python -m compileall app

lint:
	ruff check .

typecheck:
	mypy app

evaluate:
	python -m app.evaluation.run
