#!/bin/sh
set -eu

ROOT="$(CDPATH= cd -- "$(dirname "$0")" && pwd)"
if [ -x "$ROOT/.venv-duckdb/bin/python" ]; then
    exec "$ROOT/.venv-duckdb/bin/python" "$ROOT/app.py" "$@"
fi
exec python3 "$ROOT/app.py" "$@"
