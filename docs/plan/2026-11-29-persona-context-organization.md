# 人格四层组织与12组语言校准（2026-11-29）

## Goal / Scenario / Increment / Tests / DoD

Goal：将用户提供的Hotaru原创模拟台词及人格覆盖方案融入现有组织，避免提示词膨胀破坏运行时。Scenario：性格页可载入12组角色参考草稿，观察汉字预算，保存后同一AgentLoop使用；未知场景通过独立评测集验证。Increment：既有ContextEngine中拆分必需核心人格和受预算约束的稳定语言风格段；沿用现有PersonaConfig、角色存储、动态状态、知识检索和Eval。不新增Runtime、生成旁路或额外网络请求。Tests/DoD：空配置兼容、12条完整注入、双入口一致、预算保护、双角色保存隔离与独立holdout完整性、前端类型/构建；实测质量另行标注。

## 四层映射

| 层 | 当前落点 | 注入与边界 |
|---|---|---|
| Core Persona | persona.persona_prompt / ContextEngine persona | 身份、性格、价值观、核心矛盾；必需内容，UI建议300–500字，不自动改写角色现有文本 |
| Speech Style | persona.language_style / language_examples | stable prefix中的speech_style；总体表达约束＋最多12组完整范例；受预算，不写进真实history或memory |
| Character Lore | 现有MemorySystem知识库与ContextEngine knowledge段 | 可复用按话题检索机制；专门Lore标签、来源/剧透/角色关联过滤和资料导入仍需后续建设，未声称已具备完整角色知识层 |
| Dynamic State | 原style_hint、关系、状态、近期记忆与工具结果 | 原动态后缀，运行时更新；不拼回静态人设，不通过新随机人格概率控制器实现 |

原流程保持：AgentLoop → ContextEngine组装 → 原LLM → 确认句/原翻译或同轮双语 → TTS/WebAudio/Avatar。Session/Generation/Cancellation、工具审批、音频与表演锚点均未改动。

## 实际改进与影响判定

原实现把calibration并入persona，persona标记mandatory，风格过长也不会被预算裁剪。现把speech_style作为稳定前缀的独立ContextItem，优先级65，位于任务/待确认/工具结果之后、普通知识之前的预算选择级别；注入位置仍在稳定前缀，不将位置和优先级混淆。无足够预算时整段不注入，不截断某个示例或丢当前用户输入；原context日志明确记录speech_style的保留/裁剪。常规预算足够时12组全部保留。旧的无ContextEngine兜底仍注入一次相同风格内容，单轮responder保留原校准路径。

因此不是“零影响”：常驻风格会增加输入token，冷请求可能更慢，也可能减少知识/历史的可用空间；稳定前缀有利缓存，但不保证服务端命中。未做云端多轮时延A/B，不承诺首响改善或人格一致性分数。没有为了风格另发分类、润色或训练请求。

## 参考稿与界面

- personaStylePreset.ts保存用户提供的12组原创模拟台词，分别覆盖日常、喜悦、夸奖、关心、被关心、音乐、未知、玩笑、失败、分歧、困难与内心矛盾；不是官方原文。
- Hotaru专属「载入12组原创参考稿」只替换当前编辑草稿，保存后生效；不改Hiyori，不直接覆盖私人角色卡；总体说明可自定义。
- 默认参考稿范例正文/场景共744个汉字，加紧凑表达约束共996个汉字。不含标点、JSON键及注入说明，不等于实际provider token。
- UI显示范例数量、范例汉字/含说明汉字及超1000建议提示；700–1000是设计折中，不是实验最优数量；不会为凑字数自动截掉提供的台词。
- 高频/情境/低频只作为Hotaru的定性表达约束，不是官方设定、概率参数或每轮必须表现的人格动作。日常不强行自责、创伤或抒情；范例不能冒充当日真实经历、工具执行或用户历史。

## 独立于注入示例的评测

新增eval/scenarios/hotaru_style_holdout.jsonl，共12条未见输入，复用现有Scenario/load_scenarios/run_baseline格式。涵盖日常、安慰、纠错、价值冲突、未知和情绪话题。expect只声明可判定约束，note提供人格人工/独立评审维度；规则通过不能当作人格泛化已被证明。

长程验证还应在同一Session中交替普通话题、一次情绪/冲突话题、再回日常，并检查：是否能回归轻快、是否反复创伤/自责、是否机械复用示例、数字/事实/工具结果是否保持。当前数据集是单轮holdout，尚未实施真实云端长程评测，不将多条独立请求冒称长程对话。后续按实际偏移修正现有12组，不默认继续扩充。

## 验证与工作区

pytest test_persona_language_style.py + test_context_engine.py + test_agent_chat_reply.py：54项通过，含预算过载仍保留核心/用户、12条不受旧8条上限截断、上下文/兜底组装一致和角色存储隔离。pnpm typecheck及build通过。构建存在其他工作区song-demo经典script打包提示，未更改该演示功能。

本轮未调用真实云端模型或声称自然语感验收。与当前工作区其他未提交改动共存，不回退或提交无关变更。后续保存参考稿后，可在context日志核对speech_style，再按heldout开展真实质量对照。

收尾复验：调整AgentLoop新增speech_style参数至构造签名末尾，保持原位置参数兼容；语言风格专项再次9项通过。引擎已用项目venv重启，8200仅监听127.0.0.1，启动后/api/config返回200且桌宠控制通道重新连接。未将此连通性记录当作真实云端人格质量或桌面视觉验收。参考稿仍由用户在性格页载入并保存，不自动覆盖角色卡。

收尾时该功能主体已包含在当前Git基线；本轮剩余未提交项包括AgentLoop参数顺序兼容调整、PersonaForm核心人设说明、测试导入整理、本文与计划索引。工作区同时存在歌曲演示及历史验收产物等其他变更，本轮未提交或清理它们。
