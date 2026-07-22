# Target server deployment

The target server already provides Nginx, TLS, authentication, and monitoring
through the infra-stack project.

Start Markdown Knowledge Hub with the server override:

~~~bash
docker compose \
  -f docker-compose.yml \
  -f docker-compose.server.yml \
  up -d --build
~~~

The override attaches only the Web container to the external
infra-stack_infra network under the stable container name
markdown-knowledge-hub-web. The API remains private to the project network.

Nginx should proxy the private Wiki to:

~~~text
http://markdown-knowledge-hub-web:3000
~~~

The loopback port 127.0.0.1:8095 remains available for local health checks.
