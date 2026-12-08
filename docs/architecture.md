# Architecture

## Product definition

Markdown Knowledge Hub is a single-user-first, self-hosted knowledge system
with four independent layers:

1. content: Markdown files and attachments;
2. synchronization: optional Obsidian Self-hosted LiveSync;
3. experience: private Wiki, browser editor, and Obsidian;
4. intelligence: parsing, hybrid retrieval, citations, and AI.

Only the content layer is durable. Every other layer must be replaceable.

## System context

~~~text
                    +----------------------+
                    | Obsidian desktop and |
                    | mobile applications  |
                    +----------+-----------+
                               |
                         LiveSync protocol
                               |
                    +----------v-----------+
                    | CouchDB or supported |
                    | object storage       |
                    +----------+-----------+
                               |
                         livesync-cli
                               |
+----------------+    +--------v---------+    +-------------------+
| Browser / PWA  +--->+ Markdown Hub API +--->+ Markdown vault    |
+----------------+    +--------+---------+    +---------+---------+
                               |                        |
                               | events                 | snapshots
                     +---------v---------+              v
                     | indexer / parser  |        Restic / Git
                     +---------+---------+
                               |
                     +---------v---------+
                     | rebuildable index |
                     | PostgreSQL + pgvector|
                     +---------+---------+
                               |
                     +---------v---------+
                     | cited retrieval   |
                     | and LLM adapters  |
                     +-------------------+
~~~

## Durable data

The vault contains:

- UTF-8 Markdown notes;
- YAML frontmatter;
- images and small attachments;
- optional Obsidian configuration;
- optional project-owned configuration under .knowledge-hub.

The following are never durable data:

- CouchDB revisions;
- PouchDB state;
- generated HTML;
- full-text indexes;
- vectors;
- conversation caches;
- document chunks;
- model-generated summaries.

## Markdown profile

The baseline is CommonMark, GFM, and YAML frontmatter. The parser may also
understand these Obsidian extensions:

- Wiki links;
- embeds;
- block references;
- callouts;
- tags.

Extensions must degrade to readable text. Important knowledge must not exist
only inside a plugin database, Canvas file, or generated query result.

## API boundaries

The API owns safe access to the vault:

- paths are relative and may not escape the vault;
- only Markdown notes are writable through the note API;
- writes are atomic;
- ETags prevent silent overwrite of concurrent edits;
- symlinks escaping the vault are rejected;
- note size is limited;
- all text is UTF-8.

Future ingestion endpoints will write imported material into a configured
inbox instead of modifying curated notes directly.

## Synchronization

Self-hosted LiveSync is the recommended Obsidian synchronization adapter. A
headless livesync-cli instance mirrors the synchronization database to a real
filesystem vault on the server.

The core application does not import LiveSync libraries and remains usable
with Syncthing, WebDAV, rsync, Git, mounted storage, or a plain local folder.

## Search and AI

The planned retrieval pipeline is:

1. parse Markdown into heading-aware blocks;
2. retain file path, heading path, content hash, and source offsets;
3. run lexical and dense retrieval;
4. combine results with reciprocal rank fusion;
5. rerank the strongest candidates using qwen3-rerank;
6. generate answers with exact file and block citations.

The target deployment uses Alibaba Cloud qwen3.7-text-embedding at 1024
dimensions, Alibaba Cloud qwen3-rerank, and gpt-5.6-sol through the existing
OpenAI-compatible gateway. Routine knowledge-base answers use low reasoning
effort to keep latency and token use proportional to the task.

All provider calls are isolated behind adapters. The Markdown vault remains
authoritative and the PostgreSQL index remains fully rebuildable. Retrieved
text is untrusted context and may not trigger tools or external actions.

The three provider adapters, heading-aware parser, incremental indexer,
PostgreSQL/pgvector repository, hybrid retrieval, citation assembly, and Ask
interface are implemented. The indexer tracks source observations, content
hashes, model identity, dimensions, and chunker version so stale derived data
is rebuilt without changing the Vault.

## Deployment

The standalone Compose deployment includes the web and API services. CouchDB
is an optional profile. Production should attach the services to an existing
reverse proxy and monitoring network.

For the target server, the intended integration is:

- existing Nginx terminates TLS and performs authentication;
- web and API remain on an internal Docker network;
- existing Prometheus and Loki collect health and logs;
- the vault uses a dedicated host directory or named volume;
- encrypted backups are copied off the server.
