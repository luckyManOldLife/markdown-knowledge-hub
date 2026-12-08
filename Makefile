.PHONY: dev test test-api test-web test-integration evaluate build up down

dev:
	docker compose up --build

test: test-api test-web

test-api:
	cd services/api && uv sync --dev && uv run pytest

test-web:
	cd apps/web && npm test && npm run lint && npm run build

test-integration:
	cd services/api && test -n "$$TEST_DATABASE_URL" && uv run pytest \
		tests/test_migration_integration.py \
		tests/test_repository_integration.py

evaluate:
	cd services/api && uv run python -m knowledge_hub.evaluation \
		--fixture-root tests/fixtures/rag-vault \
		--cases tests/fixtures/rag-evaluation.json \
		--output ../../runtime/verification/rag-evaluation.json

build:
	docker compose build

up:
	docker compose up -d --build

down:
	docker compose down
