# 双人说话时画面有多新

- 目标是拆分相机画面到说话动作判断、角色转眼的时间，减少过时图像造成的等待。
- 场景是已授权的两人轮流开口、同时动嘴、静止，以及语音结束、低帧率、视频冻结和推理超时。
- 架构增量限定在视觉采样与回放。复用串行帧请求、视频新帧检查和语音作用域，不新增授权、推理线程、存储或协议。
- 测试覆盖真实 Vue 面板取帧、画布绘制与 JPEG 编码，模拟设备和公开片段，回环音频、引擎路由及两套角色。与原来按音频时钟直接选取图片的回放分开统计。
- 验收要求降低画面年龄或交接时延，核对误选、送帧开销、过载退避、停止释放、首句抢占及画布眼头顺序。

## 采样约束

[面板](../../shell/src/renderer/src/dev/components/VisionPanel.vue)只在已获授权、引擎确认当前人声与双人跟随且视频支持新帧回调时采用 90 ms 周期。[采样器](../../shell/src/renderer/src/dev/faceSampling.ts)在观察开始时读一次相机报告的帧率。至少 20 FPS 且本帧开销小于 45 ms 才允许新画面提前接管。最早为上次开始后 70 ms，最多借 10 ms，下次按实际开拍时间抵扣，连续跟随的长期上限为 12.5 FPS。原截止时间保留，到期已有新帧便直接用。停帧等待 1.2 秒，过载退避、撤销租约、语音失效和物品复核沿用原逻辑。

参照 [web.dev 对呈现时间及回调晚一帧的说明](https://web.dev/articles/requestvideoframecallback-rvfc)和 [MediaPipe 对在途数量的限制](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/calculators/core/flow_limiter_calculator.cc)。实际只保留回调和时间，不另排一帧。帧呈现早于或等于取样时间会被忽略。提前回调和定时器只能成功交接一次。

## 怎样读回放结果

[双人回放](../../scripts/diag/speaker_canvas.cjs)新增 `--speaker-panel`，把公开片段按音频时钟送入模拟摄像头，执行 Vue 面板的采集、绘制和 JPEG 编码。使用 320×240 输入，不含高分辨率缩放开销。画面顶部带九位帧号，临时回环桥从实际收到的 JPEG 读回帧号。相机和录音均由测试源提供，不打开硬件。人声活动检测、引擎视觉路由与两套 Live2D 模型实际运行。额外编码和本地管道传输会影响绝对值。

[统计记录](2026-12-12-speaker-capture-evidence.json)以毫秒为单位。画面年龄从片段帧号乘 40 ms 算到面板提交或收到判断，用全部跟随样本求中位数和 P95。接话计时从第 3 秒开始，观察角色眼、头越过新方向阈值，按每次回放统计。每组只有八次，P95 即最大值。先后换人和左右换位各两种，两套模型。两个方向组的开机偏移分别是 0 与 35 ms。

| 25 FPS 回放 | 固定 90 ms | 限频后 |
| --- | ---: | ---: |
| 提交时画面年龄，中位 / P95 | 34 / 55 | 18 / 50 |
| 收到判断时画面年龄，中位 / P95 | 61 / 82 | 45 / 82 |
| 第一次转眼，中位 / 最大 | 622 / 911 | 574 / 1005 |
| 接话转眼，中位 / 最大 | 631.5 / 1429 | 444.5 / 850 |
| 接话转头，中位 / 最大 | 826 / 1581 | 632.5 / 1042 |
| 语音跟随样本 | 789 | 861 |

提交的跟随样本增加 9.1%。八次接话均眼先头后，其中四次转眼更快，四次更慢。语音确认时刻与口型采样相位有波动，接话中位数的差值不能全部归因于画面更新。第一次转眼的最慢一组多等了 94 ms。新版本在接话后 55 ms 仍有一次选择上一位。两人同时动嘴的稳定段（6.4–8.4 秒）189 次、静止稳定段（8.8–10 秒）109 次均未选边。13,546 帧画布无物理输入错位。

试验中保留了两次未过验收的记录。25 FPS 右侧熟人先说话时，Hotaru 一次只确认接话者一帧，转眼后未达到转头阈值。相同组合复测在 663 / 879 ms 转眼和转头。15 FPS 也提前取帧时，Hiyori 一次在静止段误选两帧，因此低帧率和帧率未知的来源沿用原节拍。20 FPS 是保守的启用界线，真实回放仅测了 15 与 25 FPS，其他帧率做的是采样时序单测。未验证 Windows、真人交谈或主观舒适度。

15 FPS 原节拍的八组对照共 780 个跟随样本。最终版本重测右侧先开口的四组，393 个样本，稳定同动段 0/86、静止段 0/50 次选边。两组都使用原节拍，样本覆盖不同，不比较提速幅度。

在双人比对开始后发起首句，空闲和争用各 24 次，模拟首音 P95 分别是 85.3 和 85.6 ms。争用时均丢弃旧目标。首音测量采用固定的模型、翻译、合成等待时间。MediaPipe 运行时曾报告 Clearcut 遥测发送失败，回放未使用私人媒体。

## 复测方法

沿用[公开片段和依赖](2026-12-12-speaker-attention.md#复测)。从仓库根目录运行。每条命令测两个角色。加 `--fixed-speaker` 可在隔离窗口禁用提前取帧，加 `--camera-fps=15` 切换模拟相机节拍。两个参数可以组合使用，均不修改生产配置。

```sh
source config/env.sh
node scripts/diag/vision_sampling_test.cjs
.venv/bin/python scripts/diag/vision_pair_contention.py --speaker
shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs --pair --objects-only
shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs --listen --speaker --speaker-panel
shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs --listen --speaker --speaker-panel --reverse
shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs --listen --speaker --speaker-panel --phase=35 --right-first
shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs --listen --speaker --speaker-panel --phase=35 --right-first --reverse
```

独立导出暂存版本后，438 项引擎专项、20 组前端诊断、类型检查和构建通过。面板回放另外检查了停帧、授权、同框物品与关镜头清理。含其他未提交修改的原工作区跑完引擎全量 1,655 项。
