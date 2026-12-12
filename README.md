# Yuiro

Yuiro 是运行在桌面的 Live2D 伙伴。它能文字和语音对话、记住用户允许保存的信息、识图，并通过表情、动作和歌曲片段演出回应。当前重点是让 Hotaru 的听、说、看、演更自然，Hiyori 继续使用同一套引擎和独立角色配置。

## 启动

| 平台 | 启动 | 停止 |
| --- | --- | --- |
| Windows | 双击 `dev_start.bat` | 双击 `dev_stop.bat` |
| macOS | 双击 `dev_start.command` | 双击 `dev_stop.command` |

脚本会先确认引擎健康，再启动桌宠壳。Windows 默认另开一个后端日志窗口。开发时可用 `.\scripts\dev_start.ps1 -Foreground` 或 `./scripts/dev_start.sh --fg` 查看壳层输出。

首次配置从 [配置示例](engine/config.example.toml) 开始。Windows 的环境、测试和独立进程启动命令见 [开发约定](AGENTS.md)，macOS 的依赖安装见 [macOS 指南](docs/setup/macos.md)。云服务密钥用本机安全存储配置。角色配置和用户数据存放在本地。

启动后可访问 `http://127.0.0.1:8200/health` 确认引擎就绪，再在桌宠聊天坞发送一条文字。遇到语音延迟，先从日志确认停在哪一段：监听、识别、模型生成、合成或播放。

Windows 上让 Codex 检查桌宠界面时，在仓库根目录执行：

```powershell
.\dev_start.bat -Inspect -NoLogWindow
.\scripts\dev_status.ps1 -WaitSeconds 20 -Screenshot
```

`-Inspect` 启用本机 Electron 调试端口 9222。状态命令输出 JSON，包含引擎健康、控制会话和 Live2D 首帧就绪状态。截图写到 `.env-local/run/renderer.png`，日志路径随状态返回。普通双击启动时调试端口默认关闭。

| 修改 | 如何验证 |
| --- | --- |
| Vue 页面和样式 | 保存后由 Vite 热更新，运行 `dev_status.ps1` 检查；必要时加 `-ReloadPage` 刷新桌宠页 |
| Electron 主进程或 preload | 启动器使用 `pnpm dev --watch`，保存后由 electron-vite 重建；需要干净启动时传 `-Restart Shell` |
| Python 引擎或配置 | 执行 `dev_start.bat -Restart Engine -NoLogWindow`，已启动的桌宠自动重连 |
| Python 源码自动重载 | 显式传 `-Reload` 开启 Uvicorn 监视，模型进程随引擎重启 |
| 两端一起冷启动 | 传 `-Restart All`，已登记的壳层会沿用检查模式 |

自动化调用批处理时设置 `$env:YUIRO_NONINTERACTIVE='1'`，直接返回退出码。启停脚本使用 `.env-local/run` 中的进程记录。旧脚本或手动命令启动的实例占用端口时，先用原入口关闭，再用当前批处理启动。

## 文档入口

| 想了解 | 从这里开始 |
| --- | --- |
| 实际架构、模块分工、Runtime 术语 | [架构总览](ARCHITECTURE.md) |
| 当前优先级、已有优化和验收记录 | [实施与验收](docs/plan/README.md) |
| 长期目标、开发约束和接口规范 | [Goal](docs/goal/README.md) · [架构规范](docs/spec/README.md) |
| 配置、密钥和许可 | [配置规范](config/CONFIG_SPEC.md) · [API 与密钥](config/API_KEYS.md) · [第三方许可](third-party-notices.md) |
