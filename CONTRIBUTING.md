# Contributing

Contributions are welcome.

本项目的 AI 编程约束、标准开发流程和产品需求清单分别见：

- [AI 编程规范](docs/ai-coding-standards.zh-CN.md)
- [标准开发流程](docs/development-process.zh-CN.md)
- [产品开发需求](docs/requirements.zh-CN.md)

提交代码前必须关联需求编号（例如 `MKH-001`），并在变更说明中记录验收证据、隐私影响和回滚点。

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

Run the web checks with:

~~~bash
cd apps/web
npm run lint
npm run build
~~~

Please add tests for behavior changes and document architectural decisions in
docs/adr when they affect stored data or public APIs.
