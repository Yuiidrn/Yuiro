# Yuiro 当前架构

Yuiro 由 Electron 桌宠壳和本机 Python Engine 组成。壳层负责窗口、设备权限、播放和 Live2D。引擎负责会话、对话、语音处理、工具、记忆和主动反馈裁决。系统操作默认通过 Python 原生执行后端，可选独立 C++ SystemDaemon。本地 TTS 推理运行在独立进程，云 TTS 则由 Provider 调用。

```mermaid
flowchart LR
    UI["Electron 渲染器<br/>聊天、播放、Live2D"]
    MAIN["Electron 主进程<br/>窗口与采集权限"]
    CV["调试台 / 视觉 Worker<br/>取帧与本地观察"]
    ENTRY["Python Engine<br/>HTTP / WebSocket 入口"]
    TURN["回合编排<br/>Session、代际、取消"]
    AGENT["AgentLoop<br/>模型与工具"]
    CONTEXT["ContextEngine / Memory"]
    VOICE["VoicePipeline / TTS Provider"]
    VISION["视觉识图 / 本人验证"]
    PRESENCE["Presence / AvatarRuntime<br/>反馈时机与动作意图"]

    UI <-->|"Electron IPC"| MAIN
    CV -->|"授权请求"| MAIN
    UI <-->|"本机 WS control / audio"| ENTRY
    CV -->|"显式识图 / 本人验证帧"| ENTRY
    ENTRY --> TURN
    TURN --> AGENT
    TURN --> VOICE
    AGENT --> CONTEXT
    ENTRY --> VISION
    VISION -->|"主动候选"| PRESENCE
    PRESENCE -->|"气泡与动作事件"| ENTRY
```

`main.py` 装配这些模块，也承担部分聊天、取消、切角和输出编排。SessionManager 管会话与回答代际，RuntimeRegistry 把取消和关闭通知发给各模块，EventBus 分发事件。各模块拥有自己的工作状态，例如语音队列和演出状态。

| 职责 | 源码入口 |
| --- | --- |
| 窗口与设备权限 | [Electron 主进程](shell/src/main/index.ts) · [采集权限](shell/src/main/visionCapture.ts) |
| HTTP、聊天与语音连接 | [Engine 接入](engine/yuiro/main.py) · [前端 WS 协议](shell/src/shared/engine-protocol.ts) |
| 会话与取消分发 | [SessionManager](engine/yuiro/runtime/session.py) · [RuntimeRegistry](engine/yuiro/runtime/contract.py) |
| 对话、上下文与记忆 | [AgentLoop](engine/yuiro/agent/__init__.py) · [ContextEngine](engine/yuiro/context/engine.py) · [Memory](engine/yuiro/memory/__init__.py) |
| 识别、合成与桌面播放 | [VoicePipeline](engine/yuiro/audio/__init__.py) · [TTS Provider](engine/yuiro/audio/providers.py) · [播放器](shell/src/renderer/src/composables/useVoiceInput.ts) |
| 视觉、主动反馈和模型动作 | [Vision](engine/yuiro/vision.py) · [Presence](engine/yuiro/presence/runtime.py) · [AvatarRuntime](engine/yuiro/avatar/runtime.py) |
| 角色配置和切换 | [角色存储](engine/yuiro/characters.py) · [切换事务](engine/yuiro/character_switch.py) |

## 术语用人话说

| 术语 | 在 Yuiro 里是什么意思 |
| --- | --- |
| **Runtime（运行时）** | 程序运行起来后，谁记着当前状态、谁负责启动和停止、多个任务撞在一起时谁决定顺序。这套责任和行为合起来就是 Runtime。 |
| **Session（会话）和 generation（代际）** | 会话是对话这一段的身份。代际像当前回答的编号。打断后编号更新，旧编号的音频即使晚到也应被丢弃。 |
| **采集授权 / 观察租约** | 选窗授权像「允许这一次打开指定窗口」。观察租约像「这次观察有效到什么时候」。停止或重开后，旧观察的结果应失效。每次开启都有独立身份，所以一直用 Hotaru 也需要区分前后两次观察。 |
| **契约** | 模块之间约好的做事规则。例如收到停止就清播放队列，迟到的旧音频不再播，清理完成时能报告状态。双方代码和测试都能检查这条规则。 |
| **停播与清理** | 播放器停止发声和口型是用户立刻能看到的结果。模型请求退出、合成队列释放还要单独确认。当前控制回执覆盖服务端控制路径，具体停音和后台回收可以各自测量。 |

详细规则见 [Runtime 规范](docs/spec/runtime-contract.md)。当前任务、延迟基线和历史验收见 [实施与验收](docs/plan/README.md)。
