#!/bin/sh
set -eu

base_url="${COUCHDB_INTERNAL_URL:-http://couchdb:5984}"
admin_username="${COUCHDB_ADMIN_USER:?COUCHDB_ADMIN_USER is required}"
admin_password="${COUCHDB_ADMIN_PASSWORD:?COUCHDB_ADMIN_PASSWORD is required}"
sync_username="${COUCHDB_USER:?COUCHDB_USER is required}"
sync_password="${COUCHDB_PASSWORD:?COUCHDB_PASSWORD is required}"
database="${COUCHDB_DATABASE:?COUCHDB_DATABASE is required}"
node="${COUCHDB_NODE:-_local}"
auth="${admin_username}:${admin_password}"

until curl -fsS --user "$auth" "$base_url/_up" >/dev/null; do
    sleep 2
done

# This call is harmless after single-node setup; CouchDB may answer 400 when it
# has already been configured, so it is intentionally allowed to fail.
curl -fsS -X POST "$base_url/_cluster_setup" \
    -H "Content-Type: application/json" \
    -d "{\"action\":\"enable_single_node\",\"username\":\"${admin_username}\",\"password\":\"${admin_password}\",\"bind_address\":\"0.0.0.0\",\"port\":5984,\"singlenode\":true}" \
    --user "$auth" >/dev/null 2>&1 || true

put_config() {
    section="$1"
    key="$2"
    value="$3"
    curl -fsS -X PUT "$base_url/_node/$node/_config/$section/$key" \
        -H "Content-Type: application/json" \
        -d "$value" \
        --user "$auth" >/dev/null
}

ensure_database() {
    name="$1"
    status="$(curl -sS -o /dev/null -w '%{http_code}' --user "$auth" "$base_url/$name")"
    if [ "$status" != "200" ]; then
        curl -fsS -X PUT --user "$auth" "$base_url/$name" >/dev/null
    fi
}

ensure_user() {
    user_id="org.couchdb.user:${sync_username}"
    existing="$(curl -fsS --user "$auth" "$base_url/_users/$user_id" 2>/dev/null || true)"
    revision="$(printf '%s' "$existing" | sed -n 's/.*"_rev":"\([^"]*\)".*/\1/p')"
    revision_field=""
    if [ -n "$revision" ]; then
        revision_field="\"_rev\":\"${revision}\","
    fi
    curl -fsS -X PUT "$base_url/_users/$user_id" \
        -H "Content-Type: application/json" \
        -d "{${revision_field}\"name\":\"${sync_username}\",\"password\":\"${sync_password}\",\"roles\":[],\"type\":\"user\"}" \
        --user "$auth" >/dev/null
}

set_database_security() {
    curl -fsS -X PUT "$base_url/$database/_security" \
        -H "Content-Type: application/json" \
        -d "{\"admins\":{\"names\":[],\"roles\":[]},\"members\":{\"names\":[\"${sync_username}\"],\"roles\":[]}}" \
        --user "$auth" >/dev/null
}

ensure_database _users
ensure_database _replicator
ensure_database _global_changes
ensure_database "$database"
ensure_user
set_database_security

put_config chttpd require_valid_user '"true"'
put_config chttpd_auth require_valid_user '"true"'
put_config httpd WWW-Authenticate '"Basic realm=\"couchdb\""'
put_config httpd enable_cors '"true"'
put_config chttpd enable_cors '"true"'
put_config chttpd max_http_request_size '"4294967296"'
put_config couchdb max_document_size '"50000000"'
put_config cors credentials '"true"'
put_config cors origins '"app://obsidian.md,capacitor://localhost,http://localhost"'

echo "CouchDB initialization complete for database '$database'."
