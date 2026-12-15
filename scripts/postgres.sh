#!/bin/sh
# Local Compose setup only. Do not load arbitrary environment files as shell scripts.
set -eu
password=$(sed -n 's/^POSTGRES_PASSWORD=//p' .env)
port=$(sed -n 's/^POSTGRES_PORT=//p' .env)
case "$password" in ''|*[!a-zA-Z0-9_-]*) echo 'Use a URL-safe local password.' >&2; exit 1;; esac
export DATABASE_URL="postgresql+psycopg://replay:$password@127.0.0.1:${port:-55432}/replay"
make init
uv run --frozen alembic check
if [ "${1:-}" = "test" ]; then
    uv run --frozen pytest -q
else
    make api
fi
