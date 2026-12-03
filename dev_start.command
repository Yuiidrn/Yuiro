#!/usr/bin/env bash
# macOS 双击启动：在 Finder 里双击本文件，会用「终端」执行一键启动。
# （首次若提示"无法打开"，右键 → 打开，或在终端执行 chmod +x dev_start.command）
cd "$(dirname "$0")" || exit 1

./scripts/dev_start.sh "$@"
RC=$?

echo
if [ "$RC" -ne 0 ]; then
    echo "[失败] 退出码 $RC，日志见 .env-local/engine_start.err.log"
else
    echo "[完成] 已启动；停止请双击 dev_stop.command"
fi

# 双击启动时窗口不会自动关闭，按任意键收起
read -n 1 -s -r -p "按任意键关闭此窗口..."
echo
