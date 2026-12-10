#!/bin/bash
set -eu

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_DIR"

if [ -s bot.pid ]; then
    bot_pid="$(cat bot.pid)"
    if [[ "$bot_pid" =~ ^[0-9]+$ ]] && bot_command="$(/bin/ps -p "$bot_pid" -o command= 2>/dev/null)"; then
        if [[ "$bot_command" == *run_bot.py* ]]; then
            exit 0
        fi
    fi
fi

mkdir -p data/logs
exec .venv/bin/python -u run_bot.py >> data/logs/bot_cron.log 2>&1
