# 语音模型驻留收敛与日期检索交付闭环

日期：2026-11-26。基于当前 HEAD `04c1e4b` 与已有未提交修改继续；没有回退、覆盖原有成果或提交代码。

## 目标、场景与架构增量

- Goal：开麦加载不再把重型推理依赖带进主引擎；停麦后有明确释放边界；日期问题同轮交付有来源的回答。
- Scenario：Hotaru 当前服务，开麦冷加载、首次静音转写、保持播放 WS 但停止输入；昨天、指定历史日、今天 AI、今天趣事四种真实检索。
- Architecture Increment：沿用 VoicePipeline、SenseVoiceASR/VAD 和现有 Session/Generation；增加可选、可释放的模型进程适配器，不新增总 Runtime，不改变模型权重、识别精度或 TTS 进程边界。
- Tests：后端全量、生产前端组合专项、类型/构建、真实本地加载与真实远端检索；数据范围和限制见下文。
- DoD：主进程保持轻量、闲置/取消确实终止 worker、请求有界、过期输入不再进入新采音轮；日期与证据预算不丢失；现有回归通过、服务恢复正常且诊断配置还原。

## 1. 内存原因与已落地改动

主引擎原先按需加载也只能推迟 RAM 上升，不能释放已导入的 torch/FunASR/CUDA 与模型、首次推理工作区。加载完成和首次推理后是两个不同台阶，不能把它们都称为泄漏。BGE-M3 仍是独立常驻大头，约 1097 MiB RSS，本轮未更换其精度/模型。

实现位置：

- `engine/yuiro/audio/model_worker.py:18`：仅 worker 启动期对本地 ZIP checkpoint 启用 mmap，显式参数保留，兼容失败回退；还原 torch 函数，不改第三方安装文件。mmap 不是模型量化，也不是零内存推理。
- `engine/yuiro/audio/model_worker.py:74`：复用已有 VAD 与 ASR，一个模型进程，VAD/ASR 各一个执行通道，避免长 ASR 排住 VAD。
- `engine/yuiro/audio/model_worker.py:157`：总在途最多 4，准入等待 0.2 秒、ASR 响应预算 30 秒、模型启动预算 90 秒。超时关闭失效进程；请求 ID/进程 epoch 对应回执；关闭 join 不持状态锁。
- `engine/yuiro/audio/__init__.py:1117`：输入 active/epoch，关闭采音清空未冻结 PCM；异步 VAD 返回后重新验 epoch。现有 generation/cancel 继续保护后续回答。
- `engine/yuiro/main.py`：应用拥有加载任务、模型闲置监控和关闭；音频连接拥有输入租约。停止采音清 PCM 队列；冷加载无 owner 时立即取消；旧连接关闭不能清理新连接的输入状态。
- `shell/src/renderer/src/composables/useVoiceInput.ts` 与 `shell/src/shared/engine-protocol.ts`：显式 `audio:input_state`；停麦保留播放连接，权限失败/断线释放采音与租约，准备完成前不开始收音。

旧客户端保持连接时仍按旧语义持租约直到断线，兼容但无法获得新版“关麦仍保留播放连接”的闲置释放。没有承诺多麦克风并行 VAD 状态隔离。

## 2. 实测对照：收益与尚未解决的问题

原始证据：`2026-11-26-voice-cold-baseline.json`、`...voice-cold-isolated-first.json`、`...voice-cold-isolated-second.json`、`...voice-cold-isolated.json`。一次加载 + 1 秒合成静音转写，同时投喂 8 个 VAD 帧；不采集用户麦克风、不写对话。200ms 周期 `/health` 请求。

| 指标 | 原路径样本 | 隔离首样本 | 最新隔离复测 |
|---|---:|---:|---:|
| 主引擎文字态 RSS | 129.22 MiB | 130.00 MiB | 129.98 MiB |
| 首次推理后主引擎 RSS | 2367.54 MiB | 130.16 MiB | 130.77 MiB |
| 首次推理后语音 worker RSS | 无独立进程 | 1573.05 MiB | 1757.79 MiB |
| 主引擎 + 语音 worker RSS | 2367.54 MiB | 1703.21 MiB | 1888.56 MiB |
| 同上私有承诺 | 5003.36 MiB | 4614.64 MiB | 4847.54 MiB |
| 从连接到模型 ready | 27.59 秒 | 26.30 秒 | 50.08 秒 |
| 健康请求 P95 / 最大 | 31.08 / 206.37 ms | 5.46 / 27.79 ms | 7.27 / 34.56 ms |
| 健康样本 / 错误 | 129 / 0 | 146 / 0 | 255 / 0 |

语音相关主进程 + worker 的 RSS 快照较基线低约 20.2%–28.1%，不是只把主进程的占用搬去另一个进程后宣称总量下降。BGE 未计入此语音增量；算上 BGE 后整体降幅更小。RSS 存在共享页，私有承诺不是实际物理驻留；这些是阶段快照，不是系统总内存、USS 或高频采集的最高峰。隔离与 mmap 同时启用，不能将全部下降单独归因于 mmap。加载期间额外进程及系统文件缓存也有波动。

**真实未解决项：冷启动并未稳定加快。** 中间复测一次超过 60 秒诊断等待窗口而失败，随后 44.56 秒，最新 50.08 秒。失败没有拿成功样本覆盖结论；其日志标签 `voice-isolated-latest`，后续细分标签 `voice-load-diagnosis`、`voice-measured-final`，均在本地 `.env-local/`，不纳入公共仓库。

最新 worker 指标：

| 分段 | 耗时 |
|---|---:|
| torch 导入 | 6382.88 ms |
| VAD ready（从 worker 启动累计） | 6887.70 ms |
| FunASR 导入 | 36370.89 ms |
| AutoModel 构造 | 5685.55 ms |
| 其中 checkpoint 读取 | 299.42 ms |
| 其中设备搬运 | 1041.11 ms |
| 模型全 ready（worker 内累计） | 48946.66 ms |
| 首次静音 ASR 请求（含 IPC） | 836.83 ms |

累计项与“其中”项不能相加。worker 确认为 CUDA。所用 FunASR 安装版本的包入口执行 `import_submodules(__name__)`，遍历注册大量模块；这是明确的冷路径机制与 36 秒导入实测相吻合的线索，尚不能把全部导入时间归到某个单独依赖/磁盘因素。没有篡改 pkgutil 或第三方文件来绕过注册。

默认 120 秒闲置窗口保留热模型，避免反复开关麦都重载。诊断临时用 3 秒验证退出，最新复测保持 WS 打开时，语音 PID 已消失、租约/待请求均为 0、主进程约 130.70 MiB。三次真实“加载中取消/重新开启”均回到无 worker/无待请求，耗时 344.89、402.68、400.29 ms，见 `2026-11-26-voice-cold-cancel.json`。后台工作不再单凭 Python GC 期待释放。

健康请求证明控制循环响应改善，不等于 Electron 帧率、全机无卡顿或真人识别准确率。CDP 9222 不可用，未拿到真实渲染 FPS；没有声称主观听感/麦克风 CER 已验收。

## 3. 日期检索继续收口

源码：`engine/yuiro/context/search_evidence.py:12`、`:27`、`:42`，`engine/yuiro/agent/first_response.py:23`，`engine/yuiro/tools/web_tool.py`，`engine/yuiro/agent/__init__.py`。

- 上海时区解释今天/昨天/前天；显式历史日优先；无效日期报错；日期范围不误判成单日。“最新”“最近一周”不再强塞今天日期。
- 只对真正宽泛的大事/趣事拆两路召回；保留 AI、北京等主题，不替换为泛新闻。
- 专用证据投影在 1950 字符以内保留最多 5 个条目的 source_id、摘要与日期，保持合法 JSON，适配已有 2000 字符上下文边界；长 URL 留在完整工具回执。
- 日期鲜度只表示“报道发布日期匹配目标日”，始终 `event_time_verified=false`，不冒充事件发生日验证。
- 单日主题查询增加 `dated_query`，复用已有简报结构化输出、引用检查和输出缓冲。旧资料/空结果/错误回执不能组成当日答复；无合法结构时降级为真实来源标题或材料不足，不把结构 JSON 送去朗读。

前一轮真实 AI 样本确实触发两次查询，最终却只回俏皮话；这是回答交付失效，并非搜索 API 必然失败，见 `2026-11-26-worker-search-live.json`。修正后重跑相同四题（各只输入一次）：

| 问题 | provider 请求数 | 总耗时 | 交付 |
|---|---:|---:|---|
| 昨天有什么大事 | 2 | 1877.33 ms | 有来源的总结 |
| 2026年11月20日发生了什么大事 | 2 | 1618.85 ms | 有来源的总结 |
| 今天AI发生了什么大事 | 1 | 1354.76 ms | 未通过结构校验，回退真实报道标题 |
| 今天有什么趣事 | 2 | 1890.97 ms | 有来源的总结 |

见 `2026-11-26-worker-search-live-final.json`。4/4 同轮完成、4/4 query 日期/主题保留、0 次第二输入、AI 不再以闲聊结束。结构化总结交付为 3/4，标题回退 1/4；不能将有非空回复记作 100% 事实正确或自然融合。前轮耗时 2.67–5.19 秒与本轮 1.35–1.89 秒只是小样本，API/模型抖动和缓存不可控，不宣称全局 P95 改善。来源ID和发布日期匹配仍不能证明内容相关性、事实蕴含或事件确实发生于当日；这些需要独立人工标注/页面核验，新闻全文核验未完成。

## 4. 回归、运行状态与下一步

后端最终全量：**1185 passed，128.49 秒**，`2026-11-26-worker-search-full-final.xml`。包括进程崩溃重建、4 项背压、取消回执不串轮、输入 epoch、冷启动取消、旧日期/空/错误证据禁止冒充今日等。较早 36 项专项也是通过的，但最终全量才是最新源码验收。

前端：`pnpm typecheck`、`pnpm build`；五个生产代码诊断程序 `voice_input_lease_test.cjs`、`voice_input_lifecycle_test.cjs`、`voice_stream_schedule_test.cjs`、`voice_playback_receipts_test.cjs`、`voice_settings_race_test.cjs` 通过。新增文件 ruff 和 `git diff --check` 通过。

本机忽略的 `engine/config.toml`：`isolate_models=true`、`preload=false`、`worker_idle_s=120.0`，诊断 3 秒值已还原。最终使用标签 `voice-worker-final` 重启当前仓库引擎，健康 200、BGE ready、语音模型未加载、无租约/待请求；没有停止无关 Python 服务，没有新增依赖/下载模型或主动录音。

回退：将本机 `[asr].isolate_models=false` 后重启即回原调用路径；仍可单独设 `checkpoint_mmap=false` 比较映射加载。共享默认保持 `isolate_models=false` 向后兼容，不自动让其他机器启用新路径。日期简报/主题证据路径可用 `YUIRO_SEARCH_BRIEFING=0` 回退；时钟/查询保护保持独立。

后续按小步推进：

1. **冷路径减负**：用 import-time/profile 拆 FunASR 的慢导入模块，与精简推理部署/ONNX 候选做同权重对照；先比较冷 ready、峰值 RSS、中文/日语识别与 barge-in，再决定是否替换 provider。禁止临时 monkey-patch 注册表来强行跳过依赖。
2. **常驻模型治理**：BGE 约 1.1GiB RSS 尚未收敛；评估小嵌入模型/按需进程释放对语义召回、首次检索延迟的代价，不能只凭 RAM 下降上线。
3. **检索质量**：短题集逐条标注主题相关性、事实支持、事件日期；当前标题兜底改善“答不出来”的可靠性，但不是自然答复的最终形态。优先改善结构输出成功率，再考虑多源扩展。
4. **体验验收**：真人两角色短语音、快速开关麦/断线重连、渲染帧时间与机器总提交峰值；保留目前准确率/自然度未验证的边界。

全部改动与证据保留在工作区，未 commit / push；原有未提交修改未清理。
