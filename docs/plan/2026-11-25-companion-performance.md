# 日常陪伴与情绪演出统一增量（2026-11-25）

## 五要素与本轮边界

- Goal：日常微动态、回复情绪表达与余波共用现有Live2D管线，尊重素材与取消，不增加LLM/TTS前置工作。
- Scenario：确认句到达即进入回复姿态；Hotaru已映射的情绪动作按正式回复预算完整播放，话音/动作正常结束后积极表情缓慢退潮；空闲间隙眼神轻微游离，鼠标、素材动作与单击优先；取消/换角不留旧余波。
- Architecture Increment：纯时间规则、场景素材决策与expression合成权重适配，挂入原模型实例/渲染循环、IntentLease及presentReplyFeedback。不新增总Runtime或后台随机说话线程。
- Tests：纯规则+生产函数场景回归、类型/构建、两套真实模型无麦克风受控演出、参数边界和取消/换角/热更新。
- DoD：动作选择/跳过原因可见；微反应上限与正式回复分开；无素材不猜测；不截取未经审核动作段；高优先级/取消/换角清理；结果区分自动图/参数验证与主观自然度。

## 分阶段统一方案

1. 本轮实施：积极情绪余波、非争抢式微游离/轻呼吸节奏、正式回复素材预算与动作诊断。调试台按角色热更新。Hiyori不补猜测nod；Hotaru短nod约2.1s仍受原2.0s微反应默认限制，正式回复采用独立预算。完整动作原速播放，真实完成事件收尾，可由用户输入/单击抢占。
2. 主动搭话接线：复用已有PresenceRuntime/AttentionPolicy和现有AgentLoop输出队列，先清理legacy proactive:greet旁路；候选经空闲/冷却/播放归属/交互忙碌/角色身份检查，不积压到下一角色。优先仅低打扰气泡，明确授权的语音才进入原TTS与取消链；不开摄像头、不新建后台LLM轮询。此阶段先审计，不在首轮表演增量里贸然开自动语音。
3. 身体/捏脸：先盘点真实Core参数、drawable及HitAreas，显式区域能力档案与开关；pointer单击阈值、局部拖拽、窗口拖动须共用手势仲裁。Hiyori ParamCheek只可作为既有红晕参数，不充当网格位移；Hotaru model3无HitAreas，不能据头部矩形假装精准脸颊命中。无可靠局部形变能力时只提供经审核的反应动作，保留真正网格方案，不篡改moc或直接拉扯整张贴图。

参考材料仅借鉴语义与素材分离、纯时序规则、实际播放锚点；不复制AGPL代码，不套用Spine网格/采样率假设。当前参考读取自 D:/Project/Yuii/eidolon-sc-架构解析.md 与 D:/Project/Yuii/表演与语音管线-实现参考.md。

## 素材盘点初值

真实inspectPetModel：Hiyori仅确认idle/sing动作语义，无nod/celebrate/thinking等映射；表情有happy/sad/angry/surprised/shy/playful/think。Hotaru正面celebrate Motion#22约2.967s、thinking Motion#40约2.333s、surprise Motion#61约2.033s、nod Motion#34约2.1s。Hotaru model3无HitAreas，Hiyori仅Body，不视为已有独立脸颊手势区域。

## 实施与验收记录

本轮首批已落地；统一执行目标见 [Engineering Goal](../goal/2026-11-companion-performance-goal.md)。主动语音/网格捏脸仍按后续阶段推进，没有将其写成已交付。

### 已实施与接线

1. `avatar/companionDynamics.ts`：模型实例内EmotionAfterglow、CompanionGlance、局部呼吸节奏与expression权重适配。积极/害羞等正常结束后权重平滑降至0；新表达、聆听、取消、角色卸载和高优先级接管清除旧余波，不在缺失判定时主动切中性。时长热更新保留当前权重进度；关闭再开启不复活旧状态。权重归零后先撤旧SDK expression队列再恢复基线，避免SDK再次fadeOut使旧脸闪回；已有持续非中性基线时保留其所有权，不先淡没再闪回。
2. 权重放在现有expression manager合成位置，混合原始参数与expression输出；眨眼仍先于表情，嘴型仍最后由实际WebAudio音量写入。仅余波期使用一个复用Float32Array，不另造脸部顶点或跨角色动画缓存。等待/失败未伪造成实际speaking。
3. 微游离只在没有SDK动作、没有鼠标接管、没有高优先级占用的空闲/实际说话间隙写眼球目标；不增加另一条头/身体摆动轨道。呼吸仅约±5.5%的SDK局部时间变化，不修改物理、口型、音频或全局渲染时钟；预览/关闭保留原dt。
4. `performanceDecision.ts`：listening/speech/agent/reply分场景预算；正式回复独立10s上限，素材不剪片、不加速，每轮最多一段完整情绪动作。表情更新不再使正在播放动作的请求身份/租约/完成回执失效。SDK动作启动后重新应用同源表情，避免SDK startMotion重置表情把开心脸抹掉。
5. 修复SDK resetExpression的重复表情早退：reset后同步currentExpression到默认表达；否则第二次同名表情可能不再真正启动。此适配只在实例内安装/卸载，不修改node_modules。
6. 调试台「外观 → 互动节奏 → 陪伴与情绪演出」增加正式回复动作、独立上限、情绪余波/时长、眼神游离/幅度、呼吸变化与最近动作决策。按角色保存，沿用两套主题CSS变量。缺槽位、未知时长、超场景预算、冷却、鼠标/高优先级占用、SDK未启动等原因可见；启动与SDK完成也留痕。
7. 主动保护：`main.py::_greet_push`不再直接broadcast legacy问候，而是向现有PresenceRuntime提交LOW/BUBBLE候选，复用冷却/静默策略。前端两种主动气泡入口都检查当前presence/录音/换角/回复/动作占用；忙碌时抑制且不排队，用户开口或发新消息立即收起主动气泡。没有开启新的自动语音，也没有新增后台LLM轮询。完整主动候选身份、开放式个性化内容与语音交付仍属P2后续。

### 自动化与真实模型结果

- `companion_dynamics_test.cjs`：连续/单调余波、重复/取消/热调整；眼神有界渐变、让位；呼吸时钟隔离；表情混合与嘴型不被无关改写；短nod拒绝/正式预算允许；无槽位不猜；SDK重复同表情恢复；主动准入保护通过。
- 生产诊断：`avatar_expression_baseline_test.cjs`、`reply_feedback_test.cjs`、`avatar_listening_reaction_test.cjs`、`avatar_sentence_app_test.cjs`、`avatar_sentence_expression_test.cjs`、`gaze-handoff-test.cjs`、`avatar_tts_waiting_test.cjs`、`voice_stream_schedule_test.cjs`通过；旧completeAppearance测试桩随新增余波依赖更新，未删除原断言。
- 后端：`pytest tests/test_companion_proactive.py tests/test_presence.py -q` 24项通过，包含真实AttentionPolicy冷却、气泡通道、未装配不回退旁路及取消传播。不是全仓pytest。
- `pnpm typecheck`、`pnpm build`通过；本轮没有安装依赖或复制AGPL代码。

实际非预览桌宠模型、每角色重复2轮（[报告](companion-live/report.json)）：

| 项目 | Hiyori | Hotaru |
|---|---|---|
| 真实Core参数数/Drawable数 | 70 / 见capabilities原始数据 | 189 / 见capabilities原始数据 |
| 开心完整动作 | celebrate缺槽，明确记录slot-missing，保留表情/程序化姿态 | Motion#22，Meta 2967ms；两次SDK开始→完成约2977/2974ms |
| 正常结束余波 | 权重约1→0.88→0，两次均生效 | 完整动作结束后约1→0.90→0，两次均生效 |
| 取消/高优先级抢占 | 无旧余波/旧动作复活，低优先级被拒 | 同左 |
| 反馈入口本地同步耗时 | 2.5 / 0.5ms | 2.8 / 0.6ms |

上述毫秒仅本地反馈函数同步耗时，不含首次素材异步加载、LLM、翻译、Fish、音频设备，不能当首音延迟。帧采样与截图证明确实绘制和重复触发，不等同人类自然度认可或P95改善。无麦克风、无物理鼠标操作、未改点击池。

[调试台热更新实机](companion-live/settings.json)：通过真实控件关闭正式动作、幅度调0；宠物读回即时一致。余波中关闭即清除，再开不复活，原值恢复；Hiyori对应偏好未被Hotaru修改。

[普通聊天真实全链路](companion-live/real-reply.json)：正常chat:user进入原AgentLoop，实际中文确认句触发Hotaru SDK动作，实际Fish HTTP/WebAudio输出结束后观察到余波。原始计时[JSON](2026-11-25-companion-real-reply.json)图时钟首响约3.388s，仍包含独立翻译与Fish等待，没有以动作代替音频。这条是Hotaru真实云端链路；Hiyori本轮是实际模型/本地事件测试，不声称双角色云端或麦克风全测。

[主动气泡实机保护](companion-live/proactive.json)：空闲准入；模拟用户开始输入立即让位；thinking及高优先级动作期间拒绝主动覆盖；未打开麦克风或自动语音。候选生成与语音取消的完整P2尚未验收。

首次实机脚本抓到了角色切换就绪竞态：App旧modelReady早于新模型/清单真正可用，导致model-not-ready拒绝，并非动作无故失败。诊断现同时等待角色路径、真实模型与清单就绪后才试演；该拒绝原因未藏起。首次切换还触发现有角色服务保存规范化，首轮字节指纹不同，缺少前像不将其描述成全轮字节不变；复验双角色卡前后逐字节一致。没有主动调整角色音色/人设/语义映射或nod上限。

### 截图与模型约束

![Hotaru开心动作](companion-live/hotaru-happy-1.png)
![Hotaru余波](companion-live/hotaru-afterglow-1.png)
![Hiyori余波](companion-live/hiyori-afterglow-1.png)

截图来自实际桌宠canvas头像裁剪，不是生成图或预览替身。Native绘制前参数证明嘴型在无音频的本地演出测试中保持0，SDK表情与原眨眼继续运行。Hiyori现有happy表达对ParamCheek加0.45，只能说明已有表情效果，不能据此声称脸颊拉伸。两角色真实参数范围与数量保存在报告capabilities；未修改drawable顶点、moc或模型资源。

### 剩余边界、回退与收尾

- Hiyori没有确认的庆祝/nod等动作槽，正式情绪素材不会猜测替代；目前仍以已有程序化回复姿态和表情为主，需要后续人工审定资源/映射才能丰富完整素材演出。
- 情绪来源仍是有限、保守的中日规则；本轮补了太棒了/真为你高兴/おめでとう等常用明确正向表达，仍不能理解任意反讽、嘴硬、长文情绪转折。没有给首响增加分类LLM。
- 正式动作可由单击/新输入抢占；正常话音结束允许当前完整动作自然收尾，随后才退潮。微反应仍保留原短时长规则。设置可分别关闭，停用正式动作/余波不替换底层Runtime。
- 主动保护已实施，完整P2个性化搭话/语音身份与P3真实局部捏脸仍待后续；没有假装Hiyori红晕或整窗拖动就是捏脸。
- 全过程未插入人工测试；用户主观观感/麦克风连续说话仍未验收。后续可用“今天最难的任务终于完成了，替我开心一下吧”“这事有点复杂，先认真想一想”观察回复姿态与素材命中；若模型没有给出明确情绪用语，允许只保留姿态，不保证每句都有素材动作。单击和改口应立即抢占；普通窗口拖动继续沿用原路径。
- 引擎与桌宠已加载最新增量，最终Hotaru/idle/麦克风关闭/播放队列空，见[最终状态](companion-live/final-state.json)。没有改捕获保护、背景或物理鼠标。
- 全部仍未提交，保留前轮未提交首响/表演修改。当前新增文件与修改详见[工作区清单](companion-live/workspace.txt)；不加入本地角色卡、凭证、data。
