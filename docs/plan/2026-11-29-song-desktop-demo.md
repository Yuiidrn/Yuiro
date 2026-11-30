# Hotaru 歌唱片段：独立桌面演示

## 目标与范围

用户授权自行完成并在桌面呈现示例。沿用生产 Live2DCanvas、SongClipCard 和 WebAudio 调度；独立演示入口，不启动第二套桌宠/引擎，不改真实角色、聊天、音乐平台配置。

音乐为本地生成的原创合成钢琴琶音与合成元音，不是 millsage 歌曲，不是汐见莹原唱，也没有克隆声音。字幕为示例，不是歌词转写。音频只放 `.env-local/song-demo/`，不纳入版本库。

## 实现与编排

- 模型：Hotaru `016_live-mode_live_01`，真实键盘舞台资源；没有独立表情文件，使用动作内表情。
- 30.266 秒：0 秒 Motion#0 开场；4.983 秒 Motion#3 演奏；15.633 秒 Motion#6 第二段演奏；26.283 秒 Motion#1 收尾。按本模型实际资源时长排队，不跨套复用索引。
- 主混音和静音分析元音轨用相同 WebAudio 时钟、offset、duration；元音轨不重复发声，RMS 驱动开合嘴。
- 演示左侧突出模型，右侧展示音轨、裁切、音量与播放/停止；完整时间轴编排仍在调试台。
- 演示独立 userData，最小沙箱预加载只开放固定模型清单；不暴露引擎密钥/系统控制，不提供主动注视。关闭演示不会退出主桌宠。

## 桌面验证与证据

实际构建后的 Electron 窗口运行，不是截图拼图。完成两轮完整播放及各自再次播放后的手动停止；同钟双音源、四个真实时钟 cue、字幕切换、RMS采样、自然结束后恢复可播放、停止后不再采样均通过。第二轮使用已保存的音轨生成脚本，确保可重复。未出现界面错误。

- [完整运行数据](song-demo-desktop/live-check.json)
- [第一段演奏截图](song-demo-desktop/performance-01.png)
- [第二段演奏截图](song-demo-desktop/performance-02.png)
- [收尾截图](song-demo-desktop/completed.png)

`song_clip_test.cjs`、`song_player_test.cjs`、前端类型检查和构建通过。`song_demo_live.py` 验证实际窗口，不连接主桌宠调试端口。

尚未验证真实歌曲/原唱、音素级嘴形、精确琴键指法或人的扬声器听感。此次是独立排演窗口验证，尚未将歌曲执行绑定主桌宠 Session/Generation 或 Agent 工具。不能据此宣称真实歌曲演出集成已经交付。

## 重现

根目录加载 `config/env.ps1`，执行：

```powershell
& .env-local/engine-venv2/Scripts/python.exe scripts/diag/song_demo_audio.py
Set-Location shell
pnpm build
Set-Location ..
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
& shell/node_modules/electron/dist/electron.exe scripts/diag/song_desktop_demo.cjs
```

在窗口选择 `.env-local/song-demo/demo-piano-vowels.wav` 和 `demo-vowels.wav`，点“播放片段”。当前已经选好，可直接重播。自动验证可以运行 `scripts/diag/song_demo_live.py`；它只访问演示端口 9233。若窗口已经启动，不再重复启动。

## 收口

保留桌面演示窗口、音频已载入、停止且可重播；主引擎/主桌宠未重启，角色配置未变。新增演示代码、截图及本记录保留工作区未提交，不打包或提交其他既有未提交改动。
