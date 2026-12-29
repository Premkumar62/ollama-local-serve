.PHONY: init up up-gpu up-clickhouse up-timescaledb down logs dev test lint build

init:
	@if [ ! -f .env ]; then cp .env.example .env; echo "Created .env from .env.example"; fi
	@mkdir -p data

up:
	docker compose up -d --build

up-gpu:
	docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build

up-clickhouse:
	STORAGE_BACKEND=clickhouse docker compose --profile clickhouse up -d --build

up-timescaledb:
	STORAGE_BACKEND=postgres docker compose --profile timescaledb up -d --build

down:
	docker compose --profile all-dbs down

logs:
	docker compose logs -f

dev:
	uvicorn app.main:app --reload --port 8000

test:
	pytest

lint:
	ruff check app tests

build:
	cd frontend && npm run build
