# 角色资源隔离与桌宠对白 · 2026-12-12

在「桌宠界面 → 气泡与卡片」选择头顶、左侧或右侧。点击“重播”即可在当前模型旁预览。⌘ K 或 Ctrl K 搜索“头顶”“逐字”也能到达。新偏好默认头顶逐字显示，旧版左右位置和自定义尺寸继续使用。位置、速度和面板尺寸仍是共享偏好，默认皮肤跟随当前角色。

## 角色资源

- [角色资源校验](../../shell/src/shared/roleModels.ts)供桌宠、外观和场景预览使用。内置模型按角色归属过滤，自定义资源只接受角色卡指定或当前角色导入登记的条目。无归属的磁盘文件不列入可选资源。
- [外观页](../../shell/src/renderer/src/dev/appearanceModels.ts)绑定挂载时的角色和修订号。切换期间卸载旧舞台，过期扫描、清单和缩略图不能重新成为候选。沿用同角色衣装兼容检查，错误缓存回退到主模型。

## 对话呈现

- 参考 [Ren’Py 气泡](https://www.renpy.org/doc/html/bubble.html) 和 [Blambot 漫画排字](https://blambot.com/pages/comic-book-grammar-tradition)，用尖角表示说话人。Hotaru 日常服在右上角佩戴双发卡，上夹约 −38°，下夹近水平。演出服与两套键盘舞台模型在右上角佩戴白茉莉，左下沿搭一枝荆条。两套衣装共用正文宽度，换装时仅饰件交替淡入淡出。Hiyori 保留像素心与节拍。纹样随实际衣装变化，换装不重置回复进度。
- 选「随角色」时，Hotaru 使用纯白，Hiyori 使用奶黄白。日间纯白气泡用单色白底、浅灰下沿与柔和投影，夜间保留深色模式。也可在预览旁手选纯白、墨绿、奶黄白、雾紫或粉蓝。手选配色按角色保存，沿用旧版手选值作为初值。调试台顶栏的双色圆点单独切换该角色的调试台配色。
- 底部与左右侧尖角都用圆弧收尾。旧版 22 px 默认长度首次加载改为 10 px，早期隐藏的 48 px 预设一并升级。其他自定义长度及关闭状态沿用原值。
- 参考 [Floating UI 箭头定位](https://floating-ui.com/docs/arrow)，[窗口与预览共用定位](../../shell/src/main/detachedLayout.ts)。先根据已有轮廓遮罩和屏幕工作区选方向，再按实测宽高计算尖角。头顶向上展开，空间不足时退到侧面。侧向对齐模型的口部标定高度，未使用逐帧嘴部追踪。侧向固定模式允许手动移出屏幕。
- 参考 [Ren’Py 文字速度](https://www.renpy.org/doc/html/preferences.html) 和 [Naninovel 文字呈现](https://naninovel.com/guide/text-printers)，[逐字组件](../../shell/src/renderer/src/composables/useReplyReveal.ts)在清洗过的 Markdown 文本节点上按字素显示，标点停顿，长文加速。默认每秒 26 字，可调 8–60 字或整句显示。点击正文、聚焦后按回车或空格可补全。系统减少动态效果时直接显示全文。
- 桌宠窗口保持回复与语音的所有权。独立窗口按回复标识接续分句，播放结束补齐文字，收到打断或角色切换时清掉旧任务。未修改引擎事件或真实配置。

## 验收

使用本地 Live2D 资源、模拟引擎和临时偏好。两个方向切换覆盖七个外观入口、旧扫描延迟返回、错误衣装缓存和同角色换装。Hotaru 有五个内置候选，Hiyori 只有一个。两轮共检查 84 次资源请求、36 次模型检查及换装调用，未发现跨角色资源。两角色均跑过三种方向、分句追加、面板重新挂载、减少动态效果及 720 × 492 窄窗口。

Electron 离屏测试加载实际构建的渲染器和 preload。头顶气泡从 112 × 77 增长到 244 × 101，底部中心保持不动。左右换侧、贴边回退、点击补齐、打断清场、长文滚动和链接清洗均通过。未连接真实麦克风、在线推理或音乐账号。

```sh
node scripts/diag/appearance_studio_scheduler_test.cjs
node scripts/diag/expression_requests_test.cjs
node scripts/diag/c0_frontend_test.cjs
node scripts/diag/ui_appearance_test.cjs
node scripts/diag/detached_frontend_test.cjs
node scripts/diag/dev_form_drafts_test.cjs
cd shell
pnpm typecheck && pnpm build
pnpm exec electron ../scripts/diag/reply_window_smoke.cjs
pnpm exec electron ../scripts/diag/dev_console_smoke.cjs
```

## 2026-12-13 桌宠界面即时保存

- 气泡、卡片、聊天坞和演出浮窗的数值框在输入有效数字时同步偏好。允许先清空或输入负号，编辑结束后才处理越界值。
- 窗口高度输入有效值时提交。布局滑杆按帧预览，松手、换页或关闭时提交，停止输入 150 毫秒后也会保存。主进程回读只更新最新一次输入，重新加载桌宠时同步已保存的尺寸、缩放和偏移。
- 用临时 Electron 会话打开调试台与回复窗。字号从 15 改到 22，未失焦就能在回复窗中读到 22 px。最大宽度 281、窗口高度 680、模型缩放 0.9 经切页、重载验证。另在临时数据目录验证主进程构建产物的布局写入、重新读取和写入失败分支。
