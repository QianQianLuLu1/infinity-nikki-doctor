# Nikki Doctor · 暖暖诊所

**简体中文** · [English](README.en.md)

> 让每一位搭配师，都能安心探索奇迹大陆。

暖暖诊所是一款面向《无限暖暖》Windows 玩家的非官方 AI Skill。它能帮你区分闪退、黑屏、无响应、加载停滞、掉帧、登录失败、掉线和高延迟，结合换装、拍照、家园等场景给出下一步建议。你也可以单独咨询画质、查看着色器缓存，或对比多轮复测。

**v0.13.0 已正式发布。** 本版新增月度健康趋势、反复异常回顾，以及修复前的耗时、难度和重启提示。

**[下载暖暖诊所 v0.13.0 通用包](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.13.0/infinity-nikki-doctor-0.13.0.zip)** · [发布说明与全部附件](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/tag/v0.13.0) · [从源码构建](CONTRIBUTING.md)

[v0.13.0 变更](CHANGELOG.md) · [67 份模拟报告](evidence/quality-review/README.md) · [单项修复预览](evidence/quality-review/repair-gpu.html) · [Windows 修复说明](infinity-nikki-doctor/references/windows_repairs.md)

**先试一遍**　可以直接对助手说“用暖暖诊所带我一步步排查”。支持选项的助手会让你点选，也能用文字回答。或在本地打开[离线图文向导](infinity-nikki-doctor/assets/guide.html)，可选故障排查、画质、缓存、更新体检、健康档案或修复与复测，填完后预览并复制到对话。向导本身无需 Python，不读取电脑、不上传答案。若在 GitHub 查看，请先下载 HTML。

## 30 秒开始

1. 直接对助手说“用暖暖诊所帮我排查”。
2. 提供**现象、大概时间、游戏场景和已做尝试**。截图、日志和监测表格可以稍后再补。
3. 先看只读报告，再决定是否做任何修复或复测。

### 首次最少提供什么

只凭这些信息就可以开始，缺少的内容会由助手继续询问。你会得到原因判断、证据来源、还缺什么、下一步建议，以及可选的 HTML 或 Markdown 报告。报告、健康档案和恢复记录分享前请先遮盖账号、用户名、路径和其他个人信息。

| 暖暖诊所可以做什么 | 你需要确认什么 | 当前边界 |
| --- | --- | --- |
| 只读分析闪退、卡顿、网络和设备记录，提供画质建议和复测对比 | 每项 Windows 修复单独确认，缓存清理和恢复需要预览后再次确认 | 主要支持 Windows PC，需要 Python 3.10+、PowerShell 和 CIM；缺少条件时可继续对话排查 |
| 生成离线报告，按需开启本机脱敏健康档案 | 健康档案默认关闭，清除档案需单独确认 | 不读取转储内存，不接触反作弊和核心游戏资源，不主动探测游戏服务器 |
| 依据官方资料、本机证据和本人复测记录给出判断 | 联网核验、安装组件和系统修复会提前说明并单独确认 | 诊断不能保证一次找到根因，也不能保证固定达到 60 帧 |

## 安装与第一次使用

在玩游戏的 **Windows 电脑**上，直接让支持本地 Skill 的 AI 助手安装或导入暖暖诊所。读取本机需要 Python 3.10+、Windows PowerShell 和 CIM，只用 Python 标准库。助手会先查找可用的 Python。缺少本地运行条件时，助手会说明未执行的检查，也可以在你同意后从官方渠道准备当前用户的 Python 环境并重新检测，或继续根据你的描述和自愿提供的脱敏读数在对话中排查。ZIP 不附带 Python 或独立程序。

1. 优先使用上方的通用包。如果平台要求顶层版本号和中英文展示信息，请使用 [v0.13.0 平台包](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.13.0/infinity-nikki-doctor-0.13.0-marketplace.zip)。两个包的诊断功能相同，选一个即可。让助手完成安装或导入，不需要手动复制 Skill 文件夹。
2. 按助手的说明启用 Skill，新建对话。告诉它当时的场景、大概时间，以及后来发生了什么。

> 用暖暖诊所帮我看看。今晚 8 点左右传送到花愿镇时，游戏突然退回桌面，没有弹窗。先帮我查原因，给我一份报告。

它会按时间对照游戏日志和 Windows 事件，解释可能的原因。诊断只读取记录，收到报告后再决定要做哪些操作。

<details>
<summary>如何校验安装包，或检查 Python 是否可用？</summary>

将 [SHA256SUMS.txt](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.13.0/SHA256SUMS.txt) 与下载的 ZIP 放在同一文件夹。在该文件夹打开 PowerShell，运行以下命令。若下载的是平台包，请将第二条命令中的文件名换成 `infinity-nikki-doctor-0.13.0-marketplace.zip`。确认哈希值与清单中同名文件的值一致后再安装，字母大小写不影响比较。

```powershell
Get-Content -LiteralPath '.\SHA256SUMS.txt'
(Get-FileHash -LiteralPath '.\infinity-nikki-doctor-0.13.0.zip' -Algorithm SHA256).Hash
```

**环境预检**　助手会自动复用通过检查的 Python。自己检查时，在解压后的 `infinity-nikki-doctor` 目录运行以下命令。缺少 Python 时可让助手经你同意准备用户级环境并重新检测，也可直接选对话排查。若系统策略阻止运行，请保留当前策略。

```powershell
& "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -File ".\scripts\check_environment.ps1" -Player
```

省略 `-Player` 可查看 JSON 结果。`mode=local` 可用本机脚本，`conversation` 表示继续对话。解释器路径请留在本机。下文用 `python` 代表预检通过的解释器。如果它不在 PATH 中，可在 PowerShell 中用 `& "解释器的完整路径"` 替换 `python`。

</details>

## v0.13.0 的四项改进

| 你想知道什么 | 暖暖诊所会怎么做 |
|---|---|
| 调低阴影后，帧率真的更稳了吗？ | [离线向导](infinity-nikki-doctor/assets/guide.html)可分别填写调整前后读数的来源、记录时长和有效样本数。不确定的可以留空。只有两张截图时并列展示读数，判断持续变化需要两段监测记录。 |
| 这几个月闪退和掉帧有变化吗？ | [健康档案](evidence/quality-review/health-history.html)按月展示闪退次数和复测结果。帧率、显存按设备、驱动、版本、场景和测量条件分组。至少两个月可比才画趋势，其余只列读数。缺测月份留空。 |
| 最近是不是总在同一处闪退？ | 主动开启档案后，近 30 天同类异常至少 2 次，查看档案时可见次数、时间和重复场景。常规诊断遇到新的同类故障时也会简短提醒。同一次故障只计一次，次数本身不能说明原因。 |
| 修复要多久，要重启电脑吗？ | [Windows 单项修复与撤销](evidence/quality-review/repair-gpu.html)、[缓存清理与恢复](evidence/quality-review/cache-only.html)在确认前说明预计耗时、操作难度，以及是否需要重开游戏或重启电脑。缓存预览无需退出，写入前须退出游戏和启动器。 |

## v0.12.0 起支持的功能

| 想做什么 | 可以直接告诉助手 | 你会看到什么 |
|---|---|---|
| 逐项调画质 | 我在家园建造时想稳住 60 帧，先调哪项？这是调整前后两段记录。 | [8 项设置的顺序和取舍](evidence/quality-review/quality-home.html)，以及[帧率、显存等实测变化](evidence/quality-review/quality-trial.html)。由你在游戏内调整。 |
| 留下长期记录 | 帮我开启本机健康档案。以后我想回看近 30 天的情况。 | [本机时间线](evidence/quality-review/health-history.html)，包括有明确时间的闪退、改动、版本和读数。 |
| 检查游戏更新 | 我刚更新过游戏，帮我做个体检。 | [只读体检](evidence/quality-review/update-check.html)逐项核对版本、电脑配置、驱动、画质、公告和历史表现。未确认的版本保留未知。 |
| 跟进修复 | 上次修复进行到哪一步了？先看看能不能恢复原设置。 | [操作进度、核验和复测](evidence/quality-review/repair-recovery.html)分别说明，撤销前会重新核对目标并等你确认。 |

**档案默认关闭。** 开启后，每次使用会在 `%LOCALAPPDATA%\NikkiDoctor\HealthHistory` 自动保留最近 12 个月的脱敏摘要。可以说“这次跳过档案”“暂停记录”“恢复记录”“查看档案”或“预览清除范围”。清除须单独确认，保留当前开关、手动导出、画质方案和恢复备份。档案是本地明文文件，分享前请复核。见[档案管理说明](infinity-nikki-doctor/references/health_history.md)。

[下次使用](evidence/quality-review/next-visit.html)时，已开启的档案可提醒上次待核验或待复测的事项。可以推迟 7 天或不再提醒。常规诊断或画质咨询发现已确认的版本变化时，也会附上只读体检。没有后台监控。尚未开启档案也可以直接要求体检。

## 可以这样问

| 你想做什么 | 试着这样说 | 你会得到什么 |
| --- | --- | --- |
| 记不清时间 | 昨晚退了好几次，让我选是哪一次。 | [按时间挑选故障](evidence/quality-review/incidents.html)，也可以选“都不是”。 |
| 查看两套画质 | 帮我列出已保存的方案，比较「周末拍照」和「日常跑图」。 | [查看逐项差异](evidence/quality-review/quality-profiles.html)，我在游戏里自己调。 |
| 对照丢包与掉帧 | 我有一段延迟、帧率和丢包率记录。闪退前的波动明显吗？ | [按故障时间读表](evidence/quality-review/packet-loss.html)，不需要新发网络请求。 |
| 核对具体场景 | 3.0 传送后一直卡在加载，我可以先检查哪里？ | 核对[资源管理入口](evidence/quality-review/scene-resources.html)，按版本和操作区分功能提示、维护和历史修复。 |
| 分辨网络卡还是画面卡 | 我有游戏里显示的延迟和帧率截图，能一起看吗？ | [按时间对齐延迟和帧率](evidence/quality-review/ping-fps.html)。一张截图只说明当时的情况。 |
| 看报错截图 | 帮我看下这个报错，资源我已经校验过了。 | 支持看图的助手可识别 [报错线索](evidence/quality-review/screenshot.html)，保留已尝试项目，不从截图直接认定根因。请先遮住账号、路径和验证码。 |
| 只校验游戏 | 我用的是 Steam 版，请帮我校验游戏完整性。 | 先核对游戏、空间和渠道，按一张卡单独确认。能控制界面的助手可协助在客户端完成校验。 |
| 想恢复原设置 | 请帮我恢复上次更改的显卡偏好。 | 从本机恢复记录核对原目标与当前值，预览后按项撤销。 |
| 笔记本越玩越卡 | 帮我看看有没有用错显卡。我还有温度和功耗记录。 | [只读核对供电、节能和显卡](evidence/quality-review/notebook.html)，区分检查时与故障时的状态。 |
| 更新前后对比 | 我选了更新前后的两份脱敏摘要，只对比这两个文件。 | [对照版本与复测条件](evidence/quality-review/versions.html)，不重新检查电脑。 |
| 生成求助文字 | 我要去玩家群里问问，帮我整理简短的求助内容。 | [预览和复制](evidence/quality-review/share.html)，默认社群版，另可展开客服版。 |
| 排查闪退或卡住 | 昨天换装时窗口无响应，五分钟后恢复了，能查到原因吗？ | 区分闪退、黑屏、无响应和加载停滞，列出当时的记录和还缺的线索。 |
| 看掉帧和卡顿 | 进家园摆家具后还能操作，但经常从 60 帧掉到 40 帧。我有 HWiNFO 和 PresentMon 表格。 | 分开看负载和逐帧数据，标出可对齐的异常时刻，优先给一项可恢复的验证建议。 |
| 调整画质 | 我用 2560×1440 的显示器，想保留裙子的纹理，也想尽量跑到 60 帧。 | 按设备和目标给出具体设置，说明先调哪一项、会影响哪些细节。 |
| 管理着色器缓存 | 只看 DirectX 着色器缓存占了多少空间，先别清理。 | 查看文件数量和大小。需要清理或从备份恢复时，可以再单独提出。 |
| 排查掉线 | 国际服掉线后回到登录页，能先看本机记录吗？ | 核对同时段无线断开和官网解析超时记录。[查看掉线报告](evidence/quality-review/disconnect.html) |
| 查看温度变化 | 我有传感器导出的表格，卡顿时温度和频率有什么变化？ | 看同一时段的温度、频率和功耗，标出读数不足的部分。[查看温度示例](evidence/quality-review/thermal.html) |
| 回顾个人记录 | 对照我选的两份脱敏摘要，看看以前在同一场景试过哪些方法。 | 展示以往改动和结果，包括没有改善的记录。[查看个人记录样例](evidence/quality-review/cases.html) |
| 对比复测结果 | 对比我选的上次摘要。关掉悬浮窗后，同一个传送点试了三次，半小时没再闪退。 | 对照各轮的场景、版本、改动和新记录，说明问题是否再次出现，以及还需要观察什么。 |

选择画质时可以指定 [拍照](evidence/quality-review/quality-photo.html)、[换装](evidence/quality-review/quality-wardrobe.html)、[大世界](evidence/quality-review/quality-world.html) 或 [家园](evidence/quality-review/quality-home.html)。如果更怕卡顿和闪退，可以先看 [稳定性优先](evidence/quality-review/quality-stable.html) 的建议。建议不会自动改写配置。

## 怎么保留多套画质？

先让助手推荐拍照或跑图设置，再说“把这套保存为周末拍照”。以后可以要求列出、调出、比较或删除方案。助手只在你明确要求时保存到本机 `%LOCALAPPDATA%\NikkiDoctor\QualityProfiles`，覆盖同名方案和删除前会再次确认。方案含名称、时间、目标、设置和简要硬件信息。请避免用姓名或账号命名。

[切换查看或比较](evidence/quality-review/quality-profiles.html)只展示建议。先记下原值，再到游戏内「设置 → 图像」逐项调整。需要核对新电脑或新分辨率时可以单独提出。[查看方案管理说明](infinity-nikki-doctor/references/quality_profiles.md)

## 看一份诊断报告

HTML 报告的**普通模式**先讲原因、依据和不确定的地方，再列出 AI 可以帮你做的事和需要你操作的步骤。切换到**专业模式**，可以核对时间线、错误码、设备信息和日志摘录。

[浏览 67 份样例报告](evidence/quality-review/README.md)。所有样例都使用模拟诊断数据。报告中的分步图示配合操作卡阅读，展开可查注意事项、核对方法和恢复方式。从索引里选择感兴趣的场景，在 GitHub 文件页点击 **Download raw file** 下载 HTML，再用浏览器离线打开。

普通模式下展开「填写复测反馈」，选择实际做过的改动，填写场景、本地开始时间、时长、次数和结果。确认无误后复制到对话。[只用反馈比较](evidence/quality-review/feedback.html)时，助手不会重新检查电脑。页面不自动保存或发送。尚未复测也能说明进度。

### 看懂运行趋势

- [家园掉帧样例](evidence/quality-review/performance.html)展示帧率和显卡负载。红色虚线标明可对应的故障时刻。前后各 30 秒分开解释，无法对应的读数只作背景。
- [英文逐帧样例](evidence/quality-review/frames-en.html)展示显示帧、应用帧间隔、1% Low 和长帧。Windows 自带计数器只看系统负载。逐帧数据需导入记录。温度和功耗可从现有文件导入，也可单独批准读取已开启的 LibreHardwareMonitor 或 OpenHardwareMonitor。无需另装软件。
- [丢包率与延迟](evidence/quality-review/packet-loss.html)按时间和帧率对照。相邻延迟差值反映读数的波动。没有丢包率记录时显示未测量，不能从高延迟或采样空缺推算。
- 仅导入你指定的本地 CSV 或 JSON。也可在对话里提供隐去个人信息的截图和文字。助手会核对读数来源、时间和单位，说明哪些数据能对应到故障时刻。

## 哪些操作需要我确认？

初次诊断默认只读，不启动限时监测或清理缓存。以下是请助手代办时的确认方式。自己在 PowerShell 中运行脚本时，按下文的命令行说明操作。

- **普通检查的 A 项由 AI 协助。** 核对清单后，在当前对话单独发送 `执行 A1`、`执行 A1、A3` 或 `执行全部 A 项`，以本轮实际编号为准。报告里的确认按钮只复制文字。你可以随时叫停，旧报告里的授权不会沿用。
- **每项 Windows 修复单独确认一次。** 助手会先展示目标、现值、影响、恢复方式、是否需要管理员权限和联网。可在对话卡片点选或直接回复 `执行 A1`。批量同意无效。
- **可帮你直接改哪些设置？** 有依据时可临时切换已有电源计划，设置单个游戏的显卡偏好，备份并重置明文用户画面设置，或改为系统管理虚拟内存。试用电源计划时请保持助手运行，到时它会尝试[恢复原计划](evidence/quality-review/repair-restored.html)。若你另选了其他计划，会保留你的选择。若中途断电或助手被强制关闭，请核对当前计划和本机恢复记录。恢复记录位于 `%LOCALAPPDATA%\NikkiDoctor\Recovery`，请勿外发。
- **需要哪些额外能力？** 已确认 Windows 文件损坏时，可在管理员环境分开运行 DISM 和 SFC。能控制界面的助手还可通过官方客户端校验资源、协助安装微软 VC++ 或匹配的官方驱动，以及正常退出已确认冲突的一个应用。没有控制权限时会给出具体操作和复查方法。系统和安装操作不保证可一键撤销。
- **U 项由你操作。** 你决定如何保存工作、是否接受 UAC、如何选择安装选项、是否重启、何时进游戏复测。助手不会强行结束进程、改核心游戏资源、解码私有配置或接触反作弊。操作完成和故障消失分别核实。
- **官网连接检查默认关闭。** 先按区服核对本机记录。若要检查连接，核对[对应区服的官网](infinity-nikki-doctor/references/network_and_cases.md)，按本轮编号单独回复，如 `执行 A1`。助手会解析域名，地址通过检查才尝试一次 TCP 443 连接。不会打开网页，不能据此判断游戏内延迟。
- **限时监测。** 在对话中批准[本轮监测](evidence/quality-review/monitor.html)后，助手会观察约 120 秒系统负载。读取本机传感器时，需核对已运行的监测软件并单独批准该项。
- **只查看缓存时，无需退出游戏或启动器。** 预览会列出目录、文件数量、占用大小和预计备份空间，不改动缓存。
- **清理或恢复缓存要确认两次。** 第一次批准只允许预览。实际写入前请退出游戏和启动器。若预览时仍在运行或预检未通过，解决问题后重新预览。有文件可处理时，核对范围、备份位置和风险，再按当轮提示单独发送 `确认清理缓存 A1` 或 `确认恢复缓存 A1`。清理前会备份并校验，恢复时只补回缺失的文件。清理后首次进游戏时，重新编译着色器可能引起短暂卡顿。[查看缓存安全规则](infinity-nikki-doctor/references/m1_clean_safety.md)

> **如果出现蓝屏、整机意外重启、突然断电或严重硬件告警**，请先保存工作，暂停复测和压力测试，联系设备技术支持。

## 常见问题

**诊断会上传我的日志吗？**

诊断默认离线，HTML 报告和向导可离线使用。点击页底「关于」中的平台链接时，浏览器会在新标签页访问对应网站。链接不附带报告内容或向导答案。

单独批准的官网连接检查、客户端校验、获取安装包、签名核验和系统组件修复可能联网，相关服务能看到正常连接信息。工具不会上传诊断内容或自动提交工单。AI 助手可能联网查阅官方公告，对话内容和工具输出如何处理取决于你使用的助手及其隐私设置。分享前请检查报告的两种模式，遮盖账号、用户名、路径等个人信息，避免公开原始日志和转储文件。

**怎么复制求助内容？**

在普通模式下找到求助摘要。社群版只列现象、场景、简要配置、错误类别和尝试结果。需要联系客服时，展开客服版，核对时间、版本和已做的检查，再点复制。浏览器不允许读写剪贴板时，可手动复制选中的文字。是否发送由你决定。

**下一次还能接着查吗？**

可以。已开启档案时可选一条本人诊断继续复测。如果只想手动保留一次，告诉助手“这次请另存一份脱敏摘要”。摘要只保留设备型号、版本、时间、必要读数、错误类别和复测信息等，不含原始日志、图片、路径或操作授权。下一次由你指定这份 JSON 文件。同一问题最多保留首次诊断和最近 9 轮复测，旧版摘要仍能读取。[查看多轮复测示例](evidence/quality-review/retests.html)。

**能保证找到原因或稳定在 60 帧吗？**

日志不完整时，报告会说明能确认什么、还缺什么。画质建议是试用起点，实际帧率会随场景变化。排查时尽量一次只改一项，回到同一场景观察。若已有硬件监测记录，可提供隐去个人信息的相关读数，无需为了诊断安装监测软件。

**没有支持本地 Skill 的助手，也能用吗？**

可以在 PowerShell 中直接运行下面的脚本。脚本使用内置资料，未核验最新公告时会在报告中注明。对话中的追问和执行确认需要助手支持。

**如何分辨资料的可信度？**

- **官方资料**　核对[版本公告](evidence/quality-review/maintenance.html)、[驱动厂商说明](evidence/quality-review/driver.html)或微软、Epic 的文档，确认适用的版本、设备和触发条件。遇到新版本或资料超过 30 天未核验时，助手按需查官网。
- **本机证据**　说明故障当时有什么报错、读数和复测结果。仅凭缓存很大或后台有录屏程序，不能判断闪退原因。可另选最多 8 份[个人脱敏摘要](evidence/quality-review/cases.html)回顾以往尝试。只统计问题、确切版本和场景一致的单项复测，列出观察时长和结果，不自动扫描或上传，也不计入本轮复测。
- **技术推断**　说明哪些解释还需验证。优先采用适用的官方方案。缺少官方结论但有本次故障线索时，可先做一项低风险、可恢复的对照测试，了解目的、风险、恢复方法和判断标准。证据不足时会告诉你缺什么、怎么查。

助手不搜集或引用玩家帖。若你主动询问网上的某个方法，助手会对照官方资料和本机情况解释风险与证据缺口，不把偏方写进处理方案。

## PowerShell 命令行

在解压出的 `infinity-nikki-doctor` 文件夹里打开 PowerShell。按需选择命令，替换示例中的分辨率、时间、改动和复测结果。`$HOME` 指向你的用户目录。请在已有目录中使用新文件名，避开游戏、系统和缓存目录。

**1. 游戏无响应时，导出只读诊断报告**

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom app_hang --format html --output "$HOME\nikki-report.html"
```

**2. 单独咨询画质，在终端查看文字建议**

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --quality-goal balanced --resolution 2560x1440 --target-fps 60
```

也可以只选一行试试拍照建议或录入已核对的错误码。报错输入只接受已知标签，别填完整日志。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --quality-goal balanced --scenario photo --resolution 2560x1440 --target-fps 60
python -X utf8 -B .\scripts\run_diagnosis.py --symptom crash_in_play --error-code 0x887A0005 --frequency sometimes --tried verify_files
```

**3. 记录传送时的闪退，另存这一次的脱敏摘要**

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom crash_in_play --scenario teleport --summary-out "$HOME\nikki-first.json"
```

**4. 复测后，和第 3 步保存的摘要对比**

开始复测前，在 PowerShell 中记下带时区的开始时间。保留这个窗口，复测结束后在同一会话中运行对比命令。

```powershell
$testAt = Get-Date -Format o
```

以下命令二选一。第一条 `--feedback-for` 只用反馈与上次摘要对比，要求复测在上次诊断后开始，且填写的时段已经结束。尚未复测时，可以在对话中说明进度。想同时重新检查本机时选第二条 `--compare-with`。

示例假设你关闭了悬浮窗，在同一场景测试一次，30 分钟内没有再次闪退。请按实际情况填写时长、次数、改动和结果。若仍有闪退，改用 `--test-result recurred`。只有确认场景相同时才保留 `--same-scene`。若补录已完成的复测，请把 `$testAt` 换成当时的实际开始时间，包含时区。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --feedback-for "$HOME\nikki-first.json" --scenario teleport --same-scene --test-at $testAt --test-minutes 30 --test-runs 1 --test-result no_recurrence --changes overlay_off --format html --output "$HOME\nikki-feedback.html"
python -X utf8 -B .\scripts\run_diagnosis.py --symptom crash_in_play --compare-with "$HOME\nikki-first.json" --scenario teleport --same-scene --test-at $testAt --test-minutes 30 --test-runs 1 --test-result no_recurrence --changes overlay_off --format html --output "$HOME\nikki-retest.html"
```

若要把本轮也留给下次，可加 `--summary-out "$HOME\nikki-second.json"`。省略时不另存文件。已开启的健康档案独立记录，本次不想使用可加 `--no-history`。

**5. 导入已有监测记录或主动开启限时监测**

第一条导入已有记录，请替换成实际路径。每次最多导入 3 份不同的 CSV 或 JSON，每份用一次 `--monitor-file`。第二条指定 `--monitor-seconds` 后直接开始采样，省略秒数时默认 120 秒，可填 2–600 的整数，按 Ctrl+C 可以停止。格式、时间对齐与隐私限制见[监测说明](infinity-nikki-doctor/references/performance.md)。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom performance --scenario photo --target-fps 60 --monitor-file "$HOME\frames.csv" --format html --output "$HOME\nikki-photo.html"
python -X utf8 -B .\scripts\run_diagnosis.py --symptom performance --scenario home --monitor-seconds 120 --format html --output "$HOME\nikki-home.html"
```

默认将脱敏 Markdown 写到标准输出（终端）。用 `--format json` 获取结构化结果。`--output` 会额外保存一份报告，HTML 用 `.html`，Markdown 和兼容旧版的 JSON 导出都用 `.md`。`--summary-out` 单独保存供复测使用的脱敏摘要，须指定新的 `.json` 文件。

`--lang en` 切换报告界面语言，原始引文保留原文。更多参数见 `python -B .\scripts\run_diagnosis.py --help` 和 [JSON 字段说明](infinity-nikki-doctor/references/schema.md)。

**6. 离线排查掉线、对照个人记录或检查备份**

以下是三个独立示例，选择需要的一行，并改成你确认的区服、时间和文件。`--incident-at` 用带时区的故障时间对齐记录。Windows 事件默认查询最近 7 天，较早的故障可用 `--crash-days` 调整查询天数（1–90 天）。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom disconnect --region global --incident-at "2026-12-25T20:31:00+08:00"
python -X utf8 -B .\scripts\run_diagnosis.py --symptom performance --scenario world --case-summary "$HOME\case.json"
python -X utf8 -B .\scripts\clean_cache.py verify --manifest "D:\NikkiBackup\example\manifest.json"
```

`verify` 只校验备份，不恢复文件，也不生成恢复令牌。手动清理或恢复时，先预览并核对范围，再用 `--confirm-token` 传入本次预览的令牌。[精确选择缓存](evidence/quality-review/cache-targeted.html)时，预览和清理使用相同的 `--targets`。详见[独立缓存命令](infinity-nikki-doctor/scripts/clean_README.md)。

**7. 单独比较两份摘要，或导入游戏延迟和帧率记录**

比较时按先后顺序选择两个已保存的 JSON 文件。监测表可以只有 `at,game_ping_ms,fps` 三列，其中 `at` 为带时区的日期时间。有实测丢包率时可加 `packet_loss_pct` 列，填 0–100 的百分数，2 表示 2%。可参考[表格示例和时间对齐规则](infinity-nikki-doctor/references/performance.md)。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --compare-summaries "$HOME\nikki-before.json" "$HOME\nikki-after.json" --format html --output "$HOME\nikki-versions.html"
python -X utf8 -B .\scripts\run_diagnosis.py --symptom high_latency --monitor-file "$HOME\ping-fps.csv" --format html --output "$HOME\nikki-ping.html"
```

**8. 查看健康档案、更新体检或比较自己的两段画质实测**

```powershell
python -X utf8 -B .\scripts\health_history.py show --days 30 --format markdown
python -X utf8 -B .\scripts\run_diagnosis.py --update-check --region cn --game-version 3.0
python -X utf8 -B .\scripts\run_diagnosis.py --quality-compare "$HOME\before.csv" "$HOME\after.csv" --scenario world --quality-change shadow --same-scene --same-conditions
```

示例版本须换成已确认的本机版本，未知时省略。只有确认同一场景、设备、版本、驱动及其他设置后才使用最后两个选项。单次截图或条件不符时仅展示读数。

## 参与项目

[更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md) · [反馈问题](https://github.com/QianQianLuLu1/infinity-nikki-doctor/issues) · [Skill 使用规则](infinity-nikki-doctor/SKILL.md) · [MIT 许可证](LICENSE)

暖暖诊所由玩家社区独立开发，与《无限暖暖》官方无隶属关系。游戏名称、商标及相关权利归各自权利人所有。
