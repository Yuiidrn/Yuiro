#!/usr/bin/env bash
# 一键启动 Yuiro 后端（引擎）+ 前端（Electron 壳层）
#
# 用法（仓库根目录）：
#   ./scripts/dev_start.sh              # 引擎后台 + 壳层后台，脚本立即返回
#   ./scripts/dev_start.sh --fg         # 壳层前台（看 HMR 日志；Ctrl+C 会同时停掉全部）
#   ./scripts/dev_start.sh --no-shell   # 只起引擎
#   ./scripts/dev_start.sh --no-engine  # 只起壳层（引擎已在别处运行）
#   ./scripts/dev_start.sh --reload     # 引擎热重载（注意 BGE-M3 子进程可能冲突）
#   ./scripts/dev_start.sh --no-log     # 不另开终端跟踪引擎日志
#
# 默认会用 AppleScript 另开一个「终端」窗口 `tail -f engine_start.out.log`，
# 方便一边看桌宠一边看后端日志（关掉该窗口不影响引擎运行）。
#
# 关闭：./scripts/dev_stop.sh
#
# 两个设计约定：
#   1) 顺序固定为「先引擎、等健康检查通过、再壳层」——壳层启动时立刻连
#      http://127.0.0.1:8200，引擎没起来会一直重连。
#   2) 已经在跑且健康的部分直接复用，不杀掉重来（首次加载 BGE-M3 要 20-40 秒，
#      每次重启都等一遍没有意义）。需要干净重启时先 dev_stop。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNDIR="$ROOT/.env-local/run"
PORT="${YUIRO_PORT:-8200}"
ENGINE_OUT="$ROOT/.env-local/engine_start.out.log"
ENGINE_ERR="$ROOT/.env-local/engine_start.err.log"
SHELL_OUT="$ROOT/.env-local/shell_dev.out.log"
SHELL_ERR="$ROOT/.env-local/shell_dev.err.log"

FG=0
NO_SHELL=0
NO_ENGINE=0
RELOAD=0
NO_LOG=0

for arg in "$@"; do
  case "$arg" in
    --fg) FG=1 ;;
    --no-shell) NO_SHELL=1 ;;
    --no-engine) NO_ENGINE=1 ;;
    --reload) RELOAD=1 ;;
    --no-log) NO_LOG=1 ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "未知参数: $arg（可用 --fg / --no-shell / --no-engine / --reload / --no-log）" >&2; exit 2 ;;
  esac
done

mkdir -p "$RUNDIR" "$ROOT/.env-local"

engine_alive() {
  curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1
}

kill_tree() {
  local pid="$1" child
  for child in $(pgrep -P "$pid" 2>/dev/null || true); do
    kill_tree "$child"
  done
  kill -TERM "$pid" 2>/dev/null || true
}

# 另开一个「终端」窗口实时跟踪引擎日志（关掉窗口不影响引擎）。
# 没有 osascript（Linux / SSH 无 GUI）时只给提示，不阻断启动。
open_engine_log_window() {
  local log="$1"
  touch "$log" 2>/dev/null || true
  if command -v osascript >/dev/null 2>&1; then
    if osascript >/dev/null 2>&1 <<EOF
tell application "Terminal"
    activate
    do script "tail -n 40 -f '$log'"
end tell
EOF
    then
      echo "==> 已另开「终端」窗口跟踪引擎日志"
      return 0
    fi
  fi
  echo "    提示: 另开终端执行 tail -f $log"
}

# ---- 现状探测 ---------------------------------------------------------------
SHELL_PID=""
if [ -f "$RUNDIR/shell.pid" ]; then
  candidate="$(cat "$RUNDIR/shell.pid" 2>/dev/null || true)"
  if [ -n "$candidate" ] && kill -0 "$candidate" 2>/dev/null; then
    SHELL_PID="$candidate"
  else
    rm -f "$RUNDIR/shell.pid"
  fi
fi

# ---- 后端 -------------------------------------------------------------------
if [ "$NO_ENGINE" -eq 1 ]; then
  echo "==> 跳过引擎（--no-engine）"
elif engine_alive; then
  echo "==> 引擎已在运行并健康（端口 $PORT），直接复用"
  if [ "$NO_LOG" -eq 0 ]; then open_engine_log_window "$ENGINE_OUT"; fi
else
  if [ ! -x "$ROOT/.venv/bin/python" ] && [ ! -x "$ROOT/.env-local/engine-venv2/bin/python" ]; then
    echo "未找到 Python 虚拟环境，请先执行: ./scripts/setup/mac/bootstrap.sh" >&2
    exit 1
  fi
  echo "==> 启动引擎（端口 $PORT）"
  if [ "$RELOAD" -eq 1 ]; then
    "$ROOT/scripts/engine/engine_start.sh" --bg --reload
  else
    "$ROOT/scripts/engine/engine_start.sh" --bg
  fi

  # 尽早开窗：模型加载（BGE-M3）阶段的日志也能看到
  if [ "$NO_LOG" -eq 0 ]; then open_engine_log_window "$ENGINE_OUT"; fi

  echo "==> 等待引擎健康检查（首次启动要加载 BGE-M3，通常 20-40 秒）"
  READY=0
  for i in $(seq 1 90); do
    if engine_alive; then
      READY=1
      echo "    引擎已响应（耗时 ${i}s）"
      break
    fi
    if [ $((i % 5)) -eq 0 ]; then
      echo "    已等待 ${i}s ..."
    fi
    sleep 1
  done

  if [ "$READY" -ne 1 ]; then
    echo "引擎 90 秒内未就绪，日志尾部：" >&2
    tail -n 20 "$ENGINE_ERR" 2>/dev/null || true
    tail -n 20 "$ENGINE_OUT" 2>/dev/null || true
    exit 1
  fi
fi

# ---- 前端 -------------------------------------------------------------------
if [ "$NO_SHELL" -eq 1 ]; then
  echo "==> 跳过壳层（--no-shell）"
elif [ -n "$SHELL_PID" ] && [ "$FG" -eq 0 ]; then
  echo "==> 壳层已在运行（PID $SHELL_PID），直接复用"
else
  if [ ! -d "$ROOT/shell/node_modules" ]; then
    echo "未找到 shell/node_modules，请先执行: cd shell && pnpm install" >&2
    exit 1
  fi

  if [ "$FG" -eq 1 ]; then
    # 前台只能有一个实例：先把后台那份停掉
    if [ -n "$SHELL_PID" ]; then
      echo "==> 停止已有壳层（PID $SHELL_PID）"
      kill_tree "$SHELL_PID"
      rm -f "$RUNDIR/shell.pid"
    fi
    echo "==> 壳层前台运行（Ctrl+C 退出并关闭引擎）"
    cd "$ROOT/shell"
    trap '"$ROOT/scripts/dev_stop.sh" --quiet >/dev/null 2>&1 || true' INT TERM
    pnpm dev
    "$ROOT/scripts/dev_stop.sh" --quiet >/dev/null 2>&1 || true
  else
    echo "==> 启动壳层（后台）"
    cd "$ROOT/shell"
    nohup pnpm dev >"$SHELL_OUT" 2>"$SHELL_ERR" &
    echo $! >"$RUNDIR/shell.pid"
    sleep 3
    if ! kill -0 "$(cat "$RUNDIR/shell.pid")" 2>/dev/null; then
      echo "壳层启动失败，日志尾部：" >&2
      tail -n 20 "$SHELL_ERR" 2>/dev/null || true
      exit 1
    fi
    echo "==> 壳层已启动（PID $(cat "$RUNDIR/shell.pid")）"
  fi
fi

echo ""
echo "==> 当前状态"
if [ "$NO_ENGINE" -eq 0 ]; then
  echo "    引擎: http://127.0.0.1:$PORT  （日志: tail -f $ENGINE_OUT）"
fi
if [ "$NO_SHELL" -eq 0 ] && [ "$FG" -eq 0 ]; then
  echo "    壳层: tail -f $SHELL_ERR"
fi
echo "    关闭: ./scripts/dev_stop.sh"
