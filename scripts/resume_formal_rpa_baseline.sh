#!/bin/bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec "$root/.venv/bin/python" -B -u \
    "$root/data/reply-quality-20261124/formal-rpa-baseline/run.py" \
    --workers 2 "$@"
