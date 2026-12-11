#!/bin/bash
# 安装/卸载 Bot LaunchAgent：异常退出自动拉起，正常退出（exit 0）不重启。
# 仅生成配置和调用 launchctl；单实例互斥仍由 run_bot.py 的 SingleInstanceLock 保证。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
TEMPLATE="$REPO_DIR/config/com.wechat-mac-rpa.bot.plist.example"
LABEL="com.wechat-mac-rpa.bot"
PLIST_DIR="$HOME/Library/LaunchAgents"
PLIST_PATH="$PLIST_DIR/$LABEL.plist"
DOMAIN="gui/$(id -u)"
SERVICE="$DOMAIN/$LABEL"
ACTION="${1:-install}"

case "$ACTION" in
  install)
    if [ ! -x "$REPO_DIR/.venv/bin/python" ]; then
      echo "❌ 未找到 $REPO_DIR/.venv/bin/python，请先创建项目虚拟环境" >&2
      exit 1
    fi
    mkdir -p "$PLIST_DIR" "$REPO_DIR/data/logs"
    ESCAPED_REPO_DIR="$(printf '%s' "$REPO_DIR" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g')"
    sed "s|__REPO_DIR__|$ESCAPED_REPO_DIR|g" "$TEMPLATE" > "$PLIST_PATH"
    if command -v plutil >/dev/null 2>&1; then
      plutil -lint "$PLIST_PATH"
    fi
    if [ "${2:-}" != "--no-start" ]; then
      launchctl bootout "$SERVICE" 2>/dev/null || true
      launchctl bootstrap "$DOMAIN" "$PLIST_PATH"
      launchctl enable "$SERVICE"
      echo "✅ 已安装并启动 ${LABEL}（异常退出自动重启，日志见 data/logs/bot_launchd.*.log）"
    else
      echo "✅ 已写入 ${PLIST_PATH}（未启动）"
    fi
    ;;
  uninstall)
    launchctl bootout "$SERVICE" 2>/dev/null || true
    rm -f "$PLIST_PATH"
    echo "✅ 已停止并移除 $PLIST_PATH"
    ;;
  *)
    echo "用法: $0 [install [--no-start] | uninstall]" >&2
    exit 2
    ;;
esac
