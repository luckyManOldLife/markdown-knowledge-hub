# ADR 0003: AI indexes are derived

Status: accepted

## Context

Embedding models, vector stores, chunking strategies, and retrieval frameworks
change quickly.

## Decision

Every indexed record carries a source path and content hash. The complete
index can be deleted and regenerated from the vault.

## Consequences

- model upgrades do not require content migration;
- source citations are mandatory;
- ingestion must be idempotent;
- generated summaries may be cached but are not authoritative knowledge.
