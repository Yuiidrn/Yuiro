# 说话期表演的控制权与连续性

实现与数据见 [验收记录](../plan/2026-12-03-reply-delivery.md)。

症状「TTS时像被按下暂停」有两个不同来源：没有素材时使用的回复姿态只在入场短暂变化；有素材时，afterMotionUpdate中的肢体回落器因为talking=true，覆盖了刚由SDK写入的手臂。不能靠更多表情触发来修复这类控制权错误。

本轮沿用现有Canvas/IntentLease，把优先级落实到参数写入：完整素材拥有身体，低层肢体回落立即退让；没有素材时才运行独立回复轨道；高优先级动作仍能接管；口型保留真实播放输入，物理在统一姿态后计算。动作结束取实际显示末帧做交接，避免以旧目标制造脸部突转。

内容提示分为两层：表情可以即时更新，身体动作等待完整素材结束；只缓存最近意图，短有效期、取消清空。整轮运动时间连续，语义重音另有短包络。这样既保留情绪变化，也避免每个词都强切全身动作。没有按真实素材约束确认的参数/动作不启用。

参考 [AIRI控制插件](https://github.com/moeru-ai/airi/blob/main/packages/stage-ui-live2d/src/composables/live2d/motion-manager.ts) 的明确分工与平滑控制，以及 [Open-LLM-VTuber说话专用动作](https://github.com/orgs/Open-LLM-VTuber/discussions/258) 思路；Yuiro仍保留自己的帧阶段、SDK版本、取消与模型映射，独立实现。

受控诊断与真实链路各自记录：前者能隔离轨道与控制权，后者确认普通输入确实驱动真实音频期间表演。两者都不能证明主观自然度。最终构建真实首音频消息仍约9.87秒，演出丰富度与云端语音延迟须独立评价，不能互相冒充改善。

生产构建会把Vue setup局部变量封进闭包，旧诊断通过setupState.sendText查找入口会失效。本轮真实验收改走现有聊天坞DOM输入事件，并观察CDP网络消息、AudioBufferSourceNode排期、Canvas公开状态；不为测试暴露内部Agent或绕开正式消息入口。
