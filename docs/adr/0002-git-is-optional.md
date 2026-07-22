# ADR 0002: Git is optional

Status: accepted

## Context

Git provides excellent history but is not a transparent mobile synchronization
protocol. The product requires Markdown portability, not mandatory Git usage.

## Decision

Git is an optional snapshot, review, and backup adapter. It is not part of the
core read or write path.

## Consequences

- mobile synchronization can use LiveSync;
- users may still enable automatic Git commits;
- backup documentation must not imply that synchronization is a backup;
- the core application cannot depend on commit metadata.
