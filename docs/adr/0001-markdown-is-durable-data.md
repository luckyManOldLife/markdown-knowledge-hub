# ADR 0001: Markdown is durable data

Status: accepted

## Context

The system must remain usable if its editor, synchronization service, search
engine, or AI framework is removed.

## Decision

Knowledge is stored as UTF-8 Markdown files and ordinary attachments. Database
records and indexes are derived state.

## Consequences

- migration and inspection remain straightforward;
- Obsidian and other editors can operate on the same content;
- filesystem concurrency and atomic writes must be handled carefully;
- permissions are initially coarser than in a database-centric team Wiki;
- advanced block structures must have a readable Markdown representation.
