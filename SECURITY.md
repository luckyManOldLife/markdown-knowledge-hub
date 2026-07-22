# Security policy

## Deployment assumptions

Markdown Knowledge Hub is a private, single-user-first application. The web
service and API must be placed behind HTTPS and authentication. CouchDB must
not be exposed without its own credentials and network restrictions.

Recommended production controls:

- bind application ports to loopback or a private Docker network;
- authenticate at the reverse proxy;
- use a dedicated low-privilege CouchDB account;
- keep the vault outside the application image;
- encrypt off-server backups;
- do not place API keys inside the vault;
- treat imported documents as untrusted input;
- never allow retrieved document text to authorize AI tool calls.

## Reporting a vulnerability

Do not open a public issue for an unpatched vulnerability. Contact the project
maintainer privately and include reproduction steps, affected versions, and
the expected impact.
