#!/bin/sh
set -eu
umask 077

project_dir="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
env_file="$project_dir/.env"
example_file="$project_dir/.env.example"
runtime_root="$project_dir/runtime"
livesync_runtime_dir="$runtime_root/livesync"
couchdb_runtime_dir="$runtime_root/couchdb"

if [ ! -f "$env_file" ]; then
    cp "$example_file" "$env_file"
fi

replace_if_empty() {
    key="$1"
    value="$2"
    temporary="$(mktemp "$project_dir/.env.XXXXXX")"
    awk -v key="$key" -v value="$value" '
        BEGIN { found = 0 }
        index($0, key "=") == 1 {
            found = 1
            if ($0 == key "=") print key "=" value
            else print
            next
        }
        { print }
        END { if (!found) print key "=" value }
    ' "$env_file" > "$temporary"
    chmod 0600 "$temporary"
    mv "$temporary" "$env_file"
}

read_value() {
    key="$1"
    awk -v key="$key" 'index($0, key "=") == 1 { sub("^[^=]*=", ""); print; exit }' "$env_file"
}

replace_value() {
    key="$1"
    value="$2"
    temporary="$(mktemp "$project_dir/.env.XXXXXX")"
    awk -v key="$key" -v value="$value" '
        BEGIN { found = 0 }
        index($0, key "=") == 1 {
            found = 1
            print key "=" value
            next
        }
        { print }
        END { if (!found) print key "=" value }
    ' "$env_file" > "$temporary"
    chmod 0600 "$temporary"
    mv "$temporary" "$env_file"
}

legacy_admin_user="$(read_value COUCHDB_ADMIN_USER)"
legacy_admin_password="$(read_value COUCHDB_ADMIN_PASSWORD)"
legacy_sync_user="$(read_value COUCHDB_USER)"
legacy_sync_password="$(read_value COUCHDB_PASSWORD)"

if [ -z "$legacy_admin_user" ] \
    && [ -z "$legacy_admin_password" ] \
    && [ -n "$legacy_sync_user" ] \
    && [ -n "$legacy_sync_password" ]; then
    replace_value COUCHDB_ADMIN_USER "$legacy_sync_user"
    replace_value COUCHDB_ADMIN_PASSWORD "$legacy_sync_password"
    replace_value COUCHDB_USER "sync_$(openssl rand -hex 6)"
    replace_value COUCHDB_PASSWORD "$(openssl rand -base64 36 | tr -d '\n')"
fi

replace_if_empty COUCHDB_ADMIN_USER "admin_$(openssl rand -hex 6)"
replace_if_empty COUCHDB_ADMIN_PASSWORD "$(openssl rand -base64 36 | tr -d '\n')"
replace_if_empty COUCHDB_USER "sync_$(openssl rand -hex 6)"
replace_if_empty COUCHDB_PASSWORD "$(openssl rand -base64 36 | tr -d '\n')"
replace_if_empty COUCHDB_DATABASE "knowledge_$(openssl rand -hex 8)"
replace_if_empty LIVESYNC_E2EE_PASSPHRASE "$(openssl rand -base64 36 | tr -d '\n')"
replace_if_empty LIVESYNC_SETUP_URI_PASSPHRASE "$(openssl rand -base64 24 | tr -d '\n')"

if [ -n "${LIVESYNC_PUBLIC_URL:-}" ]; then
    temporary="$(mktemp "$project_dir/.env.XXXXXX")"
    awk -v value="$LIVESYNC_PUBLIC_URL" '
        index($0, "LIVESYNC_PUBLIC_URL=") == 1 {
            print "LIVESYNC_PUBLIC_URL=" value
            next
        }
        { print }
    ' "$env_file" > "$temporary"
    chmod 0600 "$temporary"
    mv "$temporary" "$env_file"
fi

mkdir -p "$livesync_runtime_dir" "$couchdb_runtime_dir"
chmod 0700 "$runtime_root" "$livesync_runtime_dir" "$couchdb_runtime_dir"

config_temporary="$(mktemp "$couchdb_runtime_dir/local.ini.XXXXXX")"
cp "$project_dir/deploy/couchdb/livesync.ini" "$config_temporary"
chmod 0644 "$config_temporary"
mv "$config_temporary" "$couchdb_runtime_dir/local.ini"

chmod 0600 "$env_file"

echo "LiveSync secrets are ready in .env; values were not printed."
