# 动作末帧滞留与共同生命周期回落

目标：检索完成招手及其他短动作结束后自然回落，覆盖取消、替换、待机与手动预览；不改口型、眼睛和表情所有权。

已确认机制：Cubism update在动作更新后saveParameters、绘制后loadParameters。原回落只处理头部/眼球，停止动作并不会重置保存的手臂/手掌/躯干参数，可能一直保持末帧。

改动：新增avatar/limbReturn.ts，按模型参数默认值建立肢体/躯干目标，在afterMotionUpdate且saveParameters之前平滑写入。新SDK动作接管时暂停/取消回落，旧角色卸载清空；表情和口型仍在原顺序处理，非肢体物理参数不重置。

统一stopModelMotion覆盖停止、取消、待机被说话接管、反馈切换和固定待机变更；自然motionFinish也启动回落。待机新增真实时长后的有归属结束计时，避免Loop素材越过停顿持续循环；快捷键动作预览改走统一applyAvatarIntent获得完成和超时兜底。没有重写Avatar Runtime或编辑资源文件。

实测与边界：

- Hotaru Motion#4自然完成：动作中手臂参数有明显变化，最终采集值回到播放前，结束状态motion空/until0。原始阶段样本见2026-11-27-limb-return-live.json。
- 取消、动作替换、直接试播：最大手臂/手掌绝对差值分别0.000868、0.000998、0.003181，见2026-11-27-limb-lifecycle-live.json。单位为各模型参数自身单位，不能当百分比。
- Hiyori Idle#6（Loop=true）：按时结束，回落后最大差值0.000977，见2026-11-27-hiyori-loop-return-live.json。Hiyori共有13个Loop=true素材，未逐一实播全部资源。
- 随机待机会干扰“前后同姿态”的比较，首次未隔离的取消比较无效；随后临时关闭随机待机后重测，结束恢复原偏好。最终恢复Hotaru，不采音、不请求LLM/TTS。
- limb_return_test.cjs验证平滑、不跳变、SDK保存后持续收敛、新动作所有权、卸载清理、非肢体参数不变；gaze-handoff-test.cjs、agent_reactions_test.cjs通过。前端typecheck/build和diff检查通过。

不是所有自定义参数都能靠命名自动识别：未知肢体ID、特殊资产有意保留姿势、表情本身控制手臂等仍需单独资源映射和验收。没有宣称所有动作/所有资源已穷尽验证。

此轮为前一提交2982787之后的新修复，保留未提交。
