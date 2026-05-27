.PHONY: help build up down logs shell migrate seed test lint worker beat flower

help:
	@echo ""
	@echo "  Office Management API — Dev Commands"
	@echo "  ──────────────────────────────────────"
	@echo "  make build     Build Docker images"
	@echo "  make up        Start all services"
	@echo "  make down      Stop all services"
	@echo "  make logs      Follow API logs"
	@echo "  make shell     Open Flask shell"
	@echo "  make migrate   Run DB migrations"
	@echo "  make seed      Seed initial data"
	@echo "  make test      Run test suite"
	@echo "  make lint      Lint code"
	@echo "  make worker    Start Celery worker locally"
	@echo "  make beat      Start Celery beat locally"
	@echo "  make flower    Open Flower at localhost:5555"
	@echo ""

build:
	docker compose build

up:
	docker compose up -d
	@echo "✅  API     → http://localhost/api/v1"
	@echo "📄  Docs    → http://localhost/docs"
	@echo "🌸  Flower  → http://localhost:5555"

down:
	docker compose down

logs:
	docker compose logs -f api

shell:
	docker compose exec api flask shell

migrate:
	docker compose exec api flask db upgrade

seed:
	docker compose exec api python scripts/seed.py

test:
	pytest tests/ -v --tb=short

lint:
	flake8 app/ run.py --max-line-length=120 --ignore=E501,W503

worker:
	celery -A run.celery worker --loglevel=info

beat:
	celery -A run.celery beat --loglevel=info

flower:
	celery -A run.celery flower --port=5555
