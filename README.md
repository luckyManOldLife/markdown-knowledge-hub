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
- architecture, synchronization, security, and roadmap documents.

Hybrid search, document ingestion, Obsidian LiveSync automation, and cited AI
answers are planned next.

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
                   Wiki/API                    Derived index
                                                LanceDB
                                                   |
                                      local embeddings + LLM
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
~~~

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

The application is intended to run behind an authenticated HTTPS reverse
proxy. Do not expose the API or CouchDB directly to the public Internet.
Read SECURITY.md before deploying.

## License

MIT. See LICENSE.
