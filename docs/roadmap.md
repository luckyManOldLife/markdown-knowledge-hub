# Roadmap

## Phase 0: foundation

- [x] Open-source repository structure
- [x] Markdown source-of-truth decision
- [x] Safe note API
- [x] ETag-based conflict protection
- [x] Wiki web shell
- [x] Docker Compose development stack

## Phase 1: usable private Wiki

- [x] Markdown rendering with Obsidian Wiki links and callouts
- [x] folder tree, tags, backlinks, and recent notes
- [ ] browser editor with preview and attachment upload
- [x] authentication integration and audit log
- [ ] file watcher and incremental page cache

## Phase 2: Obsidian synchronization

- [ ] pinned Self-hosted LiveSync plugin guidance
- [x] CouchDB hardening and health checks
- [x] headless livesync-cli image and mirror daemon
- [ ] conflict and recovery integration tests
- [ ] excluded folders and private-note policy

## Phase 3: retrieval

- [x] Markdown AST parser and heading-aware chunking
- [x] PostgreSQL lexical and pgvector dense indexes
- [x] Alibaba Cloud qwen3.7 embedding provider adapter
- [x] hybrid retrieval with reciprocal rank fusion
- [x] Alibaba Cloud qwen3 reranking provider adapter
- [x] Chinese search evaluation dataset

## Phase 4: AI knowledge assistant

- [x] provider-neutral OpenAI-compatible chat model adapter
- [x] joint embedding, reranking, and chat connectivity probe
- [x] file, heading, and source-offset citations
- [x] all-notes, folder, and single-note Ask/Search scopes
- [x] prompt-injection isolation
- [x] AI changes as reviewable Markdown patches
- [ ] MCP search, read, create, and update tools

## Phase 5: ingestion and automation

- [ ] URL clipper and readability extraction
- [ ] PDF and Office ingestion with Docling and MarkItDown
- [ ] OCR pipeline
- [ ] inbox triage and duplicate detection
- [ ] scheduled summaries and stale-note review
- [ ] encrypted off-site Restic backups
