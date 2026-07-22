# Contributing

Contributions are welcome.

## Design constraints

Every change must preserve these invariants:

1. Markdown files and attachments are the durable source data.
2. Search and AI state must be rebuildable from the vault.
3. A note must remain readable without a proprietary client.
4. File writes must be atomic and protected against lost updates.
5. Paths supplied by clients must never escape the configured vault.

## Development

Run API tests with:

~~~bash
make test-api
~~~

Run the full stack with:

~~~bash
docker compose up --build
~~~

Please add tests for behavior changes and document architectural decisions in
docs/adr when they affect stored data or public APIs.
