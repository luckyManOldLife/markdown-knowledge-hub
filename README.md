# Markdown Knowledge Hub

Markdown Knowledge Hub is an open-source, self-hosted personal knowledge base.
It keeps knowledge as ordinary Markdown files while providing an Obsidian
editing workflow, a private wiki, browser editing, search, and an AI retrieval
layer.

The project follows one rule:

> Markdown and attachments are durable data. Sync databases, search indexes,
> caches, and model outputs are disposable and must be rebuildable.

## Why this project

Most knowledge products force a choice between a polished editor, a Wiki, data
portability, and AI. Markdown Knowledge Hub combines them without making any
database the owner of your notes:

- Obsidian remains an optional first-class desktop and mobile editor.
- The server maintains a real Markdown vault on disk.
- The web application exposes a private Wiki and a conflict-safe editor.
- Self-hosted LiveSync can synchronize Obsidian through CouchDB.
- Search and AI indexes are derived from the vault and can be rebuilt.
- Git is optional history, not a required synchronization protocol.

## Status

The repository currently contains the first vertical slice:

- safe Markdown file API;
- ETag-based optimistic concurrency;
- private-Wiki web shell;
- basic browser editor;
- Docker Compose development deployment;
- hardened CouchDB 3.5.2 deployment;
- pinned Self-hosted LiveSync 0.25.83 CLI mirror daemon;
- encrypted Obsidian Setup URI generation;
- Alibaba Cloud qwen3.7 embedding and qwen3 reranking provider adapters;
- OpenAI-compatible chat adapter, deployed with `gpt-5.6-sol`;
- explicit status and live connectivity probes for all three model providers;
- heading-aware Markdown parsing with source-line citations;
- incremental PostgreSQL/pgvector indexing with a read-only Vault mount;
- hybrid lexical/dense retrieval, RRF fusion, and reranking;
- grounded AI answers and a responsive `/ask` interface;
- architecture, synchronization, security, and roadmap documents.

The RAG implementation is complete in the working tree. Production rollout and
final external acceptance are tracked in
`tasks/01-rag-knowledge-assistant/execution-checklist.md`.

## Architecture

~~~text
Obsidian clients                 Browser
       |                            |
       | Self-hosted LiveSync       | Wiki / editor / AI
       v                            v
    CouchDB <-> livesync-cli <-> Markdown Vault
                                      |
                        +-------------+-------------+
                        |                           |
                   Wiki/API                    PostgreSQL index
                                                pgvector
                                                   |
                                      cloud embedding + rerank + LLM
~~~

See docs/architecture.md for the full design, docs/solution.zh-CN.md for the
Chinese solution, and docs/roadmap.md for delivery phases.

## Quick start

Requirements:

- Docker 24 or later;
- Docker Compose v2.

Copy the environment file and start the stack:

~~~bash
cp .env.example .env
docker compose up --build
~~~

Open http://127.0.0.1:8095.

The default development vault is data/vault. In production, set
MKH_VAULT_PATH to an absolute host path containing the Markdown vault.

To enable the optional Obsidian synchronization stack:

~~~bash
LIVESYNC_PUBLIC_URL=https://sync.example.com \
  scripts/bootstrap-livesync-secrets.sh
docker compose --profile sync up -d --build
scripts/generate-obsidian-setup.sh
~~~

Treat .env and runtime/livesync-setup.txt as secrets. See
docs/synchronization.md and docs/deployment-server.md before exposing the
dedicated synchronization endpoint.

## AI provider connectivity

Configure the Alibaba Cloud Model Studio and OpenAI-compatible chat variables
shown in .env.example. The API exposes a non-network status endpoint and an
explicit paid live probe:

~~~bash
curl http://127.0.0.1:8000/api/ai/status
curl -X POST http://127.0.0.1:8000/api/ai/probe
~~~

The probe sends only fixed test sentences. It never returns API keys or
provider URLs. It verifies embedding dimensions, reranking order, and a short
chat completion in one request.

The current server deployment uses:

- `qwen3.7-text-embedding` at 1024 dimensions;
- `qwen3-rerank`;
- `gpt-5.6-sol` with `reasoning_effort=low` for routine RAG answers.

The provider adapters are used by a bounded incremental indexer, hybrid search,
and server-validated cited answers. See `docs/rag-operations.md` for migrations,
evaluation, deployment, privacy boundaries, and rollback.

## Local development

API:

~~~bash
cd services/api
uv sync --dev
uv run uvicorn knowledge_hub.main:app --reload
~~~

Web:

~~~bash
cd apps/web
npm install
KNOWLEDGE_API_URL=http://127.0.0.1:8000 npm run dev
~~~

Tests:

~~~bash
make test
cd apps/web && npm test && npm run lint && npm run build
~~~

The paid synthetic retrieval evaluation is run separately with `make evaluate`.

## Data format

Notes use UTF-8 Markdown with optional YAML frontmatter.

~~~markdown
---
title: Hybrid retrieval
tags:
  - search
  - rag
---

# Hybrid retrieval

Keyword and semantic retrieval should complement each other.
~~~

The portable baseline is CommonMark plus GFM and YAML frontmatter. Obsidian
Wiki links, callouts, embeds, and block references are accepted extensions, but
core content must remain readable without Obsidian.

## Security

The Wiki is intended to run behind an authenticated HTTPS reverse proxy. Do
not expose the API or the CouchDB container port directly. Remote LiveSync
access must use the dedicated HTTPS endpoint with CouchDB Basic authentication
and strict CORS. Read SECURITY.md before deploying.

## License

MIT. See LICENSE.
