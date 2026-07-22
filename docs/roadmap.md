# Roadmap

## Phase 0: foundation

- [x] Open-source repository structure
- [x] Markdown source-of-truth decision
- [x] Safe note API
- [x] ETag-based conflict protection
- [x] Wiki web shell
- [x] Docker Compose development stack

## Phase 1: usable private Wiki

- [ ] Markdown rendering with Obsidian Wiki links and callouts
- [ ] folder tree, tags, backlinks, and recent notes
- [ ] browser editor with preview and attachment upload
- [ ] authentication integration and audit log
- [ ] file watcher and incremental page cache

## Phase 2: Obsidian synchronization

- [ ] pinned Self-hosted LiveSync plugin guidance
- [ ] CouchDB hardening and health checks
- [ ] headless livesync-cli image and mirror daemon
- [ ] conflict and recovery integration tests
- [ ] excluded folders and private-note policy

## Phase 3: retrieval

- [ ] Markdown AST parser and heading-aware chunking
- [ ] LanceDB lexical and dense indexes
- [ ] Qwen3-Embedding-0.6B local embedding service
- [ ] hybrid retrieval with reciprocal rank fusion
- [ ] Qwen3 reranking
- [ ] Chinese search evaluation dataset

## Phase 4: AI knowledge assistant

- [ ] provider-neutral chat model adapters
- [ ] file, heading, and source-offset citations
- [ ] notebook and folder scopes
- [ ] prompt-injection isolation
- [ ] AI changes as reviewable Markdown patches
- [ ] MCP search, read, create, and update tools

## Phase 5: ingestion and automation

- [ ] URL clipper and readability extraction
- [ ] PDF and Office ingestion with Docling and MarkItDown
- [ ] OCR pipeline
- [ ] inbox triage and duplicate detection
- [ ] scheduled summaries and stale-note review
- [ ] encrypted off-site Restic backups
