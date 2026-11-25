# 首响关键路径收敛与实测归因（2026-11-25）

## Goal / Scenario / Architecture Increment

- Goal：缩短「必要上下文 → 首个可说单元 → TTS首音块 → 实际播放」，文字与表演不等整条回答或TTS；保留真实失败。
- Scenario：Hotaru中文展示、日语朗读、Fish HTTP；普通文字入口真实LLM/真实TTS/实际Electron WebAudio输出。语音入口用生产VoicePipeline自动集成测试，不采麦、不要求人工验收。
- Architecture Increment：沿用AgentLoop、ContextEngine、Session/Generation、ReplyStream、VoicePipeline与Avatar；增加确认句呈现事件、首轮预算/复用、受控同轮句对出口和归因字段。不新增总Runtime，不变更执行权限。
- Tests / DoD：见末节。首句呈现、原工具执行协议、取消与身份隔离必须成立；**不以单测或少量成功样本认定端到端P95或云端供给波动已解决**。

## 一、先统一确认句呈现

`main.py::_agent_reply`普通分句确认后，经同一`deliver_sentence`先发`chat:sentence`显示并驱动既有回复反馈，再送ReplyStream合成；语音`VoicePipeline.on_sentence`对应先发`llm:sentence`、再入句子通道。两条入口都复用AgentLoop的确认句来源。App累计显示确认句，最终整条回复替换累计内容，不反复覆盖前句。

工具文本撤回发`chat:reset`/`llm:reset`，取消并等待旧合成任务、清通道、清播放与表演，再建当前通道。继续使用现有请求ID、Session、Generation、PlaybackAdmission与解码epoch，不把已取消句子恢复入队。已经实际听到的内容不能逆转，撤回只能停止后续播放并清理界面。

实测：原始基线仅完整`chat:assistant`，首屏分别1.583/1.003s；步骤1已出现确认句，分别5.377/3.232s，完整回复5.619/3.630s。**步骤1本身不保证更快首响**：首轮检索曾等待4.378s，另轮LLM首token等待2.755s，慢样本完整保留。

## 二、缩减LLM请求前工作

- 首轮只组装一次ContextEngine消息；首次LLM直接使用该快照，工具续轮才按最新结果重建。生产路径与计数测试覆盖。
- 本地保守场景判定：确切寒暄跳过检索；普通请求最多等待350ms、top_k=2；明确回忆请求最多1.2s、top_k=3。不确定的任务保留完整工具表，检索超时只放弃本轮注入，不延后把旧代结果写入本轮。
- 低预算暴露并修复Embedder并发读Pipe竞态：同一连接串行交换；已发送响应即便调用者取消也消费完；尚未发送的取消请求撤队，避免旧响应串给新请求。内部通信仍有原10/60s上界；不吞调用方取消。
- 确认的闲聊用1个`request_capabilities`入口替代完整表；需要真实操作可在同一AgentLoop展开**权限过滤后的**完整表，再走原dispatcher/审批。展开自身不算执行成功。禁用工具与预路由仍受原边界约束。误路由可能多一次LLM轮，不确定时不精简。
- 实际输入审计：完整表23工具、13,755字节，工具分项**估算**3,827 tokens；轻量入口271字节、估算74 tokens。供应商返回的**实际总输入**约4,753–4,800降至1,351–1,400 tokens；两者不可混为分项精确token数。最后配对直出约1,560–1,647 tokens，协议自身也有成本。没有安装新tokenizer或把中文字符估算包装为真实token计数。

## 三、同轮中日句对：已接通，限定默认范围

在**原AgentLoop**内用`{"sentences":[{"ja":"…","zh":"…"}]}`流式出口；每个完整句对校验后立刻交付，不等数组闭合。内部中文历史/记忆、工具参数/结果仍为中文。`OutputSentence`携带同次生成的朗读文本，文字与语音的既有消费端直接使用日语，跳过独立翻译。安全闸若改写中文正文则不沿用旧译文。

时序仍以实际WebAudio排期驱动句首口型/段级表情；确认文字可先驱动原有回复反馈。这是两个不同锚点。Fish持续WS不伪造句界、不把共享stream_id当句号。

失败与修正：

1. 初版/提示词修正/合并system后的每组3次实测均保留了格式失败；普通文本、未闭合结构、附加字段与控制标签不得流入UI/TTS。错误撤回并明确提示，不自动重发已播内容。
2. 增量JSON外壳+JSON输出约束后发现当前端点还会漏出**精确的末尾三反引号**。只对已闭合、逐句验证完的外壳归一这一个终止标记，并记录`bilingual_wrapper_normalized`；任意额外正文仍失败。这是兼容处理，不是供应商严格格式保证。
3. 真实工具对照：原协议能调用只读工具桩；把句对格式直接加到完整工具决策轮时曾不调用工具就转述，另次格式失败。证据保留`2026-11-25-agent-bilingual-tool-conflict.json`。**未采用全场景强制双语**。
4. 最终范围：轻量闲聊、没有工具的轮次、确定ACTION收尾使用同轮句对；完整工具决策轮保持原提示/原生tool_call协议。复杂多步工具回答可能仍走原中文+独立翻译；工具轮零文字的确定收尾可再在同一AgentLoop转句对。真实LLM+原dispatcher+只读工具桩已恢复执行（参数`今天很开心`），重复尝试由原去重挡住，最后中日收尾成功、历史无传输JSON。不是实际系统操作验收。

部署：代码通用默认`direct_bilingual=False`；**本机Hotaru开启该受限模式**，Hiyori未修改。调试台语言设置可调整，字段说明明确其范围。异常显式提示，不静默换模型、音色、语言或重播。

语义样例：`うん、ゆっくり休んでね。` ↔ `嗯，好好休息吧。`，`隣で静かに一緒にいるから。` ↔ `我会安静地陪在你身边。`。对当前受控短句语义对应作了文本核对；不能推导任意长文、专名、数字、否定或工具结果均无翻译错误。双语生成本身增加输出token和首个中文显示等待，需要持续衡量。

协议用法参考[阿里云结构化输出官方说明](https://www.alibabacloud.com/help/en/model-studio/qwen-structured-output)。文档支持与当前配置端点实测分开，不由官方说明推定本端点严格遵守。

## 四、固定输入TTS与最终端到端归因

最终同一引擎、相同提示，关闭同轮句对2次，再开启2次；两边都已有确认句/预算/轻量工具表。配置切换经角色revision校验，最后恢复开启。非随机顺序，历史、生成措辞、模型前缀缓存、连接热度和外部服务波动不能完全控制，**不是统计显著A/B或P95保证**。

单位秒；首token等待相对LLM请求，Fish原始首包相对HTTP计时，其余标明累计或独立耗时，不能直接把全表相加。

| 路径/样本 | LLM前准备 | 首token等待 | 首确认单元累计 | 独立翻译 | Fish原始首包 | 图时钟累计 |
|---|---:|---:|---:|---:|---:|---:|
| 独立翻译 #1 | 0.060 | 0.784 | 1.157 | 1.167 | 0.741 | 3.368 |
| 独立翻译 #2 | 0.039 | 0.726 | 1.009 | 1.804 | 0.620 | 3.685 |
| 同轮句对 #1 | 0.046 | 0.729 | 1.689 | 0.000 | 0.439 | 2.416 |
| 同轮句对 #2 | 0.367 | 1.197 | 2.557 | 0.000 | 0.345 | 3.128 |

结论：最后这组独立翻译增加1.167/1.804s网络等待，直出无此请求；总图时钟观察3.368/3.685s对2.416/3.129s。但直出首个确认单元1.689/2.557s，**比对应独立翻译组中文首句1.157/1.009s更晚**，原因包括生成两种文本、LLM波动与第二轮检索触顶350ms。优化首音与优化文字首字是不同取舍。本轮原始热基线曾达到1.175s，不能称最后每次都比历史最快样本快。

`2026-11-25-fixed-japanese-tts.json`：8组、9个实际合成请求（split含两句），固定日语，25s/组上界、不重试、不播放、不采麦。

- HTTP首次短句：原始首包1.197s，provider首可播1.278s，外层首可播1.782s；后两次同文连接复用首可播0.416/0.421s，原始首包0.335/0.383s。
- HTTP同一长文两次：首可播0.581/0.433s，最大块间隔0.995/0.963s；两句分开供给首可播0.437s。
- WS同一短句两次新连接：首可播0.994/0.931s；原始首包0.914/0.931s，其中建连约0.476/0.491s。样本不支持武断切换WS更快。
- 本轮8组均成功，音频秒/墙钟秒约1.19–3.67、最大块间隔0.56–0.995s，**仅证明这些样本供给快于实时**。此前39s/11s音频、67s/19s与断连/单句失败记录仍有效，未被覆盖或过滤。
- 首次外层计时的额外约0.50s不能算给Fish。追加新进程3次同文采样增加key/preparation字段：首次安全存储读取532ms，后两次约0.5ms；真实引擎对照中约0.6–7ms。说明一部分冷启动是本地安全存储初始化，不能将独立脚本冷请求等同已启动引擎，也没有新增跨角色凭证缓存。

测量口径纠正：早期renderer采样器会让后句首包覆盖首句首包，旧文件仍保留，**本报告不把这些旧字段用于首句TTFB归因**；最终matched文件已只记录第一份TTFB。终止帧补最终trace/usage，避免首音先于LLM完成时漏用量；中间agent_reset终止不算整轮朗读完成。图时钟推进表示实际AudioContext越过排期点，未接外部声卡/扬声器采音，不能称物理声学首音。

## 验证、遗留风险与工作区

- 后端相关整组：172项通过；最后Pipe候选撤队/句对保护17项复验通过（含1个新增取消排队用例），Fish计时相关32项通过。不是全仓pytest结果，重叠计数不相加。
- 前端：`pnpm typecheck`、`pnpm build`通过；`avatar_expression_baseline_test.cjs`、`avatar_tts_waiting_test.cjs`、`voice_stream_schedule_test.cjs`、`reply_feedback_test.cjs`、`avatar_sentence_app_test.cjs`均通过。
- 真实输出打断两次：停止后的新source启动0、取消回执约14/48ms、队列/排期/解码等待全0；实际旧帧重投启动0。属于自动实际图验证，不是麦克风/耳听打断结论。
- 保持Hotaru、idle、mic关闭、busy=false、控制连接就绪、Fish HTTP、输出队列清空；见最终状态JSON。未移动物理鼠标、未改点击池、未改Hiyori、未进行G1重构。
- 尚未验收真实麦克风/连续说话/主观自然度；本轮不插入人工验证。复杂工具轮翻译仍可能在关键路径；稀少的外部格式错误和长文语义一致性仍有限制。
- 受控CLI在提前关闭第三方HTTP流时出现过`httpcore2`异步生成器清理警告，原协议样本中也出现；未改第三方包或把它算作成功消失。需要另行最小复现依赖兼容性，当前生产取消与旧帧隔离回归通过。
- 全部仍未提交；没有回退已有表演/注视/播放修复。当前完整工作区文件清单见`2026-11-25-critical-workspace.txt`。建议先审核同一输出契约相关后端/前端/测试，再将证据文档与诊断脚本成组保存；不要把角色配置、凭证或data加入Git。

本轮主要新增/修改：`agent/first_response.py`、`agent/bilingual_output.py`、AgentLoop首轮/出口、`audio/output.py`的OutputSentence与旁路翻译、VoicePipeline确认句/撤回、main文字桥、Embedder取消边界、Fish计时、trace/protocol、App确认句累积。新增测试`test_first_response_budget.py`、`test_agent_bilingual_output.py`、`test_confirmed_presentation.py`，补`test_reply_generation.py`；真实诊断`agent_bilingual_live.py`、`first_response_tts_matrix.py`与renderer计时修正。其他表演和诊断改动包含此前未提交工作，不能全部归本轮。

## 原始证据与复跑

- 原始/步骤1/步骤2：`2026-11-25-critical-path-before.json`、`step1.json`、`step2.json`、`step2-compact.json`（后几项同名前缀）。
- 格式失败保留：`critical-path-step3.json`、`step3-revised.json`、`step3-system-merged.json`、`step3-json-mode.json`；修正后3次`step3-final.json`（均以`2026-11-25-critical-path-`开头，原始命名以目录文件为准）。
- 最后精确首包对照：`2026-11-25-critical-matched-legacy.json` / `2026-11-25-critical-matched-direct.json`；归因汇总`2026-11-25-critical-attribution.json`。
- 原工具/保护后工具：`2026-11-25-agent-baseline-live.json` / `2026-11-25-agent-bilingual-live.json`；故障工具样本单独保留`2026-11-25-agent-bilingual-tool-conflict.json`。
- 固定TTS：`2026-11-25-fixed-japanese-tts.json` / `2026-11-25-fixed-japanese-tts-key-timing.json`；自动打断`2026-11-25-critical-cancel-final.json`；运行收尾`2026-11-25-critical-final-state.json`。

```powershell
# 根目录加载本机环境，避免凭证输出
. .\config\env.ps1
# 真实LLM+只读工具桩，无系统操作
& .env-local/engine-venv2/Scripts/python.exe scripts/diag/agent_bilingual_live.py
# 固定文本真实TTS，8组上界，不播放；失败不重试
& .env-local/engine-venv2/Scripts/python.exe scripts/diag/first_response_tts_matrix.py
# 实际桌面输出，有声音，不采麦
& .env-local/engine-venv2/Scripts/python.exe scripts/diag/runtime_renderer_live.py --samples 2 --expected-role hotaru --output new-observation.json
```
