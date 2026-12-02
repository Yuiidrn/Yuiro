#!/usr/bin/env bash
# 一键关闭 Yuiro 前端（壳层）+ 后端（引擎）
#
# 用法：./scripts/dev_stop.sh [--quiet]
#
# 关闭顺序：先壳层、后引擎。壳层要先停 —— 否则引擎断开期间前端会刷一堆
# 重连错误，看着像"关不干净"。
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNDIR="$ROOT/.env-local/run"

QUIET=0
[ "${1:-}" = "--quiet" ] && QUIET=1
log() { [ "$QUIET" -eq 1 ] || echo "$@"; }

# 递归终止进程树（pnpm -> electron-vite -> node/electron）
kill_tree() {
  local pid="$1" child
  for child in $(pgrep -P "$pid" 2>/dev/null || true); do
    kill_tree "$child"
  done
  kill -TERM "$pid" 2>/dev/null || true
}

stop_by_pidfile() {
  local name="$1" file="$RUNDIR/$1.pid"
  [ -f "$file" ] || return 0
  local pid
  pid="$(cat "$file" 2>/dev/null || true)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
    log "==> 停止 $name（PID $pid）"
    kill_tree "$pid"
    for _ in 1 2 3 4 5 6 7 8 9 10; do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.3
    done
    if kill -0 "$pid" 2>/dev/null; then
      log "    $name 未响应 TERM，强制结束"
      kill -KILL "-$pid" 2>/dev/null || kill -KILL "$pid" 2>/dev/null || true
    fi
  else
    log "==> $name 未在运行（pid 文件已过期）"
  fi
  rm -f "$file"
}

# 1) 壳层
stop_by_pidfile shell

# 2) 引擎（pid 文件 + 端口兜底）
stop_by_pidfile engine
if [ "$QUIET" -eq 1 ]; then
  "$ROOT/scripts/engine/engine_stop.sh" >/dev/null 2>&1 || true
else
  "$ROOT/scripts/engine/engine_stop.sh"
fi

# 3) 清理过期 pid 文件
rmdir "$RUNDIR" 2>/dev/null || true
log ""
log "==> 已关闭（引擎 8200 / TTS 5005,5000 已释放）"
