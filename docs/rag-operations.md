# RAG operations

The RAG index is derived data. These commands may change PostgreSQL index
tables or incur model charges, but they never need to write to the Markdown
Vault.

## Configuration and privacy

Configure the database, embedding, rerank, and chat variables documented in
`.env.example`. Keep API keys and provider URLs only in `.env` or the deployment
secret store. Do not paste resolved Compose configuration, request payloads, or
private note excerpts into issue trackers or acceptance reports.

The indexer ignores hidden directories and the comma-separated directories in
`MKH_INDEX_EXCLUDED_DIRECTORIES`. Its Vault mount is read-only in Compose.
Question length, answer length, citation excerpts, model concurrency, batches,
timeouts, and retries all have bounded settings. A full rebuild calls the paid
embedding provider and therefore requires `--confirm-rebuild`.

## Migration

Run a dry plan before applying migrations. The migration only creates or
changes objects in `MKH_DATABASE_SCHEMA` (default `knowledge`).

~~~bash
docker compose -f docker-compose.yml -f docker-compose.server.yml run --rm api \
  sh -c 'python -m knowledge_hub.migration status \
    --database-url "$MKH_DATABASE_URL" --schema "$MKH_DATABASE_SCHEMA"'

docker compose -f docker-compose.yml -f docker-compose.server.yml run --rm api \
  sh -c 'python -m knowledge_hub.migration apply \
    --database-url "$MKH_DATABASE_URL" --schema "$MKH_DATABASE_SCHEMA"'
~~~

The schema contains `schema_migrations`, `documents`, `chunks`, and
`index_runs`. `chunks.embedding` is fixed at `vector(1024)`. Trigram indexes
cover document paths, titles, headings, and content; an HNSW cosine index
covers embeddings.

## Indexer

~~~bash
docker compose -f docker-compose.yml -f docker-compose.server.yml run --rm indexer \
  python -m knowledge_hub.indexer status

docker compose -f docker-compose.yml -f docker-compose.server.yml run --rm indexer \
  python -m knowledge_hub.indexer check

docker compose -f docker-compose.yml -f docker-compose.server.yml run --rm indexer \
  python -m knowledge_hub.indexer scan-once

docker compose -f docker-compose.yml -f docker-compose.server.yml run --rm indexer \
  python -m knowledge_hub.indexer rebuild --confirm-rebuild
~~~

`check` is read-only. `scan-once` incrementally reconciles the Vault. A missing
file is retained for at least two observations and the configured grace period,
which protects against transient LiveSync replacements. Provider failures keep
the last successful document index.

## Evaluation

`make evaluate` indexes only the public synthetic fixture into a random
`mkh_eval_*` schema, runs at least 20 Chinese queries, writes the sanitized
report to `runtime/verification/rag-evaluation.json`, and drops that schema.
The command exits non-zero unless reranked Recall@10 is at least `0.90` and
citation line validity is `1.0`. It uses paid embedding and rerank requests.

For database integration tests, provide a test connection with permission to
create temporary `mkh_test_*`, `mkh_repo_*`, and `mkh_search_*` schemas:

~~~bash
cd services/api
TEST_DATABASE_URL=postgresql://... uv run pytest \
  tests/test_migration_integration.py \
  tests/test_repository_integration.py
~~~

## API and Web routes

- `GET /api/index/status`: scrapeable index readiness and counters.
- `POST /api/search`: lexical, dense, RRF, and reranked results with degradation
  reasons; optional `scope_kind=all|folder|note` and `scope_path`.
- `POST /api/ai/ask`: grounded answer with validated server-side citations and the
  same optional retrieval scope.
- `/ask`: browser question, all-notes/folder/note scope selector, cancellation,
  retry, degradation, and citation UI.

Folder scopes match the folder and its descendants by a literal path prefix;
note scopes match one exact Markdown path. Omitting the scope preserves legacy
all-notes behavior. Scope limits retrieval, but does not change the provider
privacy boundary: retrieved candidate excerpts are still sent to the configured
embedding/rerank/chat services as required by the selected operation.

Model output cannot supply citation paths. It only emits request-local numeric
IDs, which the server maps back to indexed paths and source lines. Retrieved
Markdown is untrusted data and cannot request tools or note changes.

## Deployment and rollback

After tests, evaluation, and the migration plan pass, deploy with both Compose
files. Web and CouchDB join the existing reverse-proxy network; API and
indexer join only the project network and the dedicated PostgreSQL client
network:

~~~bash
docker compose -f docker-compose.yml -f docker-compose.server.yml \
  --profile sync up -d --build
~~~

Wait for API, indexer, Web, CouchDB, and LiveSync health checks. Confirm the
indexer reports the expected chunker version and converges with zero failed
documents before exposing Ask.

To roll back application code, stop the indexer and redeploy the previous API
and Web image or revision. Do not remove volumes. The existing notes API remains
compatible with the derived RAG schema. Only use `rollback-derived` when the
derived index tables are intentionally being discarded; it must never target
Vault, CouchDB, LiveSync, account, or authentication data.
