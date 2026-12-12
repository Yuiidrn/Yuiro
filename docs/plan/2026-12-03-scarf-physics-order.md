# 衣装切换后：围巾/袖饰归位时序排查

## 场景与已确认原因

先完成同角色衣装切换，再检查动作结束回落时灰黑色缠手布料的错位。衣装功能与实机证据见 [换装与全部试演](2026-12-03-outfits-and-full-preview.md)。

Hotaru 日常模型的 physics3 配置中，PhysicsSetting22 由身体角度驱动 ParamStall1/2/3；PhysicsSetting23 由头部角度驱动 ParamStallFuwa1/2。袖口 ParamSodeFrill 系列也依赖头部/身体角度。因此不能把这些参数简单清零当作“复位”。

核对当前安装的 pixi-live2d-display Cubism4 更新顺序：动作 → 表情 → focus → natural movements → physics → pose → beforeModelUpdate → model.update。原画布在 beforeModelUpdate 写入自定义注视、回复姿态及回落值，处于 physics 之后；物理输入姿态与最终绘制姿态可能不一致。这是已确认的顺序缺陷，但不代表已证明所有布料异常都只有这一原因。

## 局部修复

新增 `shell/src/renderer/src/avatar/physicsPoseOrder.ts`，包装现有 updateNaturalMovements，在其执行后、physics.evaluate 前统一提交画布控制参数。原 beforeModelUpdate 仅保留一致性采样，不再覆盖这些姿态。模型卸载恢复包装，避免换装积累回调。不改 SDK 文件、不清空物理积分、不修改模型资产或强行锁死布料。

## 验证与限制

- `physics_pose_order_test.cjs` 验证自然运动 → 控制姿态 → 物理 → 绘制，以及卸载恢复和不支持阶段时显式拒绝。
- 真实桌宠依次播放 Motion#22/#40/#61 并取消回落，累计 1931 帧，物理前后被监测头身输入差异为 0；围巾/袖口输出为有限值。[数值证据](2026-12-03-scarf-pose-phase.json)。这不是所有动作、衣装、低帧率场景的视觉验收，也不把宽范围数值检查当作视觉正确性证明。
- 随后再次完成真实衣装、全部资源列表、暂停/恢复、停止所有权与跨角色拒绝回归，全部通过。[结果](2026-12-03-outfits-live.json)。
- limb_return、gaze-handoff、companion_dynamics 回归通过。前端类型检查与构建通过。

后续若仍有特定动作出现飞布，记录衣装路径、动作索引、是否取消/自然结束及切换前后参数，再区分素材曲线突变、低帧率物理步进和动作间姿态跨度。暂不扩大为物理系统重写。

本轮代码/证据仍未提交；原工作区其他功能改动保留。未主动重启引擎，壳加载过本轮构建；实际进程 PID 可能随外部开发操作变化，以端口与健康检查为准。
