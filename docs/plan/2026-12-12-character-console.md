# 角色表盘与调试台 · 2026-12-12

从设置入口进入总览，先看到角色、时间、运行状态和四项自检。点表盘右下角放大，用 Esc 返回。日志和视觉等原有页面仍能直接打开。

## 设计取舍

- **Hotaru**　参考 [millsage 乐队页](https://bang-dream.com/artist/millsage/)、[汐見 蛍档案](https://bang-dream.com/artist/millsage/shiomi-hotaru/) 与 [Our Notes 角色页](https://bang-dream-on.bushimo.jp/character/millsage/shiomi-hotaru/)。把键盘与主唱的身份放在姓名上方，秒刻度借用琴键的节奏。主视觉用白色花瓣、浅紫阴影和黑发卡。按本次设计要求，用茉莉做花标和衣料细节，将腿饰的荆条转为衣肩刺绣和姓名下的细线。
- **Hiyori**　保留项目里 Hiyori 的双马尾、发夹和校服。参考 [Vedal AI](https://vedal.ai/) 与 [Neuro 社区站](https://neurosama.dev/) 的直播和音乐主题，用像素心、音量格、小海龟和粉蓝配色，标题改用圆体。
- **表盘**　对照 [初音未来联名腕表](https://www.super-groupies.com/feature/miku_07_watch) 和 [Mond 桌面时钟](https://github.com/danielcrumpler/Mond)，把装饰集中到刻度、选中标记与分隔线。时分、日期和姓名均为实时排版，插画与字体随应用加载。
- **导航与动效**　参考 [Project SEKAI 三周年界面更新](https://pjsekai.sega.jp/3rd/update/index.html)、[重构访谈](https://gamemakers.jp/article/2024_05_09_65192/) 和 [Persona 3 Reload 菜单设计访谈](https://personacentral.com/p3r-interview-menu-ui/)。两套主题共用导航位置。星光响应指针，按钮和页面切换提供短反馈，遵循系统减少动态效果偏好。

## 日常操作与边界

- 总览以外的入口分为角色、互动与记忆、系统与调试。最后一组默认折叠。原生后端隐藏守护进程参数，低频的轮廓诊断、功能岛微调按需展开。没有删除已有配置数据。
- ⌘ K 或 Ctrl K 可搜中文名、别名和配置键。命中字段后展开对应面板并聚焦。搜索不索引实际配置值。
- 调试台按引擎确认的角色标识切换插画、字体、图案及明暗偏好。气泡换肤不切换角色。表单跟随角色和版本，拒绝迟到的旧角色保存结果。设备、权限等全局设置仍沿用引擎的共享范围。
- [导航目录](../../shell/src/renderer/src/dev/configCatalog.ts) 与 [主题映射](../../shell/src/renderer/src/dev/consoleTheme.ts) 分开维护。本次仅调整调试台和相关样式，未改动引擎协议。

## 验收

| 范围 | 结果 |
| --- | --- |
| 720 × 492 内容区，暗色及减少动态效果 | 两个角色各 17 页未发现横向溢出 |
| 表单、切换和搜索 | 多卡草稿、切换取消和失败、双向切换、精确搜索及焦点通过 |
| Electron 成品 | 本地插画、字体、全窗表盘、明暗隔离通过。HTTP 使用模拟响应，未实测麦克风、摄像头和在线推理 |
| 工程检查 | 类型检查、构建、外观与语音设置脚本通过，角色卡、调试接口与语言风格相关引擎测试 51 项通过 |

在仓库根目录执行以下命令可复测核心路径。设置环境变量 `YUIRO_CONSOLE_SHOTS` 可以让 Electron 测试保存预览图。

```sh
node scripts/diag/dev_form_drafts_test.cjs
node scripts/diag/appearance_studio_scheduler_test.cjs
node scripts/diag/speech_settings_signal_test.cjs
node scripts/diag/ui_appearance_test.cjs
(cd shell && pnpm typecheck && pnpm build && pnpm exec electron ../scripts/diag/dev_console_smoke.cjs)
(cd engine && ../.venv/bin/python -m pytest tests/test_character_cards.py tests/test_debug_api_panels.py tests/test_persona_language_style.py -q)
```
