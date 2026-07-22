#!/bin/sh
set -eu
umask 077

project_dir="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
output_file="$project_dir/runtime/livesync-setup.txt"
temporary="$(mktemp "$project_dir/runtime/livesync-setup.XXXXXX")"

cleanup() {
    rm -f "$temporary"
}
trap cleanup EXIT

cd "$project_dir"
set -a
. "$project_dir/.env"
set +a

public_url="${LIVESYNC_PUBLIC_URL:?LIVESYNC_PUBLIC_URL is required in .env}"

docker compose \
    -f docker-compose.yml \
    -f docker-compose.server.yml \
    --profile sync \
    run --rm --no-deps \
    -e "LIVESYNC_COUCHDB_URL=$public_url" \
    --entrypoint node \
    livesync-cli \
    /app/generate-setup-uri.mjs > "$temporary"

chmod 0600 "$temporary"
mv "$temporary" "$output_file"
trap - EXIT

echo "Obsidian setup information written to runtime/livesync-setup.txt."
