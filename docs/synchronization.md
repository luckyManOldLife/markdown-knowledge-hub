# Synchronization

## Recommended mode: Self-hosted LiveSync

Self-hosted LiveSync is preferred over Git for device synchronization because
it supports Obsidian desktop and mobile, conflict handling, encryption, and
efficient incremental transfer.

The upstream livesync-cli can maintain a real server-side vault:

~~~bash
livesync-cli /data/livesync-db mirror /data/knowledge-vault
~~~

The Wiki and indexer read /data/knowledge-vault. They do not read CouchDB
documents directly.

## Operational rules

- Use one LiveSync synchronization method per Vault.
- Do not enable Obsidian Sync, iCloud folder sync, or another bidirectional
  service for the same Vault.
- Back up the Markdown mirror independently from CouchDB.
- Test conflict recovery before placing important notes in the system.
- Keep CouchDB private and require credentials.
- Use HTTPS for every remote connection.

## Encryption

End-to-end encryption is supported by LiveSync. If the server must build a
Wiki and AI index, the headless mirror also needs access to the encryption
secret. This protects a copied CouchDB database but does not protect against a
full compromise of the application server.

For stronger isolation, run the mirror and AI indexer on a separate trusted
machine, or keep selected directories out of the AI index.

## Alternatives

- Syncthing: excellent for desktop and Android, weaker on iOS.
- WebDAV or S3 plugins: easy to host, but conflict behavior varies.
- Git: excellent history and review, weaker as transparent mobile sync.
- Obsidian Sync: polished but paid and not self-hosted.
- plain filesystem: simplest for server-only or mounted-network use.
