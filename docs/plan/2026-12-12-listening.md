# 说话中的倾听反馈与采音延迟

## 目标与验收计划

用户正在讲一段话，桌宠在听到持续人声后抬头，遇到短暂停顿时轻点一次头，随后继续听。镜头里有已确认的单人时维持注视。避免把短噪声、停帧、未开麦时的声音或桌宠自己的朗读当作倾听机会。

- 采音在壳层音频线程按引擎的 512 个 16 kHz 采样窗口交付。沿用设备选择、等待模型、会话、打断开关、PCM 通道、语音识别和取消路径。跨块延续重采样相位，旧环境保留兼容采音。无新增模型、权限、WS 事件或内核实体。
- 动作只使用当前输入经过 VAD 确认后的短时电平，复用物理前注视、头部追随与冷却。关麦、取消、切角、播放、鼠标和完整动作接管后不补演。无音频记录、身份推断或补发请求。多人的发言归属不在这次推断范围内。
- 比较当前 4096 采样分块与新路径。覆盖不同采样率、静音、真实 Silero 识别、两套角色、抢占与重复启停。验收要求有可重复的交付等待时间下降、无跨轮样本、姿态一致且交接限速，保留首句和镜头回归。实测与模拟分开记录。
- 参考 [MDN AudioWorklet](https://developer.mozilla.org/en-US/docs/Web/API/AudioWorklet)、[LiveKit 轮次与打断](https://docs.livekit.io/agents/logic/turns/)和 [会话轮次研究综述](https://aclanthology.org/2025.iwsds-1.27/)。停顿仅为轻动作机会，不能代替话轮结束或判断用户意图。

## 交互与实现

在[角色表演设置](../../shell/src/renderer/src/dev/components/EmbodiedPerformanceCard.vue)中新增「说话时略抬头，停顿时轻点头」，按角色保存，默认开启。需要手动开麦，摄像头可关闭。可以说「我刚才看见了」，稍停约 0.4 秒，再说「一颗很亮的星星」。连续说话时不会跟着每个字晃头。

- [采音线程](../../shell/src/renderer/src/utils/micCapture.ts)只做[连续重采样与分帧](../../shell/src/renderer/src/utils/micFrames.ts)。相位跨块延续，线性插值后每 32 ms 把 512 个有符号 16 位采样及电平移交主线程。没有音频输出。不可用时回退到 1024 采样的 ScriptProcessor，仍按同一窗口交付。音频图、麦克风与播放分别释放。
- [语音输入](../../shell/src/renderer/src/composables/useVoiceInput.ts)负责校验和上行。收到当前会话、角色和代际的 VAD 活跃事件后才让画布读取电平。迟到 120 ms 的电平不触发动作。半双工时屏蔽繁忙期上行，恢复时按音频图时钟拒绝迟到包，将跨界窗口的旧前缀静音。采样时刻取工作线程当前音频块时钟，兼容路径只能用回调时的时钟，无法精确定位设备采样边界。
- [协议](../../shell/src/shared/engine-protocol.ts)给已有的开麦和 VAD 状态增加可选的开麦序号。停播通知可携带该序号及是否仍在录音。[引擎](../../engine/yuiro/audio/__init__.py)先接管开始录音的帧，再执行打断。同步备用路径曾在清理时误删上一帧和下一帧已到达的半窗，逐字节回归已覆盖。发送通知前再次验证输入。前端在同一次开麦、已开启打断、VAD 已生效且引擎确认保留录音时，等新代际的完整输入窗口再本地恢复倾听。兼容旧引擎，缺少确认时不恢复。
- [倾听动作](../../shell/src/renderer/src/avatar/listeningReaction.ts)根据相对峰值和底噪阈值累计人声。约 110 ms 后开始抬头，累计约 470 ms 人声并停顿约 160 ms 后可轻点一次头，持续 540 ms。与听完后的动作共用冷却。断样超过 140 ms 清空积累。VAD、音量和停顿都只能提供线索，无法确定语义或谁在说话。
- [画布](../../shell/src/renderer/src/components/Live2DCanvas.vue)在物理更新前合成俯仰角，沿用每秒 45° 的追随速度上限。已有有效镜头目标时保留注视方向。关闭意图注视时单独控制头部。鼠标、完整动作与朗读优先。新功能不自动开麦、开镜、保存语音或向模型发请求。

## 实测与边界

[逐次数据及检查清单](2026-12-12-listening-evidence.json)。macOS arm64、Electron 33.4.11。每个角色每种情形一次，先运行 Git 版本 `1cb2980` 的采音组件，再运行工作区版本，其余共用相同的画布和引擎。下面是单次观测，不能当作延迟分位数。

| 从第一段合成音源起算 | 首个含信号包上行，旧 → 新 | 前端收到 VAD 开始，旧 → 新 | 新版抬头 | 新版点头 | 停播通知到恢复倾听 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Hotaru 普通 | 75 → 27 ms | 243 → 155 ms | 339 ms | 1685 ms | — |
| Hiyori 普通 | 85 → 27 ms | 171 → 155 ms | 339 ms | 1680 ms | — |
| Hotaru 插话 | 67 → 27 ms | 235 → 155 ms | 373 ms | 1685 ms | 64 ms |
| Hiyori 插话 | 85 → 21 ms | 171 → 149 ms | 368 ms | 1645 ms | 64 ms |

[回环测试](../../scripts/diag/listening_canvas.cjs)用 macOS Tingting 合成两段语音，第一段在 1362 ms 结束，第二段在 1782 ms 开始。由音频图代替真实输入设备，经过实际分帧、本机 WebSocket、[临时 VoicePipeline 和已预热的 Silero](../../scripts/diag/listening_bridge.py)、Vue 及两套 Live2D 画布。插话模拟引擎朗读占用和代际推进，走本地打断路径。没有真实外放、麦克风、摄像头、ASR、LLM 或云服务，未测设备到用户听见回复的端到端延迟、回声、多人发言归属和真人舒适度。

- 时钟为 48 kHz 音频图。首包要求有采样绝对值超过 320。音源起点与采音分块有相位差，首个含信号包可以早于 32 ms。抬头与点头分别取倾听俯仰量首次超过 +0.15° 和低于 −1°，屏幕实际可见时刻还受刷新和显示设备影响。
- 新版四次均在停顿内点头一次，结束后均已释放。实际物理输入的头部最低角度在 −2.31° 至 −2.20°。Hotaru 使用模拟的有效单人位置，点头时仍朝镜头目标看。Hiyori 关闭镜头输入。含对照共 5442 帧，物理前后姿态不一致 0 帧。
- 另行复测[双人同框](2026-12-12-pair-attention.md)，Hotaru 和 Hiyori 首次获得镜头目标的三次中位数为 95 和 90 ms。4917 帧没有物理前后姿态不一致。音频输出交接另测 8 次，旧解码返回前新音频均已排期。
- [分帧测试](../../scripts/diag/voice_capture_test.cjs)覆盖 8 至 192 kHz 的七个采样率，逐点对比连续相位。假设音频线程每次收到 128 采样，计算 60 秒内 1875 个窗口凑齐后额外等待的理论 P50 / P95。44.1 kHz 从 47.964 / 89.832 ms 降至 1.451 / 2.757 ms，48 kHz 从 53.333 / 85.333 ms 降至 0 / 0 ms。零仅表示分块对齐，仍需收集音频和调度。[生产包离线检查](../../scripts/diag/voice_capture_bundle.cjs)沿用页面 CSP，44.1、48、96 kHz 各 2 秒均交付 62 个完整窗口且输出静音。
- 在 48 kHz 下，上行从每秒约 11.7 包增至 31.25 包，PCM 约 32 KB/s。引擎 32 包队列对应积压时长从约 2.73 秒降到 1.02 秒。长时间阻塞仍可能按现有策略断开连接。尚未在低配机上验证持续负载。
- 1517 项引擎测试、20 组前端检查、类型检查、构建与空白检查通过。新增的回环脚本和打断测试通过 Ruff。音频主模块与引擎入口仍有既存 Ruff 报告，与基线按规则和消息比较无新增项。

## 复测命令

在仓库根目录运行。需要语音依赖、两套角色资源、Tingting 语音和包含对照版本的 Git 历史。双人回归另需视觉模型和公开图片样本。

```bash
source config/env.sh
(cd engine && ../.venv/bin/python -m pytest tests/ -q)
(cd shell && pnpm typecheck && pnpm build)
node scripts/diag/voice_capture_test.cjs
node scripts/diag/attention_response_test.cjs
node scripts/diag/voice_output_handoff_live.cjs
shell/node_modules/.bin/electron scripts/diag/voice_capture_bundle.cjs
shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs --listen
shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs --listen --barge
shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs --pair
```
