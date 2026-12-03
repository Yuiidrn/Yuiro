# 实施与验收

当前主线是 Hotaru 的稳定、低延迟和自然演出。Hotaru 承担日常体验与性能验收，Hiyori 在共享链路变更时做兼容冒烟。模块分工和术语见 [当前架构](../../ARCHITECTURE.md)，长期目标见 [统一 Goal](../goal/2026-10-23-unified-architecture-engineering-goal.md)。

## 下一轮优先级

| 顺序 | 工作 | 验收 |
| --- | --- | --- |
| P0 · 回合交付和取消 | 沿用 Session、取消广播和播放器停播。补齐 Hotaru 回合身份贯穿输出、停播与后台清理各自的完成证据。 | 合成中、播放中、旧包迟到都能接住新一句。旧声音、气泡、动作零复活，相关队列和任务最终归零，停播延迟无回退。 |
| P1 · 日常延迟 | 复用已有探针按 VAD、ASR、LLM 首句、翻译、TTS 首包、渲染排期分段复测，按测到的瓶颈优化。 | 同一 Hotaru 配置做前后同题对照，分列冷启动、热路径和 CV 并发。标明音频排期与实际出声的测量口径。 |
| P2 · 视觉反应 | 让主动候选带上发起时的观察身份与有效期，复用 Presence 裁决。 | 停止或快速重开后，旧观察结果不会触发问候。再验真人重入、忙碌时的克制和 Live2D 表演。 |

## 已有延迟优化，直接接着用

| 已有工作 | 证据与下一步 |
| --- | --- |
| 首句流式交付、取消通知并发、有界队列 | 受控 64 句压力下，翻译在途任务峰值从 **64 降到 4**，仍按序交付。后续沿用该实现并测 Hotaru 当前端到端表现。 [流式交付](2026-11-23-architecture-consolidation.md) · [任务预算](2026-11-23-runtime-feed-budget.md) |
| Fish 首块、SDK 冷路径、播放器缓冲 | 已拆分供给首包、本地积累和播放排期。历史 12 次控制打断没有迟到音频重新起播。双语同轮输出仍是默认关闭的实验。保留已知渲染端长停顿与长稳样本缺口。 [首块与双语实验](2026-11-24-output-latency-experiment.md) · [首响关键路径](2026-11-25-first-response-critical-path.md) |
| ASR 模型按需与可选进程隔离 | 已有驻留与释放测量，首次开麦仍可能受模型加载长尾影响。冷开麦和热对话分开复测。 [语音模型驻留](2026-11-26-same-turn-search-voice-residency.md) · [可选隔离](2026-11-26-voice-worker-search-closure.md) |

## 常用验收

- [视觉：选窗、本人重入、挥手与真实设备门槛](2026-11-29-vision-feasibility.md) · [视觉体验路线](2026-12-01-vision-experience-roadmap.md)
- [Hotaru 主桌宠演出](2026-11-29-song-desktop-install.md) · [人格与上下文校准](2026-11-29-persona-context-organization.md)
- [角色切换](C0-live-acceptance.md) · [Fish Audio 实机验收](C0-fish-audio-acceptance.md)

按日期查原始阶段报告、旧 Sprint 表和诊断证据，请看 [历史实施索引](history.md)。
