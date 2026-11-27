# 检索真实界面与语义决策增量

2026-11-27。延续已有未提交修改，未commit/push。

## 目标与实施

Goal/Scenario：用户实际看到搜索反馈；除明确实体模板外，也支持求证、出处、维护状态、官方材料及上下文追问。Architecture Increment：复用既有agent.activity、独立sources窗口、AgentLoop与StateNotes，不新增Runtime或分类模型。DoD：真实窗口截图、受控/真实检索对照与回归通过。

上一轮WS消息成功不等于UI验收。检查发现：主宠物窗口状态行会随hover淡出，回复到达即清理；运行的Electron使用已加载out构建，构建不自动更新当前进程。因此重载壳层并通过本机CDP验证实际窗口，而非继续用独立WS代替界面。

- App.vue：检索状态也投递至独立sources窗口；搜索中无结果也可显示，终态按原source停留偏好处理。
- shared/detachedUi.ts、DetachedApp.vue：透传note，真实独立窗口以role=status显示反馈；来源到达后保留完成/尚需核实文案。主宠物淡出不影响此窗口。
- first_response.py、agent/__init__.py：增加目的导向决策提示，覆盖真伪、出处、维护/可用性、选购比较等；明确证据需求的首轮只开放只读web_search并要求工具调用，由模型组织查询词。未匹配场景仍使用模型auto，保留隐私/禁止联网/权限边界。
- StateNotes只保存最近一次搜索词和时间，180秒内可补全“那她们成员呢/真的吗/出处呢”等短追问；新会话隔离、现有会话清理会移除，最多一条128字符主题。过期/明确新主题不自动拼接；仍不能保证所有省略指代正确。

## 外部依据与个性化取舍

[OpenAI Agents SDK](https://openai.github.io/openai-agents-python/agents/)明确区分auto与required：仅暴露工具不保证会调用，required场景应限定只读工具。本项目只在证据需求明确的决策轮采用，避免强制系统写操作；普通闲聊不强制。

[Deep Agents research示例](https://github.com/langchain-ai/deepagents/blob/main/examples/deep_research/README.md)将研究提示、证据缺口、搜索限制和停止条件明确化。这里采用目的/证据提示与已有有限预算，不照搬子Agent、长研究流程、全文抓取或无限扩搜，以维护桌宠延迟与内存边界。

## 验证

实际通过现有Electron的relayChat正式入口发送公开实体请求，检查sources窗口DOM并截图：

- `2026-11-27-search-visible.png`：实际三条来源窗口。
- `2026-11-27-search-visible-final.png`：最终窗口明确显示“检索已完成 · 来源内容仍需核实”。对应JSON保存实际DOM文字。
- 不是注入固定卡片；不打开用户麦克风。会产生正式公开实体对话记录和既有TTS，未修改用户UI偏好，保留Hotaru。

真实意图样本 `2026-11-27-search-intents-live.json` 对比 `...-final.json`：

| 问句 | 仅提示时请求数 | 增补证据需求门控后 | 后者耗时 |
|---|---:|---:|---:|
| 网上说millsage解散了，这是真的吗？ | 0 | 2 | 3359.42ms |
| AIRI最近还在维护吗？ | 2 | 1 | 2729.97ms |
| 帮我找一份Vue响应式的官方说明 | 1 | 1 | 2346.45ms |
| 今天有点累，陪我聊聊 | 0 | 0 | 2425.07ms |

证明提示本身并不可靠，因此增加只读门控；这四题不是整体意图准确率，也没有独立核验模型答复事实。多工具调用仍受既有轮数/预算约束，当前一般工具回执以最后一次为主要结算依据，跨查询事实融合完整性尚需进一步改善。

后端全量 `2026-11-27-search-ui-context-full.xml`：1214 passed，90.69秒；最终缓冲范围增补后专项61 passed，1.35秒，`...-target.xml`。覆盖追问、TTL、会话隔离及既有检索边界。前端typecheck/build、detached_frontend_test.cjs（布局/来源归属/点击隔离）通过；diff --check通过。

服务最终健康200、Hotaru；壳层已重载新构建。CDP仅本机9222用于诊断。已有SDK退出关闭警告没有在本轮修复；语言表述、隐私词和指代规则仍有误判边界，需要继续扩充真实场景标注集，不能声称普适智能识别已完成。
