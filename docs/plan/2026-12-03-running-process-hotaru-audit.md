# 当前进程观测与Hotaru资源完整性检查

本轮只读检查进程、日志、资源和公开上游页面，没有重启、停止、下载覆盖模型或改变角色配置。

## 当前运行情况

引擎监听8200（PID59420），/health返回200；PID65692是其父级venv启动器，不是第二个独立引擎。Electron主进程PID61216已运行，当前没有9222/9233或其他该主进程监听的CDP端口。shell_dev.out.log仍有真实动作和拖动日志。

现进程可以直接查引擎API、主/渲染转发日志；源码也已注册F12打开独立DevTools，因此手动开发者工具不要求重启。仅要建立外部CDP自动化连接时，需要下次启动壳时加入remote-debugging-port，或者已有进程内调试桥；本次没有这样的桥，不声称已经读取其DOM/逐帧状态。引擎不需要为此重启。

## 本地资源盘点

| 目录 | model3登记动作 | 独立表情 |
|---|---:|---:|
| 016_casual_spring_01 | 67 | 46 |
| 016_live_01 | 67 | 46 |
| 016_child_casual_spring_01_still | 3 | 10 |
| 016_live-mode_live_01 | 9 | 0 |
| 016_live-mode_live_01_low | 9 | 0 |

五套均无磁盘存在但model3漏登记的motion3/exp3文件；已登记动作、表情、moc、纹理无缺文件。[逐套机器盘点](2026-12-03-hotaru-resource-audit.json)。155个动作条目和102个表情条目是各套合计，不代表全部互不重复。

## 可见/接线缺口

1. model_dict将Hotaru Live、Child、Live Mode、Live Mode Low设为hidden；主进程scanLive2dModels过滤这些条目，所以普通模型栏只显示日常Hotaru。歌曲栏目另外提供Live Mode入口，不能代表全部变体已展示。
2. 名称相同不等于动作可跨模型复用：casual/live动作文件名集合相同，但SHA256只有1/67相同；不应以“重复外观”为由将完整Live资源永久藏掉，更不能互换动作索引后声称效果一致。
3. 当前默认文件名推断对日常模型25/67个动作无语义映射，包括tear、cry、denial01/02、nervous、sad、smile01/02/03系列。46个表情均有默认分类。角色自定义映射另计，没有在本轮读取或改写私有角色卡。
4. AppearanceStudio手动动作列表直接枚举manifest.motions，默认每页12项，共6页；“Agent演出”是语义模板子集，不是完整动作清单。
5. 普通回复的手臂基姿保持会改变完整动作的可见幅度，这是近期防抽搐的执行策略，不能误判为缺了动作文件。完整资源应在独立手动预览中核对。

## 上游调查（2026-12-03）

- Haneoka日服/国际服公开目录里，汐見蛍均列出与本地相同五种模型，未发现可验证的第六套：<https://haneoka.com/jp/ja/live2d/>、<https://haneoka.com/intl/zh-TW/live2d/>。
- 日常/Live页面展示的动作系列与本地一致（22个C/L/R动作系列+tear），独立表情为同样系列：<https://haneoka.org/jp/en/live2d/016_casual_spring_01/>、<https://haneoka.org/jp/en/live2d/016_live_01/>。
- 演奏模型列出9个动作而无独立表情，与本地吻合：<https://haneoka.org/jp/en/live2d/016_live-mode_live_01/>。
- ournotes-player提供模型/剧情查看器与播放实现，不应被说成“已取得更全模型包”：<https://github.com/empty-sekai/ournotes-player>。
- 普通HTTP批量拉取页面被403拒绝，改用可读取的网页检索/页面内容核对；没有绕过访问限制、下载大包或进行上游二进制hash比对。因此不能证明本地就是游戏所有历史版本的全集。

## 下一步建议

优先开放“角色→外观变体”的分组选择，保留日常/演奏入口区别；同时展示“资源数、已映射、可预览、Agent可用、受限原因”。补齐25项映射前逐个看动作，不把哭泣、否认、紧张直接塞进通用积极单击池。之后再做上游manifest版本/hash对照，按Hotaru定向补增，不全量替换当前包。本轮是检查与调查，未实施上述UI/映射更改。
