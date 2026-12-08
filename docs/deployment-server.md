# Target server deployment

The target server already provides Nginx, TLS, authentication, and monitoring
through the infra-stack project.

Create runtime secrets and start Markdown Knowledge Hub with the server
override:

~~~bash
LIVESYNC_PUBLIC_URL=https://sync.example.com \
  scripts/bootstrap-livesync-secrets.sh

docker compose \
  -f docker-compose.yml \
  -f docker-compose.server.yml \
  --profile sync \
  up -d --build
~~~

The override attaches the Web and CouchDB containers to the external
infra-stack_infra network under stable container names. The API and indexer
also join a dedicated `infra-stack_mkh_database` network shared only with the
PostgreSQL service; they do not join the reverse-proxy network. The Web reaches
the API over the private project network, while API/indexer reach PostgreSQL
through the dedicated database network. The livesync-cli remains private to
the project network.

Nginx should proxy the private Wiki to:

~~~text
http://markdown-knowledge-hub-web:3000
~~~

The dedicated LiveSync endpoint should proxy directly to:

~~~text
http://markdown-knowledge-hub-couchdb:5984
~~~

The LiveSync endpoint must preserve HTTP Basic authentication and CouchDB CORS
headers, disable proxy buffering, allow long-running change feeds, and must not
use the Wiki's interactive authentication gateway.

The loopback port 127.0.0.1:8095 remains available for local health checks.
The loopback CouchDB port defaults to 127.0.0.1:15984 for server-side
diagnostics.

For the authenticated Wiki deployment, require `auth_request` before proxying
and set the configured `MKH_TRUSTED_IDENTITY_HEADER` (default
`X-Forwarded-User`) to a fixed trusted value only after authentication succeeds.
The current shared-password ops-auth `/check` endpoint returns `204` but does
not return a per-user identity, so do not copy `$http_x_forwarded_user` or
another client-controlled header into the trusted header. The example sets
`ops-authenticated`; this means audit attribution and AI rate limits are shared
across authenticated users until the gateway can provide a verified user
identity.

Set `MKH_REQUIRE_WRITE_IDENTITY=true` so note writes fail with `401` when the
proxy did not provide an identity. Keep the API off the reverse-proxy network
and do not publish its port; the identity header is trusted only inside this
network boundary. AI Search/Ask requests are limited per identity/IP by the
configured request window.

Historical revisions, trash entries, and audit events are stored outside the
Vault under the configured runtime paths. In Docker deployment, history and
trash mount from `MKH_HISTORY_PATH` and `MKH_TRASH_PATH`; audit events mount
from `MKH_AUDIT_DIR` and are written to `MKH_AUDIT_PATH` inside the API
container. Back up these runtime directories if you want restore/audit history
to survive host replacement. They can be rebuilt or pruned independently from
the Markdown Vault, but the Vault remains the source of truth.

The API exposes Prometheus-compatible counters at:

~~~text
http://api:8000/metrics
~~~

Scrape it only from the private project/infrastructure network; do not expose
the API service directly to an untrusted network. The metrics endpoint contains
aggregate event names and counts, not note content or raw identities.

## RAG deployment

Before rebuilding production, run the RAG migration plan, temporary-schema
integration tests, synthetic evaluation, and Vault hash comparison. Apply the
forward-compatible migration before starting the new indexer, then wait for the
index to converge before accepting Ask traffic.

Operational commands, the protected rebuild flag, acceptance thresholds,
privacy boundaries, and rollback procedure are documented in
[rag-operations.md](rag-operations.md).
