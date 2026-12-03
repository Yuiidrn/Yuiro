#!/usr/bin/env bash
# macOS 双击关闭：在 Finder 里双击本文件，会用「终端」执行一键关闭。
cd "$(dirname "$0")" || exit 1

./scripts/dev_stop.sh "$@"
RC=$?

echo
if [ "$RC" -ne 0 ]; then
    echo "[提示] 关闭过程有异常，退出码 $RC"
else
    echo "[完成] 已关闭"
fi

read -n 1 -s -r -p "按任意键关闭此窗口..."
echo
