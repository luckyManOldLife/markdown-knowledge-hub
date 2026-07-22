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
infra-stack_infra network under stable container names. The API and
livesync-cli remain private to the project network.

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
