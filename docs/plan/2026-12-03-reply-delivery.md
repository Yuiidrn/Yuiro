# 回复连续表演：避免TTS期间静止与动作争抢

## Goal / Scenario / Architecture Increment

长回复中，完整情绪动作可以舒展播放；动作之间仍有符合内容的头身变化，结束从实际姿态顺滑交回待机。继续使用 Avatar、IntentLease、确认文字/实际音频句首和现有取消协议，只修改渲染层表演，不新增 Runtime、LLM 判情请求或音频缓冲。

## 检索与取舍

参考 [AIRI motion-manager 源码](https://github.com/moeru-ai/airi/blob/main/packages/stage-ui-live2d/src/composables/live2d/motion-manager.ts) 的控制层分工、显式占用和姿态平滑思想，以及 [Open-LLM-VTuber v1.2 说话 Talk 动作](https://github.com/orgs/Open-LLM-VTuber/discussions/258) 的说话专用表现。借鉴机制，独立实现；不复制参考项目源码，不移植整套框架。Yuiro 不把未知动作猜成 Talk，也不恢复随机 idle 全身摇晃；手臂基姿继续来自已确认素材，布料物理顺序保留。

## 修正

1. `avatar/limbReturn.ts` 原先先执行 talking 分支，再判断 busy。结果是回复素材正在播放时，手臂又被拉向胸前基姿。改为素材占用时完全退让，素材结束才从实际末帧回落。
2. `avatar/replyPose.ts` 原先入场约1.1秒后，除少量口型耦合外为固定头部角度。现有开心、难过、思考、害羞、惊讶、生气与中性各自的头身姿态/能量，持续慢变化并有内容提示重音。头先、身小幅跟随；不写手臂、眼睑、嘴形或布料。实际 mouthOpen 仍来自原播放链路，文字路径不虚构语音节拍。
3. `Live2DCanvas.vue` 把整轮姿态时间与新提示的短重音时间分开。换情绪不反复重置整轮运动相位；完整动作结束后从最后显示姿态恢复，不使用动作开始前的旧姿态。身体角度纳入平滑交接。
4. 动作繁忙/冷却时仅保留最近一个内容动作，最多8秒有效期，结束后按原冷却接续。取消、换装/卸载、高优先级动作和回复结束均清理，不累计逐词动作队列、不循环重播素材。无槽位仍只用已支持表情/姿态，不猜动作。
5. 调试台「外观 → 陪伴与情绪演出」新增「回复头身灵动幅度」0–1.5，Hotaru 默认0.7、Hiyori默认0.9，独立保存/热更新。0收敛为安静情绪姿态，不关闭素材动作与口型。

## 自动与真实窗口证据

- 前端 `pnpm typecheck`、`pnpm build` 通过；构建仍有既有 song-demo 非module脚本提示。
- 12项诊断脚本通过：reply_feedback、limb_return、agent_reactions、avatar_expression_baseline、avatar_tts_waiting、avatar_listening_reaction、avatar_sentence_app、avatar_sentence_expression、gaze-handoff、companion_dynamics、physics_pose_order、outfits。补齐两项提取生产函数测试的缺失测试桩；末帧交接断言和手臂占用断言针对真实缺陷更新。
- [真实Hotaru画布受控试演](2026-12-03-reply-delivery-live.json)：以0.7幅度暂关完整素材来量动作间隙，入场3秒以后头X范围2.40°、头Y1.48°、头Z1.74°、身X1.04°、身Z0.74°。旧目标函数在固定口型、入场后头角度为常数、没有身体轨道。这是姿态变化范围对照，不是延迟/自然度评分。
- 同一试演中 Motion#22 播放期间收到思考提示，动作索引与释放时间保持；随后新的完整动作成功启动。高优先级占用拒绝低优先级，取消清空待演内容，物理姿态采样无错位；测试偏好已恢复。
- [真实普通聊天入口](2026-12-03-reply-delivery-real-performance.json)：通过聊天坞输入，两句自然回复经过现有 Agent 和 Fish 到 WebAudio。最终构建复验观察到79个实际speaking且reply active的采样，20个真实音频源启动，播放结束pending=0，回到idle、reply inactive，麦克风全程关闭。最终2160帧物理采样的输入错位数为0。没有人工听感/视觉自然度结论。
- 最终构建真实请求观察到文字约1.63秒、首音频消息约9.87秒（起算含测试UI准备；不是声学首音）。云端首音仍慢，保留该样本，不宣称演出改动降低TTS延迟。

## 用户可自然试验

无需工具名/控制词：问「今天完成了难题，夸夸我，再给我一些建议」；或「讲个先紧张、后来安心、最后开心的小故事」。观察完整动作的手臂是否能自然完成，以及动作间隙的头身变化。说话中单击桌宠检查用户动作优先；随后打断或换角色，确认旧表演不复活。

这些输入是观察用例，不保证模型逐字命中关键词或所有角色都有同一素材；已有分布式内容提示、句首情绪、自然语言与工具结果入口继续使用。Hiyori的本轮实际桌面观感、真人麦克风连续打断和衣装全组合尚未实测，不能用共享逻辑测试替代。

## 状态

仅重新构建并重载渲染页，未主动重启引擎。最终真实回复已结束、Hotaru空闲、麦克风关闭；未更改角色卡、TTS配置、模型资产或密钥。所有本轮改动未提交，之前换装/布料及其他工作区增量保留。
