#!/bin/zsh
set -eu
cd "${0:A:h}"
exec .venv/bin/python -u "$PWD/run_bot.py" --versions "$@"
