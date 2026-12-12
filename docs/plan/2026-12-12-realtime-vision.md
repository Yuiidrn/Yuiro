# 实时交互、视线接管和本地视觉

## 开发约定与验收场景

目标是让角色在鼠标移动、说话、看到熟人或具体物品时及时作出合适反应。首句交付和用户打断优先。沿用同一套 Session、Presence、Avatar、模型槽位和相机授权，保留现有单人模式。

- 表演。复用 `attentionPursuit.ts` 和 `Live2DCanvas.vue`，对照两角色在多种帧率下鼠标接管、反向及回复交接，核对起步时间和最大跳变。见 [Cubism LookAt](https://docs.live2d.com/en/cubism-sdk-tutorials/lookat/) 的目标、混合与阻尼分工。
- 语音。检查 Engine 首句调度，区分冷路径、供给、排期与真实出声，要求受控前后对照，验证打断后没有迟到输出。参照 [LiveKit 的逐段延迟和打断调优](https://docs.livekit.io/agents/logic/turns/tuning/)。
- 镜头。复用 `vision_face.py`、`vision.py`、`presence/runtime.py`、`main.py` 视觉交付及 `VisionPanel.vue`。本机经同意录入一位熟人，按角色分开保管模板，逐人入镜。单次特征提取、两个候选比对，不确定或同时入镜时放弃判断。参照 [OpenCV YuNet 与 SFace](https://docs.opencv.org/4.x/d0/dd4/tutorial_dnn_face.html)，阈值需要本机校准。
- 实物。可选本地检测器复用同一帧，按 [MediaPipe 实时检测](https://developers.google.com/edge/mediapipe/solutions/vision/object_detector?tab=Python) 的繁忙跳帧思路限制在途数量。结果须仍属于同次观察、同一人在场、足够新鲜，连续稳定再向 Presence 提交。对话、重入、挥手优先。停止和切角立即使旧结果无效。
- 验收。补单元、路由、受控展示及诊断，跑引擎回归、Shell 类型检查与构建。合成或公开样例与真人效果分开报告。无需开启用户麦克风、摄像头、读取个人模板或改动角色卡。

改动前视觉和 Presence 专项 72 项通过。现有一帧在途的人脸请求内包含同步手势分析，物品推理不能再串入其等待路径。

## 这轮可以怎样体验

- 在更新后的引擎与壳层中打开「调试台 → 视觉互动 → 试演角色招呼」。关着摄像头也可选择本人、熟人、猫、狗、杯子、书或手机。这里复用本地角色的表演清单，选择对象会预览表演并显示示例文案。试演不会朗读。
- 需要镜头互动时，在「识别与校准」先录入本人。征得对方同意后，展开「本角色的人脸模板」录入一位熟人，勾选「同时匹配熟人模板」。两人须轮流入镜。物品识别另行勾选。第一次出现只确认身份，重入招呼仍需离开足够久，也可启用挥手。
- 默认只显示判断结果。要让桌宠回应，开始观察前在「桌宠回应」勾选「允许桌面招呼动作和物品回应」。物品只触发动作和可选气泡，朗读只用于已启用的问候。系统静默、用户正在交互和已有表演仍可拦截响应。
- 两个槽位都按角色隔离，模板存在系统钥匙串，可以分别删除。熟人写入和删除从新路径发出，避免新界面连旧引擎时被当成本人操作。相机帧和识别内容不写入长期记忆。观察摘要保留通用事件和回执，不记录具体身份、物品类别或照片。

## 表演和帧耗时

对照 [AIRI 的 Live2D 动作管理](https://github.com/moeru-ai/airi/blob/main/packages/stage-ui-live2d/src/composables/live2d/motion-manager.ts) 与 [1€ Filter 的迟滞和抖动权衡](https://gery.casiez.net/1euro/)。本轮在现有 AttentionPursuit 内按目标偏差调响应速度。眼球先追，靠近目标时收缓，头部稍后跟随。鼠标、镜头、听说意图从上一帧实际姿态接手，移除重复平滑。完整素材动作继续优先，保留口型和物理顺序。

从提交 `1cb2980` 与工作区抽取同一段生产更新和物理回调，按固定帧间隔从中心移到右边。表内为眼球参数走完目标一半的时间，单位毫秒。24 FPS 的一帧约 42 毫秒，数值受采样粒度影响。

| 角色 | 24 FPS | 30 FPS | 60 FPS | 120 FPS |
| --- | --- | --- | --- | --- |
| Hotaru | 250 → 42 | 267 → 67 | 100 → 50 | 108 → 50 |
| Hiyori | 250 → 83 | 300 → 67 | 100 → 50 | 100 → 50 |

- 在这些回放中，反向眼球参数最大变化速度从每秒 4.85 降到 2。头部跟随上限每秒 45 度。覆盖镜头释放、快速换向、抖动、长帧、对话接管和高优先级租约。
- 独立 Electron 隐藏窗口加载 Hotaru 016_live_01 和 Hiyori 的实际模型，合成鼠标、镜头坐标和听说切换。最初诊断要求取消后眼球回到正中，待机微游离重新接管时会误判。改为比较实际眼球与当前待机目标，保留随机微动作。连续三轮 Hotaru 633 帧、Hiyori 632 帧，物理输入与最终头身参数错位均为 0。另测 14 次表演起播和取消，实际调试台逐项试演 14 次。无角色覆盖配置时 Hiyori 以表情回应，本人用 happy，熟人用 playful，书与手机都回退到 think。
- 修复 Web 开发地址不能作为 moc 基址、Core 尚未初始化就分配模型、清空动态标志后才比较的问题。沿用同一 Core 和同一 moc，每个角色对比 180 帧，顶点、透明度、顺序、动态标志和颜色逐项一致。前 60 帧预热，后 120 帧 Hotaru 主线程参考求值中位 0.8 毫秒，Worker 往返中位 0.95 毫秒、P95 为 2.6 毫秒。Worker 只做诊断。此次数据不支持把它接到实时绘制路径。
- 在 Apple M5 的这组隐藏窗口测试中，Hotaru 跟随时 Core 平均约 1.14 毫秒，实际 RAF 间隔中位 8.3 毫秒。与[旧 Windows 实测](2026-12-04-expressive-agent.md)的设备、窗口和负载不同，不能据此推算 Windows 的收益。
- 轮廓遮罩每秒最多读回 8 次，长边保持 256 像素。[Canvas 上下文选项](https://developer.mozilla.org/en-US/docs/Web/API/HTMLCanvasElement/getContext)改为允许加速缩放。两次各 3 秒的跟随回放中，Hotaru 单次采样平均 4.53 → 3.42 毫秒，Hiyori 3.55 → 2.09 毫秒。另做同帧软件路径对照，两个角色各 10 帧、共 936,960 个遮罩像素。默认阈值 24 时有 42 个点跨过阈值，按 2 像素容差查询时有 39 处边缘点击判定差异。仍需在 Windows 不同缩放和触摸板拖动下复验，未宣称帧率提升。

## 首句前检索

参照 [LlamaIndex 在同次查询中复用嵌入](https://github.com/run-llama/llama_index/blob/main/llama-index-core/llama_index/core/indices/document_summary/retrievers.py)，只在情景与知识检索共用同一个编码器时传递查询向量。空库或无向量扩展时跳过无用编码，显式记忆和事实照常检索。数据库读取移出事件循环，取消仍向上传播。

本机 BGE-M3、临时 SQLite、真实 AgentLoop 和 ContextEngine，LLM 立即返回。每组预热后 12 轮，记录进入流程到收到首个 token 的中位时间。详见[逐轮数据](2026-12-12-memory-first-token.json)。

| 内容 | 每轮编码次数 | 原耗时 | 当前耗时 |
| --- | --- | --- | --- |
| 情景和知识库均有内容 | 2 → 1 | 75.55 ms | 37.85 ms |
| 仅事实，两个向量库都为空 | 1 → 0 | 41.45 ms | 0.35 ms |
| 仅情景有内容 | 1 → 1 | 37.90 ms | 37.65 ms |

仅事实组首次调用由 356.4 毫秒并超时丢失事实，变为 5.1 毫秒且事实可用。采用 md5 时双库仅从 1.6 到 1.3 毫秒。未更换个人配置，未计网络、ASR、TTS、音频排期或扬声器延迟。

## 镜头与物品实验

SFace 每帧最多提取一次特征，两份模板在内存中比对。默认分数线 0.55，候选至少相差 0.08，连续两次确认。多人、低质量、未知、分差不足时暂停。早期回放发现原单人模式的两秒缓存会把换人后的前两帧认作上一人。现将单人缓存缩到 0.5 秒，五点明显移动时重新验证。双模板模式以及正常物品采样时逐帧比对。以上参数用于互动，不能作身份认证。

镜头注视沿用相机会话的帧序。人离开或换人会更新回应标识、取消旧动作及语音，过期回执不能再次开口。钥匙串读取、写入和删除都移到工作线程，提交中的系统写入即使 HTTP 被取消，也会持有互斥状态直到完成。回归覆盖断帧、重开、切角、忙碌、旧推理抛错、起播后丢失结束回执和删除期间的并发读取。

实物检测复用本机 JPEG，只允许一个任务在途。忙时跳过，不阻塞人脸路由。常态采样间隔 400 毫秒，首次出现新物品后 180 毫秒即可复核。两次命中后，在下一帧仍确认同一人在场时交给 Presence。未在 1.2 秒内完成的样本丢弃，回应从采样起有效 2 秒。物品有独立的 24 秒打扰间隔，重入和挥手优先。

### 模型取舍

在 [COCO128](https://docs.ultralytics.com/datasets/detect/coco128/) 的 128 张图片上比较 [NanoDet](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_nanodet) 与 [YOLOX 的 ONNX 部署](https://github.com/Megvii-BaseDetection/YOLOX/blob/main/demo/ONNXRuntime/README.md)。图片等比缩到 416 × 312 以内，JPEG 质量 75，推理输入 416 × 416，每图最多输出一个类别。第一轮门槛 0.50、分差 0.08。该样本取自训练集子集，仅用于开发检查。命中表示对应图片标注中包含所报类别，不评估定位和真实镜头准确率。

| 模型 | 命中图 | 误报图 | 单帧中位 |
| --- | --- | --- | --- |
| NanoDet | 4 | 3 | 7.26 ms |
| YOLOX-Nano | 13 | 3 | 9.18 ms |
| YOLOX-Tiny | 12 | 4 | 13.38 ms |

最终选 YOLOX-Nano，单线程 CPU，门槛提高到 0.60。猫 3/4、狗 4/9、杯子 4/10，另有两张误报狗。书 0/6、手机 0/5，三款候选都漏掉这两类。保留试演和实验入口，暂不默认启用。对 [scikit-image 公开样图](https://scikit-image.org/docs/stable/api/skimage.data.html)中杯子、猫与砖墙循环 60 帧，模型初始化 27.47 毫秒，第一帧 10.42 毫秒，热路径中位 9.57 毫秒、P95 为 10.58 毫秒。

### 从画面到判断

公开样图组合成「本人和杯子 → 熟人和猫 → 本人和空背景」。每个模式以 5 FPS 跑 30 帧，模板只在测试进程内，预览裁决不触发真实桌宠。人脸 HTTP 路由采用进程内 ASGI，首帧单列。

| 模式 | 首帧 | 其余 29 帧中位 / P95 |
| --- | --- | --- |
| 本人 | 26.38 ms | 16.87 / 19.37 ms |
| 双模板 | 39.37 ms | 17.94 / 19.09 ms |
| 双模板和物品 | 28.79 ms | 17.71 / 19.57 ms |

- 同一 NanoDet 下，固定间隔采样到预览裁决耗时为杯子 822.0、猫 821.6 毫秒。加入提前复核后，分别为 620.6、619.8 毫秒。最终 YOLOX-Nano 复跑为 621.0、619.3 毫秒。每种场景只计一次起始事件，未量到实际曝光、画面显示或声音播放。
- 调试台用合成视频做 30 次启停，旧停止请求没有关闭新流，停止到移除视频元素 P95 为 1.7 毫秒。识别状态使用固定响应，无法代替设备启停测量。详见[本机采样汇总](2026-12-12-realtime-evidence.json)。

## 验收与复跑

引擎全量 1,391 项通过，Shell 类型检查和构建通过。轮廓穿透、视线接管、帧诊断、取消、权限、手势与窗口变化回归通过。新增 Python 文件 Ruff 通过。既有 main.py、vision.py 和 memory/__init__.py 仍有历史检查项，本轮未新增类别或数量。

以下命令从仓库根执行。视觉回放所需的公开样图、校验和与依赖见两个回放脚本的开头。本机已校验所选权重，模型与图片不进仓库。调试台启停脚本要求本地 Vite 正在 5173 端口运行。

```sh
source config/env.sh
node scripts/diag/attention_response_test.cjs --baseline 1cb2980
node scripts/diag/attention_response_test.cjs
shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs
shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs --budget
.venv/bin/python scripts/diag/memory_first_token.py --bge
.venv/bin/python scripts/setup/downloads/download_object_model.py
.venv/bin/python scripts/diag/vision_object_replay.py --coco128
.venv/bin/python scripts/diag/vision_scene_replay.py
.venv/bin/python scripts/diag/vision_scene_replay.py --intents > .env-local/scene-intents.json
shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs --intents .env-local/scene-intents.json
shell/node_modules/.bin/electron scripts/diag/vision_summary_live.cjs
(cd engine && ../.venv/bin/python -m pytest tests/ -q)
(cd shell && pnpm typecheck && pnpm build)
```

下一次优先在 Windows 的 Hotaru 实窗对照求值、绘制、轮廓和打断到停声的时序。视觉侧需要经同意的独立真人与实物连续片段，按换人误认、每小时误触发和看见到实际起播计量。现有试演、参数测试与公开图片不能证明主观自然度或真实场景的识别率。
