#!/bin/sh
# Run only in a new temporary checkout, without passing provider credentials to the service.
set -eu
umask 077
root=$(mktemp -d)
root=$(cd "$root" && pwd -P)
revision=77d2a25c4d12b8cb2cd997f44533663b84a5e38a
echo "Isolated Five Whys checkout and synthetic Desk database: $root"
git init -q "$root/agent"
git -C "$root/agent" fetch -q --depth=1 https://github.com/sokldjs554/five-whys-agent.git "$revision"
git -C "$root/agent" checkout -q --detach "$revision"
test "$(git -C "$root/agent" rev-parse HEAD)" = "$revision"
uv venv --python 3.12 "$root/venv"
py="$root/venv/bin/python"
uv pip sync --python "$py" sdk/five-whys-requirements.txt
# MCP servers run in child processes without PYTHONPATH.
site=$("$py" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
printf '%s\n' "$root/agent/src" > "$site/five_whys.pth"
cd "$root"
exec env -i HOME="$root" LANG=C.UTF-8 PATH="$root/venv/bin:/usr/bin:/bin" \
    PYTHONDONTWRITEBYTECODE=1 DESK_DB="$root/jobs.db" \
    "$py" -m uvicorn fivewhys.api:app --host 127.0.0.1 --port 8811
