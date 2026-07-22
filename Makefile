.PHONY: dev test test-api build up down

dev:
	docker compose up --build

test: test-api

test-api:
	cd services/api && uv sync --dev && uv run pytest

build:
	docker compose build

up:
	docker compose up -d --build

down:
	docker compose down
