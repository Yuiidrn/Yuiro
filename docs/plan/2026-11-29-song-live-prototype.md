# Hotaru 歌唱片段排演原型（2026-11-29）

## Goal / Scenario / Architecture Increment / Tests / DoD

- Goal：收藏喜欢的歌曲片段，以实际播放时钟同步当前Live2D素材、歌词与译文，先验证音画组合。
- Scenario：调试台选择Live模型、创建多个片段、选择自备音频/可选干声轨、配置副歌起止、动作和表情时间轴，反复手动点播。首版范围明确为**调试台左侧舞台排演**，没有将桌面角色或网易云客户端切换为歌唱播放器。
- Architecture Increment：复用AppearanceStudio/Live2DCanvas、原动作请求revision与取消机制；本地WebAudio缓冲播放与有界时间轴。没有新总Runtime，没有绕开AgentLoop执行工具，没有改云端TTS或系统播放器。
- Tests：时间轴纯函数测试+生产SongClipCard控制器编译执行测试；类型检查/构建。实际曲目音源与用户听感未验收。
- DoD：配置按角色+模型隔离；实际音频时钟到达排期点才发歌词/动作；停止、结束、隐藏、换模型、换片段和dispose可清理；旧准备/旧ended不得重启或清掉新播放；不把混音RMS称为精确音素口型。

## 官方曲目检索

millsage官方资料明确汐見蛍为Key.&Vo.：
https://bang-dream.com/artist/millsage/
https://bang-dream-on.bushimo.jp/character/millsage/

截至2026-11-29，官方发行索引能查到原创曲《起死開戦》《カーネーションの咲く日に》《everscape》《鳴らす》《Odd Dice》，当日新闻另列《反照は背理》；翻唱索引有《Stellar Stellar》《青のすみか》《unravel》。不将翻唱标为原创，也没有据此推断每段录音的具体声部/素材匹配度。

- 官方发行索引：https://bang-dream.com/discographies/?artist=millsage
- 首单曲目表（鳴らす、カーネーションの咲く日に及伴奏版）：https://bang-dream.com/discographies/4216/
- 官方新闻（含2026-11-29新曲）：https://bang-dream.com/news/?artist=millsage
- 官方音乐商店首单：https://bushiroad-store.com/collections/bang-dream/products/2000305457514

部分官网页面直接抓取返回404，本次依据可检索的官方索引核对，不声称成功取得音轨。未下载歌曲、歌词全文或嵌入受限平台音源；用户自行选择已有音频，不使用克隆音色重唱替代原唱。

## 本地资源证据

完整清单：[song-assets.json](2026-11-29-song-assets.json)。五套模型moc版本字节均为5（只验证文件头，不冒充当前Core实机加载测试）。

- `016_casual_spring_01` / `016_live_01`：各67段，Motion#49–51为sing方向变体。
- `016_live-mode_live_01`及low：各9段，适合优先排演的原作者Live动作序列：

| 索引 | 文件 | Meta时长 |
|---|---|---:|
| Motion#0 | mtn_action_01 | 4.983s |
| Motion#1 | mtn_finish_01 | 3.983s |
| Motion#2 | mtn_idle_01 | 3.983s |
| Motion#3–5 | mtn_play01_01/02/03 | 各10.65s |
| Motion#6–8 | mtn_play02_01/02/03 | 各10.65s |

9段Meta.Loop均为false。两套live-mode模型都没有独立expression文件，但声明了ParamMouthOpenY口型组；表情暂随原动作变化。live_01则有46个独立表情。不能把casual的表情名直接套给live-mode。名称只证明存在Live演奏素材，不等于已证明键盘每个按键与音符对应。本版原速播放、明确编排下一段，不改身体网格、不用日常模型的49号索引套到只有9段的Live模型上，也不随机拼接假装精确演奏。

## 已实现的配置与播放

入口：调试台 → 外观 → 歌曲片段。左侧既有预览模型作为排演舞台；选择模型仅预览，不自动改当前角色卡。

- 新增/命名/删除多个片段，起止秒数与音量。
- 角色ID+模型路径分域保存片段元数据。音频仅缓存在本窗口，重开或换片段需重新选文件；未把音频base64塞入localStorage/仓库。
- 可选同起点干声轨，仅作口型分析，静音接入同一AudioContext，不双重播放。没有干声则混音RMS近似，乐器会误开口，界面明确说明。
- 简单表单添加歌词、中文译文、动作/表情时刻；高级JSON可编辑完整时间轴。动作与表情来自当前模型清单，歌曲时间单位为原始音频秒数。
- 裁切起点接管之前最近歌词/动作/表情，卡帧后合并最新状态，不快速补播一串过期动作。
- 先异步准备模型资源，再resume用户手势下的AudioContext，使用同一currentTime排期片段；只有真实时钟到达后才呈现初始cue。不用TTS完成/墙钟setTimeout预测口型。
- 左侧停止/复位与卡片停止都停音频、清RAF、口型归0；换片段/角色/模型、窗口隐藏、卸载回收节点/AudioContext。准备期间取消与旧onended由epoch隔离。
- 当前桌宠presence非idle时拒绝开始；排演期间收到同源状态中的新交互会停止排演。此为预览级让位保护，不是已完成的跨进程演出Session/权限/播放归属仲裁。
- 单文件20MB、解码结果最多24M采样/10分钟，单片段最多180秒、时间轴300项。不在录音/TTS主进程导入新推理组件。

### Live模型时间轴示例

先选择`016_live-mode_live_01`，以下示例**不附歌曲/歌词**，请按音频实际节拍手工调整：

```json
[
  {"at":0,"motion":"Motion","index":0},
  {"at":4.983,"motion":"Motion","index":3},
  {"at":15.633,"motion":"Motion","index":6},
  {"at":26.283,"motion":"Motion","index":1}
]
```

如歌曲的高潮从90秒开始，应把这些时刻平移到90秒附近，设置片段起止并添加用户自备歌词/译文。只是演出排布模板，不代表这些动作已经与某首歌完美同步。

## 验证结果与限制

- `node scripts/diag/song_clip_test.cjs`：模型资源校验、裁切起点快照、时间排序/追赶合并、时长边界通过。
- `node scripts/diag/song_player_test.cjs`：执行生产组件控制器，模拟AudioContext时钟/节点，验证首个cue不提前、裁切offset/duration、RMS输出、停止、准备中取消、旧ended隔离、交互让位、context关闭。不是扬声器、真歌曲或真实Live模型演出验收。
- `pnpm typecheck`、`pnpm build`通过（最终结果以工具执行记录为准）。
- 当前已有Electron实例没有远程调试端口，未另开重叠桌宠或杀掉用户窗口；本轮没有真实歌曲音轨，未声称实机音画同步/主观效果完成。
- 本轮改动保留工作区已有未提交的11月26–29日其他开发；未提交Git，未改角色卡/歌曲平台配置。

## 歌词分析/翻译/口型增强评估

建议**导入时离线预处理、播放时只读时间轴**，不把云端分析放到每次播放关键路径：

1. 用户自备日语歌词+音频，优先分离或提供干声，分句后强制对齐，导出原文start/end；译文挂同一行，不用中文翻译音节驱动日语口型。
2. WhisperX原项目提供词级对齐，但日语需语言专用模型，音乐背景会影响准确度，不能把通用ASR时间戳当作歌唱已校准。参考：https://github.com/m-bain/whisperX 和 https://github.com/m-bain/whisperX/issues/344 。未安装/运行，本机效果待测。
3. 国内云端可评估百炼**文件转写**的时间戳能力；实时Qwen-ASR接口并不都提供句/词时间戳，不能只因为是ASR就接上。官方说明：https://help.aliyun.com/en/model-studio/non-realtime-speech-recognition-user-guide 、https://help.aliyun.com/en/model-studio/real-time-speech-recognition-user-guide 。自动识别≠固定歌词强制对齐，需同段音频对照评估，上传前让用户显式选择。
4. 行/词时间戳只解决歌词位置，不自动产生准确a/i/u/e/o嘴形。先审计Live模型实际口型参数，只有支持的维度才映射日语音素；无相应参数保留可靠的开合嘴。
5. 键盘动作使用原素材事件/乐句段落编排；没有指法/琴键绑定时不承诺逐音符演奏。后续可增加拍点/强弱与表情层，但必须保持动作/口型参数所有权与优先级。

## 后续可执行增量

- LRC/双语字幕导入、时间轴可视化拖拽、音频持久化文件引用及缺失重连。
- 用用户指定的一首歌、两段片段实测，记录实际口型/动作cue偏差与换角/停止结果；无凭据不编造完成状态。
- 经真实验证后把排演配置接入当前桌面Avatar/音频队列，绑定角色revision、Session/Generation、显式播放器归属与聊天抢占；不能简单从调试台向所有窗口广播动作。
## 桌面歌曲片段浮窗增量

悬浮岛右列首位采用茉莉线条图标。片段列表采用独立浮窗，严格放在模型右侧并避让已有浮窗。可用空间不足时隐藏，位置变化后重新计算。调试台「UI」可实时微调横向间距和竖向偏移。「外观 → 歌曲片段」可上传单曲封面或为当前舞台设置专辑封面。封面裁成有大小上限的方形 JPEG，随本地配置保存。

新版桌宠实测右列顺序、茉莉图标、右侧几何不重叠与合成封面渲染。验证后恢复原片段配置，未播放音频。类型检查、构建和浮窗／演出诊断通过。
