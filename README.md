# Nikki Doctor · 暖暖诊所

**简体中文** · [English](README.en.md)

> 让每一位搭配师，都能安心探索奇迹大陆。

暖暖诊所是一款面向《无限暖暖》Windows 玩家的非官方 AI Skill。它能帮你区分闪退、黑屏、无响应、加载停滞、掉帧、登录失败、掉线和高延迟，结合换装、拍照、家园等场景给出下一步建议。你也可以单独咨询画质、查看着色器缓存，或对比多轮复测。

**[下载暖暖诊所 v0.11.0 通用包](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.11.0/infinity-nikki-doctor-0.11.0.zip)** · [发布说明与全部附件](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/tag/v0.11.0) · [从源码构建](CONTRIBUTING.md)

从 v0.9.0 升级可直接安装本版。执行 Windows 修复前，可以先看[单项修复预览](evidence/quality-review/repair-gpu.html)和[操作说明](infinity-nikki-doctor/references/windows_repairs.md)。

[v0.11.0 变更](CHANGELOG.md) · [59 份模拟报告](evidence/quality-review/README.md) · [v0.9.0 使用说明](https://github.com/QianQianLuLu1/infinity-nikki-doctor/blob/v0.9.0/README.md)

**先试一遍**　可以直接对助手说“用暖暖诊所带我一步步排查”。支持选项的助手会让你点选，也能用文字回答。或在本地打开[离线图文向导](infinity-nikki-doctor/assets/guide.html)，直接选故障排查、画质、缓存或复测，填完后预览并复制到对话。向导本身无需 Python，不读取电脑、不上传答案。若在 GitHub 查看，请先下载 HTML。

## 安装与第一次使用

在玩游戏的 **Windows 电脑**上，用支持本地 Skill 的 AI 助手打开暖暖诊所。读取本机需要 Python 3.10+、Windows PowerShell 和 CIM，只用 Python 标准库。助手会先查找可用的 Python。确实缺少时，征得你同意后可从官方渠道装到你的用户目录并重新检测。ZIP 不附带 Python 或独立程序。缺少权限或组件时，仍能根据你的描述和自愿提供的脱敏读数在对话中排查，并说明哪些项目没有检查。

1. 大多数助手使用上方的通用包。如果平台要求顶层版本号和中英文展示信息，请下载 [v0.11.0 平台包](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.11.0/infinity-nikki-doctor-0.11.0-marketplace.zip)。两个包的诊断功能相同，选一个即可。
2. 如果助手支持导入 Skill ZIP，直接导入。手动安装时，把解压出的 `infinity-nikki-doctor` 文件夹整体放进助手的技能目录。打开这个文件夹就应该能看到 [SKILL.md](infinity-nikki-doctor/SKILL.md)、`scripts`、`assets` 和 `references`。
3. 按助手的说明启用 Skill，新建对话。告诉它当时的场景、大概时间，以及后来发生了什么。

> 用暖暖诊所帮我看看。今晚 8 点左右传送到花愿镇时，游戏突然退回桌面，没有弹窗。先帮我查原因，给我一份报告。

它会按时间对照游戏日志和 Windows 事件，解释可能的原因。诊断只读取记录，收到报告后再决定要做哪些操作。

<details>
<summary>如何校验安装包，或检查 Python 是否可用？</summary>

将 [SHA256SUMS.txt](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.11.0/SHA256SUMS.txt) 与下载的 ZIP 放在同一文件夹。在该文件夹打开 PowerShell，运行以下命令。若下载的是平台包，请将第二条命令中的文件名换成 `infinity-nikki-doctor-0.11.0-marketplace.zip`。确认哈希值与清单中同名文件的值一致后再安装，字母大小写不影响比较。

```powershell
Get-Content -LiteralPath '.\SHA256SUMS.txt'
(Get-FileHash -LiteralPath '.\infinity-nikki-doctor-0.11.0.zip' -Algorithm SHA256).Hash
```

**环境预检**　助手会自动复用通过检查的 Python。自己检查时，在解压后的 `infinity-nikki-doctor` 目录运行以下命令。缺少 Python 时可让助手经你同意准备用户级环境并重新检测，也可直接选对话排查。若系统策略阻止运行，请保留当前策略。

```powershell
& "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -File ".\scripts\check_environment.ps1" -Player
```

省略 `-Player` 可查看 JSON 结果。`mode=local` 可用本机脚本，`conversation` 表示继续对话。解释器路径请留在本机。下文用 `python` 代表预检通过的解释器。如果它不在 PATH 中，可在 PowerShell 中用 `& "解释器的完整路径"` 替换 `python`。

</details>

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

[浏览 59 份样例报告](evidence/quality-review/README.md)。所有样例都使用模拟诊断数据。报告中的分步图示配合操作卡阅读，展开可查注意事项、核对方法和恢复方式。从索引里选择感兴趣的场景，在 GitHub 文件页点击 **Download raw file** 下载 HTML，再用浏览器离线打开。

普通模式下展开「填写复测反馈」，选择实际做过的改动，填写场景、本地开始时间、时长、次数和结果。确认无误后复制到对话。[只用反馈比较](evidence/quality-review/feedback.html)时，助手不会重新检查电脑。页面不自动保存或发送。尚未复测也能说明进度。

### 看懂运行趋势

- [家园掉帧样例](evidence/quality-review/performance.html)展示帧率和显卡负载。红色虚线标明可对应的故障时刻。前后各 30 秒分开解释，无法对应的读数只作背景。
- [英文逐帧样例](evidence/quality-review/frames-en.html)展示显示帧、应用帧间隔、1% Low 和长帧。Windows 自带计数器只看系统负载。逐帧数据需导入记录。温度和功耗可从现有文件导入，也可单独批准读取已开启的 LibreHardwareMonitor 或 OpenHardwareMonitor。无需另装软件。
- [丢包率与延迟](evidence/quality-review/packet-loss.html)按时间和帧率对照。相邻延迟差值反映读数的波动。没有丢包率记录时显示未测量，不能从高延迟或采样空缺推算。
- 仅导入你指定的本地 CSV 或 JSON。也可在对话里提供隐去个人信息的截图和文字。助手会核对读数来源、时间和单位，说明哪些数据能对应到故障时刻。

## 哪些操作需要我确认？

初次诊断只读取记录，不启动限时监测或清理缓存。只有本轮清单列出可执行的 A 项，才需要选择是否让助手执行。

- **普通检查的 A 项由 AI 协助。** 核对清单后，在当前对话单独发送 `执行 A1`、`执行 A1、A3` 或 `执行全部 A 项`，以本轮实际编号为准。报告里的确认按钮只复制文字。你可以随时叫停，旧报告里的授权不会沿用。
- **每项 Windows 修复单独确认一次。** 助手会先展示目标、现值、影响、恢复方式、是否需要管理员权限和联网。可在对话卡片点选或直接回复 `执行 A1`。批量同意无效。系统弹窗和安装器的关键决定仍由你完成。
- **可帮你直接改哪些设置？** 有依据时可临时切换已有电源计划并到时恢复，设置单个游戏的显卡偏好，备份重置明文用户画面设置，或改为系统管理虚拟内存。恢复记录留在本机 `%LOCALAPPDATA%\NikkiDoctor\Recovery`，请勿外发。[查看原计划恢复结果](evidence/quality-review/repair-restored.html)
- **需要哪些额外能力？** 已确认 Windows 文件损坏时，可在管理员环境分开运行 DISM 和 SFC。能控制界面的助手还可通过官方客户端校验资源、协助安装微软 VC++ 或匹配的官方驱动，以及正常退出已确认冲突的一个应用。没有控制权限时会给出具体操作和复查方法。系统和安装操作不保证可一键撤销。
- **U 项由你操作。** 你决定如何保存工作、是否接受 UAC、是否重启、何时进游戏复测。助手不会强行结束进程、改核心游戏资源、解码私有配置或接触反作弊。操作完成和故障消失分别核实。
- **官网连接检查默认关闭。** 先按区服核对本机记录。指定区服后，单独批准才会对国服或国际服官网进行 DNS 解析并尝试一次 TCP 443 连接。不会打开网页，不能据此判断游戏内延迟。[查看范围](infinity-nikki-doctor/references/network_and_cases.md)
- **官网连接和读取本机传感器只接受单项确认。** 请先核对具体官网或数据源，再单独发送本轮的 `执行 A1`。这两项不能用批量确认。
- **限时监测默认关闭。** 在对话中单独批准[本轮监测](evidence/quality-review/monitor.html)后，助手会观察约 120 秒系统负载。直接用命令行时，指定 `--monitor-seconds` 即主动开始采样。
- **只查看缓存时，预览后就结束。** 预览只显示目录、文件数量和大小，不会更改文件。
- **实际清理或恢复缓存要确认两次。** 先退出游戏和启动器。第一次批准只允许预览，即使选择了全部 A 项也一样。核对范围、备份位置和风险后，若有可处理的文件，再按当轮提示单独发送 `确认清理缓存 A1` 或 `确认恢复缓存 A1`。只处理获批的通用缓存，删除前会备份并校验，恢复时只补回缺失的文件。清理后第一次进游戏，重新编译着色器可能引起短暂卡顿。[查看缓存安全规则](infinity-nikki-doctor/references/m1_clean_safety.md)

> **如果出现蓝屏、整机意外重启、突然断电或严重硬件告警**，请先保存工作，暂停复测和压力测试，联系设备技术支持。

## 常见问题

**诊断会上传我的日志吗？**

诊断默认离线，HTML 始终离线。单独批准的官网连接检查、客户端校验、获取安装包、签名核验和系统组件修复可能联网，相关服务能看到正常连接信息。工具不会上传诊断内容或自动提交工单。AI 助手可能联网查阅官方公告，对话内容和工具输出如何处理取决于你使用的助手及其隐私设置。分享前请检查报告的两种模式，遮盖账号、用户名、路径等个人信息，避免公开原始日志和转储文件。

**怎么复制求助内容？**

在普通模式下找到求助摘要。社群版只列现象、场景、简要配置、错误类别和尝试结果。需要联系客服时，展开客服版，核对时间、版本和已做的检查，再点复制。浏览器不允许读写剪贴板时，可手动复制选中的文字。是否发送由你决定。

**下一次还能接着查吗？**

可以。暖暖诊所默认不保存供下次使用的摘要。希望下次对比时，告诉助手“这次请另存一份脱敏摘要”。摘要只保留设备型号、版本、时间、必要读数、错误类别和复测信息等，不含原始日志、图片、路径或操作授权。下一次由你指定这份 JSON 文件。同一问题最多保留首次诊断和最近 9 轮复测，旧版摘要仍能读取。[查看多轮复测示例](evidence/quality-review/retests.html)。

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

以下第一条只用反馈与上次摘要对比。想同时重新检查本机时才选第二条，二选一即可。示例假设你关闭了悬浮窗，在同一场景测试一次，30 分钟内没有再次闪退。请按实际情况填写时长、次数、改动和结果。若仍有闪退，改用 `--test-result recurred`。只有确认场景相同时才保留 `--same-scene`。若补录已完成的复测，请把 `$testAt` 换成当时的实际开始时间，包含时区。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --feedback-for "$HOME\nikki-first.json" --scenario teleport --same-scene --test-at $testAt --test-minutes 30 --test-runs 1 --test-result no_recurrence --changes overlay_off --format html --output "$HOME\nikki-feedback.html"
python -X utf8 -B .\scripts\run_diagnosis.py --symptom crash_in_play --compare-with "$HOME\nikki-first.json" --scenario teleport --same-scene --test-at $testAt --test-minutes 30 --test-runs 1 --test-result no_recurrence --changes overlay_off --format html --output "$HOME\nikki-retest.html"
```

若要把本轮也留给下次，可加 `--summary-out "$HOME\nikki-second.json"`。不加就不保存摘要。

**5. 导入已有监测记录或主动开启限时监测**

下面两条按需选择。第一条把路径替换成你自己的记录。第二条主动开始采样，允许 2–600 秒，按 Ctrl+C 可以停止。格式、时间对齐与隐私限制见[监测说明](infinity-nikki-doctor/references/performance.md)。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom performance --scenario photo --target-fps 60 --monitor-file "$HOME\frames.csv" --format html --output "$HOME\nikki-photo.html"
python -X utf8 -B .\scripts\run_diagnosis.py --symptom performance --scenario home --monitor-seconds 120 --format html --output "$HOME\nikki-home.html"
```

默认将脱敏 Markdown 写到标准输出（终端）。用 `--format json` 获取结构化结果。`--output` 会额外保存一份报告，HTML 用 `.html`，Markdown 和兼容旧版的 JSON 导出都用 `.md`。`--summary-out` 单独保存供复测使用的脱敏摘要，须指定新的 `.json` 文件。

`--lang en` 切换报告界面语言，原始引文保留原文。已知故障时间时可加 `--incident-at` 并注明时区。更多参数见 `python -B .\scripts\run_diagnosis.py --help` 和 [JSON 字段说明](infinity-nikki-doctor/references/schema.md)。

**6. 离线排查掉线、对照个人记录或检查备份**

以下是三个独立示例，选择需要的一行，并改成你确认的区服、时间和文件。校验备份只读清单和相关文件，不会恢复。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom disconnect --region global --incident-at "2026-12-25T20:31:00+08:00"
python -X utf8 -B .\scripts\run_diagnosis.py --symptom performance --scenario world --case-summary "$HOME\case.json"
python -X utf8 -B .\scripts\clean_cache.py verify --manifest "D:\NikkiBackup\example\manifest.json"
```

[精确选择缓存](evidence/quality-review/cache-targeted.html)时，用 `--targets` 将预览和清理限制到同一批目录。详见[独立缓存命令](infinity-nikki-doctor/scripts/clean_README.md)。

**7. 单独比较两份摘要，或导入游戏延迟和帧率记录**

比较时按先后顺序选择两个已保存的 JSON 文件。监测表可以只有 `at,game_ping_ms,fps` 三列，其中 `at` 为带时区的日期时间。有实测丢包率时可加 `packet_loss_pct` 列，填 0–100 的百分数，2 表示 2%。可参考[表格示例和时间对齐规则](infinity-nikki-doctor/references/performance.md)。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --compare-summaries "$HOME\nikki-before.json" "$HOME\nikki-after.json" --format html --output "$HOME\nikki-versions.html"
python -X utf8 -B .\scripts\run_diagnosis.py --symptom high_latency --monitor-file "$HOME\ping-fps.csv" --format html --output "$HOME\nikki-ping.html"
```

## 参与项目

[更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md) · [反馈问题](https://github.com/QianQianLuLu1/infinity-nikki-doctor/issues) · [Skill 使用规则](infinity-nikki-doctor/SKILL.md) · [MIT 许可证](LICENSE)

暖暖诊所由玩家社区独立开发，与《无限暖暖》官方无隶属关系。游戏名称、商标及相关权利归各自权利人所有。
