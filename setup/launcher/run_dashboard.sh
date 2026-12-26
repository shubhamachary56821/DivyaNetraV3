#!/usr/bin/env bash
ROOT=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../.." && pwd)
mkdir -p "$ROOT/data/dashboard"
export PYTHONDONTWRITEBYTECODE=1
exec "$ROOT/dashboard/.venv/bin/python" "$ROOT/dashboard/desktop_app.py" \
  > "$ROOT/data/dashboard/launcher.log" 2>&1
