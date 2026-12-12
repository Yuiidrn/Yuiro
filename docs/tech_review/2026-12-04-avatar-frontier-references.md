# 表演参考扩展：实时角色、轻量动作选择与对话注意力

调研日期：2026-12-04。承接 [当前回复演出增量](../plan/2026-12-03-reply-delivery.md)。本轮只调研与核对源码，未安装依赖/下载模型、未修改运行代码、未重启服务。下面的迁移方案是设计判断，不是本机性能或自然度实测。

## 已核对的参考

| 项目 | 可核对的机制与源码 | 对Yuiro的取舍 |
| --- | --- | --- |
| [TalkingHead](https://github.com/met4citizen/TalkingHead) | [modules/talkinghead.mjs](https://github.com/met4citizen/TalkingHead/blob/main/modules/talkinghead.mjs)、README附录D：姿态、情绪基线、手势和短表情分别组织；不同状态使用不同表现模板。 | 优先借鉴角色化表现配方。保留Live2D资源，不移植3D骨架数值。 |
| [MotionEngine](https://github.com/lhupyn/motion-engine) | [src/director.js](https://github.com/lhupyn/motion-engine/blob/main/src/director.js)区分user/avatar反应，置信门控；[src/face.js](https://github.com/lhupyn/motion-engine/blob/main/src/face.js)区分持续mood与短beat；[src/body.js](https://github.com/lhupyn/motion-engine/blob/main/src/body.js)拆头/手通道。 | 优先借鉴“听到坏消息表示关切，而非复制难过”的视角、持续情绪+短表情包络及跳过原因。不照搬默认逐句云分类；README报告每句0.4–0.75秒不是Yuiro数据。 |
| [Reachy Mini Conversation App](https://github.com/pollen-robotics/reachy_mini_conversation_app) | [gestures.py](https://github.com/pollen-robotics/reachy_mini_conversation_app/blob/main/src/reachy_mini_conversation_app/gestures.py)使用本地ONNX MiniLM、say/react两种输出及阈值；[moves.py](https://github.com/pollen-robotics/reachy_mini_conversation_app/blob/main/src/reachy_mini_conversation_app/moves.py)集中控制动作，包含平滑归位。 | 最值得做轻量语义选择实验。机器人动作标签不能直接用于Hotaru；该项目还会缩短动作并减速收尾，Yuiro暂不迁移素材截断策略。其README标118MB模型、约200MB运行内存，未在本机验证。 |
| [avatarz](https://github.com/payner35/avatarz) | [src/life/head.ts](https://github.com/payner35/avatarz/blob/main/src/life/head.ts)、[eyes.ts](https://github.com/payner35/avatarz/blob/main/src/life/eyes.ts)：视线与头部联动、姿态弹性；[lab/README.md](https://github.com/payner35/avatarz/blob/main/lab/README.md)同时检查参数与实际画面，定位突跳/高频反转。 | 优先学诊断与眼先头后。项目规模很小，适合作实验参考；README明确神经路径约500ms可听延迟、分类器路径约100ms，不能直接接入低首响主路。阈值也不能当Live2D自然度标准。 |
| [STEER](https://github.com/Kartik-Teotia/STEER) | 2026年研究与公开推理代码，[项目页](https://kartik-teotia.github.io/STEER/)将伙伴感知、注视、头部节奏、情绪作为显式条件。 | 借鉴“注意谁、何时避开目光、如何回应对方”的设计。现有输出是3D FLAME，不是Live2D动作；代码/权重为CC BY-NC 4.0并含第三方约束，仅列研究参考。公开示例流水线不等于Yuiro可直接实时部署。 |
| [NVIDIA Audio2Face-3D-SDK](https://github.com/NVIDIA/Audio2Face-3D-SDK) | [docs/README.md](https://github.com/NVIDIA/Audio2Face-3D-SDK/blob/main/docs/README.md)：音频情绪、面部输出、流式累积及后处理；部分推理需要前视音频窗口。 | 长期实验方向。涉及CUDA/TensorRT、3D输出重定向和前视预算，当前不引入首音关键路径。项目实时帧率不等于无输入等待。 |
| [HeadAudio](https://github.com/met4citizen/HeadAudio) | AudioWorklet内以MFCC和高斯原型分类生成viseme。[README](https://github.com/met4citizen/HeadAudio/blob/main/README.md)。 | 可作为轻量音频特征/口型实验参考；输出不能直接当作Hiyori/Hotaru支持的口型自由度，中文/日语效果需另测。 |

以上是检索时可见源码/文档状态，未逐项运行，也不把爬取日期当作最后维护日期。落地前应固定参考提交和核对对应代码/模型授权；本轮没有复制第三方源码。

额外跟踪：[GestureFAR论文](https://arxiv.org/abs/2609.21576)研究流式因果手势生成，但本轮打开的[作者仓库](https://github.com/andypinxinliu/GestureFAR)仍显示为空。记录方向，不列为可直接拿源码复用的方案。

## 当前源码差距

- `shell/src/renderer/src/avatar/replyPose.ts:5` 目前仍是少量情绪目标+慢正弦+口型幅度耦合。上一轮解决了定格与控制权，但这还不等于理解整段叙事、重音或用户关系的表演导演。
- `avatar/replyCues.ts:10` 主要按确认文本关键词扫描，偏移不等于真实发音词时间。不能用“关键词出现”声称“听到该词时精准做动作”。
- `avatar/performanceDecision.ts:11` 已有场景预算、真实槽位、跳过原因；可以原位扩展候选选择，无须新增总Runtime。
- `avatar/gaze.ts:37` 已有实际帧追随与速度约束；再增加弹性时必须先对照现有平滑，不能串联多级滤波造成新滞后。
- `avatar/companionDynamics.ts` 已有余波与轻游离；`Live2DCanvas.vue:494` 已统一在物理前提交姿态。继续守住这一帧顺序。
- `App.vue:233` 已接真实音频句首。该锚点适合整句表演；没有可信词时间时，词级效果只能标注为近似或改用实际音频韵律。

## 收敛为Yuiro的下一轮设计

### A：角色化表演配方与共情反应

复用manifest、performanceDecision与现有lease。为每个已确认槽位补充适用语境、情绪强度、适合聆听/回复、可并行参数域、姿态归还方式及衣装限制。先由人确认少量高质量配方，再扩充，不自动把未映射动作塞给Agent。

将“角色自己的情绪”和“对用户的反应意图”分开。例如用户说考试失利，候选可以是关切、倾听和安慰，不能仅因为句中有“难过”就播放角色自己的悲伤大动作。短惊讶/轻笑采用有进场—停留—退场的beat；持续情绪作为基线缓变。多个exp3可能修改相同参数，需先盘点再允许组合。

验收：否定、引用、玩笑、坏消息、普通陈述、中日双语均有用例；无信号保持，迟到/取消/切角不表演。先做离线候选对照，区分规则与真实语义识别，不宣称关键词覆盖等于理解。

### B：按当前音频的韵律与注意力组织细节

从已有播放音频读取包络、语句停顿等轻量特征，让强调、换气、句末视线收回有因可循。仍按WebAudio实际时钟消费，仅侧路分析，不延迟声音等特征，不提前驱动尚未播放音频；慢供给卡顿不冒充“自然停顿”。文字模式保留独立轻表现，不能伪造声学分析。

注视采用眼先到、头身跟随的统一目标；用户移动鼠标仍优先。听、思考、陈述、回忆采用不同关注节奏。首次只选几个真实支持的头眼参数，完整动作写了同一参数时让位，不能把别的项目的头/手并行假设套到全身Live2D素材。

验收：同一固定录音前后对照；统计动作与每个音节机械锁定、高频反向、最大帧步进、渲染卡帧、音频事件到姿态事件的偏差。声学分析不改变播放排期，取消后不留重音事件。

### C：轻量本地语义候选实验

借鉴Reachy的say/react思路，用小型多语种模型或轻量打分器在CPU侧给出候选，提交现有Avatar仲裁。先测冷启动、热推理、中文/日语、否定与反讽，再决定是否引入模型。Reachy权重的机器人标签不是Yuiro的标签，不能直接作正确结果。

此支路异步、有预算、可取消；迟到即跳过，永不阻塞首句文字或TTS。无判定保持当前表达。测试输出候选、置信、跳过原因、资源占用与场景正确率，不能仅报告模型能启动。

### D：表演实验台

优先补“按参数域/写入来源开关”和同步时间线：关注视、关回复轨道、关SDK动作、关余波分别对照；标记突跳后追踪当时哪个控制层在写参数。主画布仍只有一个最终提交点。

记录参数曲线与渲染画面的突跳，两者分开判断；正常捕获保护保持，画面取证在调试预览画布实施。不把固定阈值伪装成主观自然度评分，最终仍需用户对双角色的观感判断。

## 建议次序

先A的小型配方/语境盘点与D的诊断，再B的非阻塞韵律/注意力试验；C经离线质量与开销评估后再接线。STEER、Audio2Face和GestureFAR保留为研究跟踪。所有阶段沿用AgentLoop、会话身份、IntentLease、角色隔离和取消协议；不新建总Runtime，不用表演掩盖TTS慢样本。
