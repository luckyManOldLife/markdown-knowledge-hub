#!/bin/sh
set -eu

database_path="${LIVESYNC_DB_PATH:-/data/database}"
vault_path="${LIVESYNC_VAULT_PATH:-/data/vault}"
settings_path="${LIVESYNC_SETTINGS_PATH:-$database_path/.livesync/settings.json}"
fingerprint_path="$database_path/.livesync/config.fingerprint"

mkdir -p "$database_path" "$vault_path" "$(dirname "$settings_path")"

desired_fingerprint="$(
    printf '%s\0' \
        "$LIVESYNC_COUCHDB_URL" \
        "$COUCHDB_USER" \
        "$COUCHDB_PASSWORD" \
        "$COUCHDB_DATABASE" \
        "$LIVESYNC_E2EE_PASSPHRASE" \
        "$LIVESYNC_SETUP_URI_PASSPHRASE" \
        | sha256sum \
        | cut -d ' ' -f 1
)"
current_fingerprint="$(cat "$fingerprint_path" 2>/dev/null || true)"

if [ ! -s "$settings_path" ] || [ "$current_fingerprint" != "$desired_fingerprint" ]; then
    setup_uri="$(node /app/generate-setup-uri.mjs --uri-only)"
    printf '%s\n' "$LIVESYNC_SETUP_URI_PASSPHRASE" \
        | /usr/local/bin/livesync-cli --settings "$settings_path" setup "$setup_uri"
    printf '%s\n' "$desired_fingerprint" > "$fingerprint_path"
    chmod 0600 "$fingerprint_path"
fi

exec /usr/local/bin/livesync-cli \
    --settings "$settings_path" \
    --vault "$vault_path" \
    daemon "$@"
