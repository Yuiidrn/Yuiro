# 视觉感知（CV）能力规划任务书（供外部 AI 分析）

日期：2026-11-29
状态：规划输入文档（尚未实施）

> **用途**：本文档用于喂给外部 AI 做方案调研、可行性分析与分步实施规划。
> **事实边界**：本文所有"已落地"结论均来自 2026-11-29 的源码与 `docs/plan/` 执行记录；
> 凡本文未给出的实现细节，请标注为"假设/待确认"，不要虚构。
> 本文与 `docs/spec/`（规范层，权威）冲突时**以 spec 为准**。

---

## 0. 给你的角色约束

你要同时交付两件事，且不能割裂：
- **A**：为 Yuiro 新增"视觉感知"能力（摄像头影像 + 屏幕状态）的规划；
- **B**：在推进 A 的同时处置现存遗留项（见第 5 节）。

产出请聚焦 **规划 / 边界 / 取舍 / 顺序 / 验收标准**，不要替我决定具体技术库（给备选与理由即可）。

---

## 1. 项目概览

Yuiro 是本地运行的**声控桌面宠物 / 具身个人 Agent**，目标是 Neuro-sama 式长期陪伴角色，同时具备真实桌面操作能力。

进程拓扑（固定，不打算改微服务）：

```
Electron Shell（UI / Live2D / 语音采集 / 桌宠窗口 / 独立回复窗 / 日记窗）
        ↕  WebSocket（类型化事件契约）
Python Engine（Agent / 记忆 / 语音 / 上下文 / 能力 / 系统操作 / 检索 / 日记）
        ↕  stdio JSON-RPC（可选）
C++ SystemDaemon（Windows 原生能力，如系统媒体控制）
```

关键前提：
- 单机家用 PC，**RTX 3060 / 12GB 显存**；TTS / ASR / 嵌入模型已存在资源争抢史。
- 长期保持 **Single Process + Modular Runtime**，明确禁止微服务化、禁止引入消息队列。
- 双角色（Hiyori / Hotaru Shiomi），配置、数据、调试台、切换均需隔离。
- 执行后端可替换：`native`（Python，默认）与 `daemon`（C++，可选），行为契约一致。

---

## 2. 架构现状（截至 2026-11-29）

### 2.1 四层蓝图

```
Experience Layer     Desktop / Chat UI / Voice / Live2D / Proactive / Task Panel
Embodiment Runtime   SpeechRuntime · AvatarRuntime · Emotion · Presence
Agent Harness        SessionRuntime · Event Log · ContextEngine · Agent Loop
                     Task/Plan Runtime · Cancellation · Skill · Artifact
Capability & Exec    Tools · Plugins · MCP · Sandbox · Policy · Approval
                     Execution Backend(native / daemon) · Providers · Storage
```

### 2.2 六个一等实体（新增能力必须落到其中之一）

| 实体 | 回答的问题 |
|---|---|
| **Session** | 这次交互属于谁？（generation 代际权威；可挂起/回收/复活/归档/列出） |
| **Task** | 我正在完成什么目标？（跨多轮状态机 + Journal 落盘 + 重启恢复 + 计划审批） |
| **Event** | 已经发生了什么？（append-only 事件日志，JSONL 落盘，可回放） |
| **Intent** | 下一步想做什么？（AvatarIntent / ProactiveIntent / SpeechIntent / InterruptIntent） |
| **Artifact** | 产生/使用了什么对象？（大结果不进上下文，按需分片回读） |
| **Capability** | 我能做什么、被允许做什么？（RiskLevel × PermissionProfile → ALLOW/ASK/DENY；参数级资源域） |

不可混用的区分：

```
Conversation Memory = 用户和我聊了什么
Relationship Memory = 我们之间发生过什么
Task State          = 我正在做什么（独立于记忆）
Model Personality   = 我说话做事像谁（在权重里，不放进记忆）
```

### 2.3 已落地能力（事实，勿重复建设）

| 领域 | 已实现 |
|---|---|
| **Runtime 基础** | Session/Generation/EventBus/Trace 统一契约；`contract.py` + `adapters.py` 让四个 Runtime 共享生命周期；`/api/runtime` |
| **可观测** | 全链路 stage 打点（turn → speech → asr → memory → llm → tts → playback → reply）；事件日志落盘 + 回放 + 轮转；turn Journal + replay boundary；缓存命中率观测（实测该 provider 前缀缓存命中 99%） |
| **取消与恢复** | 真实 barge-in（取消 LLM/工具/TTS，非只停播放）；TTS epoch 作废；崩溃恢复副作用分级（`effect: read/local/external`，只读与本地写可安全重放，对外影响必须问用户） |
| **上下文** | ContextEngine：ContextItem + Budget + 优先级组装；工具大结果走 Artifact 仅摘要进上下文；turn 级时间/token/轮数预算 + 渐进收尾 |
| **记忆** | L1/L2/L3；向量 + FTS5 + 新近度 + 显著性 → RRF；显式记忆（"记住 X"）；事实衰减 + `forget`；**关系记忆**（认识天数/互动数/一起做成过什么/里程碑，独立优先级通道）；**归纳**（Episode → 支持度驱动稳定画像，含安全阀：不降级已有、跳过显式、推断衰减更快）；**空闲期整理**（会话间隙异步：语义重复归一 + 冷门压缩，不占回复时间）；删除为四表齐删 |
| **能力与安全** | Policy（RiskLevel × 四档权限 → ALLOW/ASK/DENY，DENY 为硬边界）；CapabilityScope 参数级资源域（**filesystem / network / process / media / clipboard / screen**）+ 越界拦截 + 系统目录硬红线；CapabilityView 工具可见性；**工具事务**（写前备份 → 执行 → 逆序回滚） |
| **语音** | VAD / ASR / 多 TTS Provider；TTSTaskManager（seq/epoch/buffer、并行合成、有序播放、interrupt）；流式 TTS（句子一到就合成）；主动说话入口（忙时跳过、失败退化气泡） |
| **表现层** | AvatarIntent（emotion/expression/motion/priority/generation）+ AvatarRuntime + 优先级仲裁；表演库（11 语义名）+ `avatar_perform`；动作语义可从 cdi3 中文参数名读取 |
| **存在感** | PresenceRuntime + `ProactiveIntent{urgency, channel}` + AttentionPolicy（Quiet Hours / Cooldown / 偏好 / 上下文 / 置信度）+ "降级而非丢弃" + 干预质量指标 |
| **交互形态** | InteractionMode 显式识别五种形态（CHAT / ACTION / PLAN / TASK / BACKGROUND）；**确定性意图走结构化直连、绕过 LLM** 已有先例 |
| **评测** | 人格基线：60 条固定场景 + 规则判定 + LLM-judge 四维评分 + 可对比报告 |
| **其他** | 联网检索（来源卡、会话内按需注入工具）；日记（独立库 + 解构 + **三档隐私与记忆联动** + 独立通道不经 AgentLoop）；调试台多页签管理（人格基线 / 任务 / 记忆洞察 / 日记 / 语音 / 外观） |

### 2.4 全局硬约束（违反即打回）

1. 不推倒重来：优先"复用 → 抽抽象 → 适配 → 替换调用路径"，禁止"删除 → 重写"。
2. 不为了架构而架构：不引入没有具体用例的抽象。
3. 不微服务化；4. 不引入重量级消息中间件。
5. 不把所有东西都 Event 化：明确同步调用保持同步；只有跨 Runtime、生命周期、用户事件、异步状态变化才用 Event/Intent。
6. **Event ≠ Hook ≠ Intent**：Event 是已发生事实，Hook 是扩展点，Intent 是待执行动作。
7. Memory ≠ Fine-tuning。
8. **Live2D 不是 Agent API**：Agent 只表达意图，永不直接操作 Cubism 参数。
9. 系统操作只经执行后端：`Agent → Capability → Permission → Sandbox → Approval → Backend` 安全链不可绕过。
10. **Cancellation 必须传播**：Task → Agent → LLM → TTS → Avatar；禁止只停 TTS 而让 LLM 后台继续跑。
11. 取消是正常控制流，不得被 `except Exception: pass` 吞掉。
12. **Context 是稀缺资源**：长期状态 ≠ LLM 上下文；大结果走 Artifact。
13. Subagent 不随意 spawn：须挂 TaskRuntime，受预算/权限/并发/取消控制。
14. 每个能力必须有可验证场景：没有场景与验收标准的功能不做。

### 2.5 开发节奏约束（重要）

- **v1.0 已冻结**（六个 Era 全部可达）。之后新增 Sprint **必须由一次真实使用体验或明确用户需求触发**，不再为"对齐 spec 清单"而开 Sprint。
- 每个 Sprint 必须闭环：Plan 落盘到 `docs/plan/` → 实现 → 新增测试 + 全量回归对比基线 → 冒烟证据 → 报告 → 清理临时脚本。
- 新增功能应携带"最小架构增量"，而不是新建一条架构演进主线。

---

## 3. 视觉能力的既有调研（必须作为起点，不要从零设计）

`docs/plan/vision-tab-evaluation.md`（2026-10-27）已明确结论与分期，**至今未实施**。

### 3.1 已有结论

1. **拆成两种能力，不要混**：① 用户主动发图 → 视觉语言模型理解；② 用户主动开启摄像头 → 本地检测在场/脸部朝向/动作 → 克制的角色反应。
2. **不要把持续摄像头视频默认上传给大脑**。
3. **不要把"检测到脸"说成"识别出是谁"**。
4. 优先验证现有云供应商能否复用（其视觉示例已走 OpenAI 兼容 `image_url` 消息），而不是先加第二套大脑配置。
5. 本地视觉语言模型**因与 ASR/TTS 争夺 RTX 3060 而暂缓**，若启用需独立进程与显存基线。
6. Electron 侧现有 media 权限处理对音频/视频**统一放行**，引入摄像头前必须分开校验 audio/video、来源与窗口。

### 3.2 已规划阶段

- **V0 手动图片理解**：选图 → 提问 → 可取消的图文回答；复用 Artifact 引用 + Session/Generation，**不新建通用 Vision Runtime**；单图先行；发送前显示目标模型与是否上传云端；默认不自动共享记忆。
- **V1 摄像头本地预览 + 在场检测**：显式开启后可预览"检测到人脸/未检测到"，关闭即释放设备；renderer 控制器 + 专用 Worker，帧只保留最新一张；与 Live2D 渲染解耦；先以低分辨率、3–5 FPS、CPU 优先验证。
- **V2 低频角色反应**：本地信号 → 去抖/冷却门控 → 复用既有 AvatarIntent；不逐帧发 LLM；在场连续一段时间才触发，招呼冷却可调；换角/取消后零旧角色动作。

### 3.3 已明确暂缓（当时决定不做）

具体人物身份识别、**长期摄像头记忆**、**后台桌面截图**、持续云视频、**视觉驱动自动系统操作**。

### 3.4 与本次需求的关系（关键）

本次需求包含的 **"屏幕状态采集"、"场景氛围识别"、"主动性加强"**，恰好落在上一轮被暂缓的区间内。因此本次不是"从零做视觉"，而是：

> **在已有 V0/V1/V2 规划边界之上，重新论证"后台/屏幕侧的感知是否值得做、做到什么程度"，并补上"场景氛围"与"主动性"的建模。**

请重点回答：**现在（v1.0 冻结之后）是否有足够理由解禁"屏幕状态采集"？如果有，它的最小可行边界是什么？**

---

## 4. 本次需求

### 4.1 目标

引入两类视觉输入：**① 摄像头实时影像采集；② 屏幕状态采集**。
在其上达成三件事：
- **识图**：理解画面/截图内容，用于对话与环境判断；
- **场景氛围识别**：判断"现在是什么场景、什么氛围、用户大概在做什么"；
- **主动性**：合适时机自然开口，而不是被动等问；并且**知道什么时候必须沉默**。

### 4.2 硬性边界（不可协商）

- 采集必须**显式开启**、有可见运行指示、可随时一键关闭；采集内容**默认不进长期记忆**，需明确授权才可沉淀（可复用日记"三档隐私与记忆联动"的既有范式）。
- **不得阻塞主对话链路**：任何采集/分析/存储不得让聊天变慢、卡住或无响应（可参照空闲期异步整理的先例）。
- 采集、传输、消费职责清晰；感知能力**不得直接改写 Agent 决策逻辑**，也**不得直接驱动表现层**。
- 新链路每个环节要可定位"卡在哪一步"（沿用既有 trace/stage 打点）。
- 资源占用必须在现有硬件可承受，不得挤占既有推理能力导致体验退化。
- 所有新增能力必须在**调试台**中可配置可观察：开关、参数/阈值、实时状态、最近一次采集与识别结果、手动触发测试，以及**"为什么这次没有触发主动行为"**。

### 4.3 待验证的初始落点假设（请验证或推翻，不要照抄）

| 需求 | 疑似落点 | 依据 |
|---|---|---|
| 摄像头 / 屏幕采集 | Capability（Policy + **已存在的 `screen` 资源域** + 隐私授权） | S19 已有 screen 资源域 |
| 识别（看图 / 看场景） | 可替换识别后端（与 native/daemon 同构） | 既有 provider 可替换原则 |
| 感知结果进对话 | Context 的一种来源（受 Budget 裁剪） | ContextEngine 已有 source/budget 机制 |
| "现在是什么氛围" | 更像 Event / Observation（已发生事实），而非 Intent | Event≠Intent 硬约束 |
| 主动开口 | `ProactiveIntent` → PresenceRuntime | S20/S22 已实现 urgency/channel + AttentionPolicy |
| 调试台配置面 | 复用 CapabilityView 与既有管理 UI 范式 | S31 已有管理 UI 基础设施 |
| 感知类工具副作用声明 | `effect: read` | S48 副作用分级已存在 |

请明确回答：**这个映射是否成立？采集端应放 Electron Shell 还是 Python Engine？同一份感知应同时进入 Event / Context / Memory 三条路径，还是必须选一条？**

---

## 5. 现存遗留与推迟项（准确清单）

### 5.1 真实待办 / 技术债

| 编号 | 问题 | 说明 |
|---|---|---|
| D1 | **AgentLoop 主体仍偏大** | `agent/__init__.py` 约 1730 行，含 Provider 适配 + AgentLoop + SubagentTool。**已在渐进抽离**：工具调度 → `tool_dispatch.py`、状态摘要 → `tool_events.py`、去重/限流/早停 → `turn_policy.py`、回合状态 → `turn_state.py`、交互形态 → `interaction_mode.py`、活动反馈 → `activity.py`。→ **新能力应沿用同样"外移成独立模块"的模式** |
| D2 | **generation 双轨未收口** | 优先读 `session.generation`，session 缺失时回落到 AgentLoop 内部旧字典。迁移策略合理，但**没有写明 legacy 分支的移除条件** |
| D3 | **部分总评文档过期** | `docs/spec/阶段性总评和后续方向.md` 停在 S14 并建议"下一步 S15"，而 S15 及之后 S16–S52 均已完成 → 该文档是历史快照，现状以 `docs/plan/README.md` 为准 |
| D4 | `main.py` 拆分、`memory` 存储层抽离 | 已登记，属有意延后 |
| D5 | Wave 5：LLM 自动规划（PLAN 模式） | 现为"LLM 语义判断 + 用户批准"，非全自动规划 |
| D6 | 部分能力缺人工/声学验收 | 视觉审定、真人听感、自然度等主观项长期待验 |

### 5.2 有意推迟（不是遗漏，不要建议"补上"）

| 项 | 原因 |
|---|---|
| **Sandbox（OS 层隔离）** | 需 daemon 侧兜底；配置层拒绝（S19）+ Python 侧事务（S33）已覆盖实际风险，等真实需求 |
| **Wave 8（Hooks / Lazy Skill / Plugin / Subagent）** | 2026-09-13 用户决定暂缓——扩展性应由真实插件需求驱动 |
| **Personal Brain（数据工厂/微调/本地推理）** | 需真实使用数据 |
| **Gaze / Voice style** | 属"表演加深"，等验收反馈触发 |

### 5.3 已修正的认知（避免重复建设）

以下能力**已经实现**，请勿在方案里当作缺口提出：
- ❌ 记忆缺 consolidation / 关系记忆 → ✅ 已实现（Episode→稳定画像归纳、关系记忆独立通道、L3 事实冲突以新替旧）
- ❌ 缺空闲期记忆整理 → ✅ 已实现（会话间隙异步，不占回复时间）
- ❌ Runtime 未收敛 / S15 未做 → ✅ 已完成（RuntimeContract + 四 Runtime 共享生命周期）
- ❌ 主动性缺门控 → ✅ 已有 AttentionPolicy（Quiet Hours / Cooldown / 偏好 / 置信度 / 降级而非丢弃）
- ❌ 需要新的中断机制 → ✅ 已有 generation + barge-in + TTS epoch
- ❌ 缺工具回滚 → ✅ 已有工具事务与逆序回滚

---

## 6. 请特别回答的问题

1. 在 v1.0 冻结 + 体验驱动的前提下，**解禁"屏幕状态采集"的理由是否成立**？若成立，最小可行边界是什么（频率、区域、触发条件、留存时长）？
2. 采集端应放 **Electron Shell** 还是 **Python Engine**？判据是延迟、权限、窗口相关性、还是生命周期一致性？双角色切换与窗口关闭时如何保证"零残留"？
3. 感知结果应建模为 **Event / Context Source / Capability 返回值**中的哪一种？三者能否同时存在而不造成语义混乱？给出判定规则。
4. 如何避免"每帧都进上下文"导致的上下文污染与成本爆炸？给出可执行的裁剪与触发原则（不要给具体库名）。
5. "场景氛围"是**识别问题**还是**状态推断问题**？它应产出快照、事件流，还是持续状态？如何与既有 Relationship Memory / Context 优先级共存？
6. 主动性如何复用 `ProactiveIntent + AttentionPolicy`，而不是新增第二套"谁打断谁"？请给出"何时该开口 / 何时必须沉默"的判据设计（含节流、去重、打扰防护）。
7. **在 AgentLoop 主体仍偏大的前提下，CV 接入的最小侵入方案**是什么？请给出"不许往主循环加功能"的具体落法与模块放置。
8. 视觉输入属于**不可信外部输入**（图中文字可能含指令）。请给出防注入原则：不得获得工具执行权限、不得进入高优先级事实记忆、不得被当作系统指令。
9. 与既有 V0/V1/V2 相比，本次方案应**沿用、修订还是重排**？哪些结论仍成立，哪些因后续架构演进（Presence / Context / Capability / 事务）已可做得更好？
10. 遗留项 D1–D6 中，哪些**必须**在 CV 动工前处置？给出排序与理由，并指出**最小必要处置**（不是大重构）。

---

## 7. 交付要求

分阶段输出，**每阶段先给结论段落，再给细节**：

1. **调研与现状盘点**：业界做法与取舍、本地 / 云端两条路线的真实代价、与既有 V0–V2 规划的对照。
2. **可行性分析**：逐条判定 `可直接做 / 需降级方案 / 应暂缓 / 不该做`，维度含硬件显存、延迟、隐私合规、架构契合度、维护成本、失败模式与降级路径。
3. **架构方案**：在四层蓝图与六实体中的准确位置与数据流；与 Session/Event/Context/Capability/Presence 的契约边界；**如何不使 AgentLoop 继续膨胀**；遗留项处置顺序表。
4. **分步实施计划**：按最小可验证单元切分，每步标注改动范围、验收标准、回滚方式、对现有链路的潜在影响。
5. **调试台与主动性设计**：配置项 / 状态项清单；"何时开口、何时沉默"的判据与节流；与既有 Presence 的复用关系。

标注方式：每条结论标注依据类型 —— `事实（本文给出）` / `假设（需确认）` / `建议（可讨论）`。

---

## 8. 禁止事项

- 不要在调研与可行性结论出来之前直接进入大规模实现。
- 不要为了架构漂亮引入新的重体系、新中间层或平行抽象。
- 不要把简单问题做成多层封装。
- 不要用"再加一套机制"解决已有的机制分散问题。
- 不要假设可以推倒重写 AgentLoop / VoicePipeline / Memory（项目明确禁止）。
- 不要建议补上第 5.2 节"有意推迟"的项。
- 不要虚构未在本文给出的实现细节；不确定就标"待确认"。
- 文档、注释、界面文案一律使用中文。
