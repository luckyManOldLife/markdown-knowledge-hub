# Synchronization

## Recommended mode: Self-hosted LiveSync

Self-hosted LiveSync is preferred over Git for device synchronization because
it supports Obsidian desktop and mobile, conflict handling, encryption, and
efficient incremental transfer.

The pinned upstream livesync-cli runs as a daemon and maintains a real
server-side vault:

~~~bash
docker compose \
  -f docker-compose.yml \
  -f docker-compose.server.yml \
  --profile sync up -d --build
~~~

The Wiki and indexer read /data/vault. They do not read CouchDB
documents directly.

## Obsidian connection

The deployment creates a Setup URI containing the CouchDB endpoint, generated
credentials, database name, and end-to-end encryption settings:

~~~bash
scripts/generate-obsidian-setup.sh
~~~

Open runtime/livesync-setup.txt on a trusted machine. Install the Self-hosted
LiveSync plugin in Obsidian, open the obsidian://setuplivesync link, and enter
the Setup URI passphrase stored on the first line. The file is ignored by Git
and must be treated as a secret.

## Operational rules

- Use one LiveSync synchronization method per Vault.
- Do not enable Obsidian Sync, iCloud folder sync, or another bidirectional
  service for the same Vault.
- Back up the Markdown mirror independently from CouchDB.
- Test conflict recovery before placing important notes in the system.
- Expose CouchDB only through the dedicated HTTPS reverse proxy and require
  CouchDB credentials. Do not place an interactive web-login proxy in front of
  the replication endpoint.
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
