# 看向实物、回看用户与打断接管

## 目标与边界

- 场景。已验证的人把杯子移到画面左下方，角色先看向杯子，出现对应表情，再看回对方。换人、用户开口、切角或停止观察时，旧回应退场。没有授权跟随机位时保留原有的短表演。
- 增量。沿用相机租约、单帧最多一个物品任务、Presence、AvatarIntent、CameraAttention 和物理前姿态合成。只在已通过裁决、允许注视的实物回应里增加短期位置。不给角色长期记忆或模型提示附上坐标，不增加摄像头权限。首要指标是首次可见回应的延迟，保持对话优先。
- 语音。在原控制器里隔离被打断的旧解码。通过可控的未完成解码和离线音频验证新句接管、结束回执和取消后的静默。
- 验收。用公开样例和受控输入核对定位、采样节奏、左右镜像、眼先头后、回看、丢失及取消。双角色运行实际画布，检查物理顺序、真实 Vue 交互与引擎回归。实际设备延迟和真人体验另行验收。

[Admoni 与 Scassellati 的交互注视综述](https://publications.ri.cmu.edu/storage/publications/2018/01/admoni2017jhri.pdf)给出看人、看共同目标、回到对方的交互结构。本项目用已确认的画面位置驱动，不推断用户在注视什么。[Cubism Web 更新顺序](https://docs.live2d.com/en/cubism-sdk-manual/use-framework-web/)用于核对动作、参数和物理阶段。时长和幅度是本次设计值。

## 怎么试

在调试台进入「视觉互动」，保持摄像头关闭，点「试演角色招呼」。把「模拟入镜对象」切到杯子、猫、狗、书或手机，点击画布两侧的按钮。可以来回换方向，观察眼球先转，头跟上，最后回看。试演使用当前角色的真实模型和表演清单，不需要人脸模板。

实际观察沿用[本地视觉回应的启用流程](2026-12-12-realtime-vision.md)。物品识别和桌面回应默认关闭。录入本人后，在「识别与校准」开启「识别物品（实验）」，再在「桌宠回应」勾选「随镜头注视」「允许桌面招呼动作和物品回应」。开启角色的镜头注视和意图注视，注视幅度大于零。开启识别线时，确认位置有一个金色标记。可选熟人仍须本人同意录入，两人轮流入镜。角色不会朗读物品回应。

## 表演与实时路径

- 复用人脸已解码的画面。勾选物品识别时，在本次观察内比较 16 档亮度分布，全变差距离达到 0.08 可提前采样，每 1.2 秒至多一次。光线变化本身无法触发表演。人脸确认、物品模型初次载入和新物品复核期间可短时使用 125 ms 帧间隔。正常镜头跟随回到 200 ms，物品分析间隔至少 400 ms，忙时人物采样放至 500 ms 并暂停物品任务。手势或点头另有采样要求。
- 物品推理只保留一个在途任务，不阻塞人脸和注视广播。沿用 [YOLOX 的多尺度网格顺序](https://github.com/Megvii-BaseDetection/YOLOX/blob/main/yolox/utils/demo_utils.py#L130-L148)，只解码胜出框的中心并剔除填充区。两次命中间隔至少 100 ms。同类物品中心移动超过归一化距离 0.45 时重新确认，避免把画面两侧的两个杯子当成一次稳定观察。
- 下一帧仍为同一人、允许回应且通过 Presence 裁决时，复用 AvatarRuntime 下发表演。跟随开启且人脸位置有效时，附上同次观察 ID、帧序和物品中心。位置有效期从确认样本的采样时刻算起 800 ms，限制起播。渲染器再次核验角色、版本、帧序和有效期。位置不进入聊天、语音、长期记忆、诊断轨迹或观察摘要。
- 眼球和头从上帧真实姿态接手，共用现有物理前合成。猫停留 560 ms，杯子和狗 700 ms，手机 810 ms，书 920 ms，随后用 850 ms 回看同一观察中最新的人脸位置。跟随关闭时保留原来的表情或素材动作。注视幅度为零时镜头不占用待机。失去目标、角色切换或对话抢占时取消原表演。
- 修过一处可复现的跨人错误。原先在「丢失目标」广播完成后才丢弃旧物品，首个换人请求被取消或下一帧同时到达时，熟人可能收到本人的杯子回应。现在先同步清空候选并使旧任务失效，再广播。租约内同一时间只处理一帧直至裁决完成。取消请求后仍在运行的推理线程继续独占模型直到返回。

## 双角色实测

三轮 macOS 隔离 Electron 回放，用[公开样图](https://scikit-image.org/docs/stable/api/skimage.data.html)和 Matplotlib 的 Grace Hopper 样图合成画面，经过进程内 HTTP、实际人脸与实物模型、Presence、AvatarRuntime，再通过本地测试管道传给加载真实模型的 Live2DCanvas。起点为第一张含目标的帧送入测试管道。对照组在相同代码上固定 5 FPS 并关闭亮度变化加速。中途出现组先送 4 帧空手画面，在最近一次物品扫描约 205 ms 后送入含物品画面。下表取各组三次中位数，单位毫秒。

| 角色及场景 | 开始转向，固定 → 自适应 | 眼球半程，固定 → 自适应 | 头部半程，自适应 | 回看人脸侧，自适应 |
| --- | --- | --- | --- | --- |
| Hotaru，入镜时有杯子 | 632 → 405 | 707 → 480 | 730 | 1230 |
| Hiyori，入镜时有猫 | 630 → 406 | 705 → 481 | 731 | 1073 |
| Hotaru，中途举杯 | 631 → 279 | 717 → 362 | 606 | 1104 |
| Hiyori，猫中途出现 | 633 → 278 | 708 → 354 | 608 | 945 |

「开始转向」取第一帧物品注视状态。半程按转向前一帧的实际水平姿态和目标之间的距离计算。曾用固定偏角判断先后，待机已偏向物品时会误判。改为半程指标后重新跑完三轮。回看指眼球回到人脸侧且水平参数超过 0.05。24 次完整回应的眼球都先于头部到达半程，另外 6 次换人都只收到开始和取消。Hotaru 4,595 帧、Hiyori 4,269 帧，物理输入与提交模型的头身参数错位均为 0。测试没有测摄像头采集、真实网络传输、显示器出光或人的主观感受。更暗、更小或变化缓慢的物品可能沿用常规周期。

## 识别覆盖和错报

[COCO val2017 数据来源](https://huggingface.co/datasets/merve/coco/tree/main)。先排除 244 张开发图，再按场景分层抽取 345 张。每张只输出一个类别，多类共存时会漏掉部分目标。对照为全部类别 0.60，实验组将书和手机同时调到 0.40。看过这组结果后才决定只调书，最终策略仍需新样本验证。

| 类别 | 标注图 | 对照命中 | 当前命中 | 当前中心在框内 | 当前未标注该类却报告 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 猫 | 25 | 14 | 14 | 14 | 1 |
| 狗 | 23 | 13 | 13 | 13 | 0 |
| 杯子 | 42 | 12 | 12 | 12 | 1 |
| 手机 | 49 | 7 | 7 | 7 | 0 |
| 书 | 68 | 2 | 5 | 5 | 0 |

手机降门槛会多命中两张，同时多一次误报，因此维持 0.60。书和手机在小样本上仍频繁漏检。YOLOX-Nano 单线程 CPU 从 JPEG 到中心的中位数 10.11 ms，P95 为 11.76 ms。另测杯子与猫的四象限位置，8 次方向全对。在较早的 COCO128 开发集上 11 次类别命中中 10 个中心落在标注框内，另有两次狗的误报。静态图片无法说明真实摄像头每小时误触发次数。

## 打断后的语音接管

参考 [LiveKit 的打断调优](https://docs.livekit.io/agents/logic/turns/tuning/)和[音频输出实现](https://github.com/livekit/agents/blob/main/livekit-agents/livekit/agents/voice/room_io/_output.py)。现在每一代播放有独立的队列消费权。停播时立即释放当前段，旧解码迟到后不能排入音源、驱动口型、发送重复回执或清空新队列。同代仍串行播放。另将逐字节回调改为一次循环填充 WAV 缓冲。

用 Electron 33.4.11 的 [OfflineAudioContext](https://developer.mozilla.org/en-US/docs/Web/API/OfflineAudioContext/suspend) 对比 `1cb2980` 和工作区。32 个首块从入队到排期的中位数由 1.3 ms 降至 0.3 ms，P95 由 1.7 ms 降至 0.7 ms。另在人为推迟旧解码返回 120 ms 时检测新句。流式、整段各 4 次，打断后新句排期中位数 121.75 → 0.4 ms，先于旧回调排期从 0/8 到 8/8。截断后残留旧样本均为 0，新句均为 17,640 个采样点，队列最终归零。保留 20 ms 起播预留。此处测本地排期和离线波形，不含识别、模型生成、合成服务或扬声器延迟。

## 复跑

[分组数据与校验值](2026-12-12-shared-attention-evidence.json)。沿用[上轮的样本与权重准备](2026-12-12-realtime-vision.md)。首次取 COCO 分层样本给 `vision_coco_holdout.py` 加 `--download`，后续可离线运行。试演入口检查覆盖两位角色各 7 类反应和左右切换。识别线、30 次模拟视频启停和角色隔离的检查需要 5173 端口的开发版 Vite。实测通过引擎 1,413 项、前端 13 个诊断脚本、类型检查与生产构建。

```sh
source config/env.sh
.venv/bin/python scripts/diag/vision_object_replay.py --coco128
.venv/bin/python scripts/diag/vision_coco_holdout.py
.venv/bin/python scripts/diag/vision_scene_replay.py --intents > .env-local/scene-intents.json
shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs --intents .env-local/scene-intents.json
shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs --focus
shell/node_modules/.bin/electron scripts/diag/vision_summary_live.cjs
node scripts/diag/attention_response_test.cjs
node scripts/diag/embodied_performance_test.cjs
node scripts/diag/voice_output_handoff_test.cjs
node scripts/diag/voice_output_handoff_live.cjs --before
node scripts/diag/voice_output_handoff_live.cjs
(cd engine && ../.venv/bin/python -m pytest tests/ -q)
(cd shell && pnpm typecheck && pnpm build)
```

下一步优先用不同于调参集的连续画面复测手持书和手机，比较错报、漏检与起播尾延迟。桌面端还需要 Windows 实窗与经过同意的真人、实物和实际播放设备验证。
