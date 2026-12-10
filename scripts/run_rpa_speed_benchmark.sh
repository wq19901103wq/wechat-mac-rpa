#!/bin/bash
set -euo pipefail
umask 077

usage() {
    cat <<'EOF'
用法
  scripts/run_rpa_speed_benchmark.sh run <结果目录名>
  scripts/run_rpa_speed_benchmark.sh resume <结果目录名>

run 从 config/rpa_offline.json 读取每版默认并发，只跑同一批冻结开发题。
两版共用一份回复示例索引，并复用 Judge 评分材料快照和 Wiki 资料处理结果。
resume 沿用原任务的结果、并发和缓存设置。
EOF
}

action="${1:---help}"
case "$action" in
    --help|-h) usage; exit 0 ;;
    run|resume) [[ $# -ge 2 && $# -le 3 ]] || { usage >&2; exit 2; } ;;
    *) usage >&2; exit 2 ;;
esac

args=(shared --output="$2")
if [[ "$action" == resume ]]; then
    args+=(--resume)
else
    args+=(--development)
fi

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
exec "$root/.venv/bin/python" -B -u "$root/scripts/rpa_speed/benchmark.py" "${args[@]}"
