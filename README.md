# Nikki Doctor · 暖暖诊所

**简体中文** · [English](README.en.md)

> 让每一位搭配师，都能安心探索奇迹大陆。

暖暖诊所是一款为《无限暖暖》Windows 玩家设计的非官方 AI Skill。它能帮你排查闪退、黑屏和无响应，按设备推荐画质，管理着色器缓存，还能对比两次测试的结果。

**[下载 Nikki Doctor v0.6.1 安装包（ZIP）](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.6.1/infinity-nikki-doctor-0.6.1.zip)**

[版本说明](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/tag/v0.6.1) · [SHA-256 校验值](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.6.1/SHA256SUMS.txt) · [22 份样例报告](evidence/quality-review/README.md)

## 安装与第一次使用

请在玩游戏的 **Windows 电脑**上使用。脚本需要 Python 3.10 或更高版本、Windows PowerShell 和 CIM，无需安装第三方 Python 包。想在对话里使用，请选择支持本地 Skill、能在这台电脑上运行脚本的 AI 助手。

1. 下载上方的 `infinity-nikki-doctor-0.6.1.zip`。在发布页下载时，选择同名附件，跳过 GitHub 自动生成的 `Source code`。
2. 如果助手支持导入 Skill ZIP，直接导入。手动安装时，把解压出的 `infinity-nikki-doctor` 文件夹整体放进助手的技能目录。打开这个文件夹就应该能看到 [SKILL.md](infinity-nikki-doctor/SKILL.md)、`scripts`、`assets` 和 `references`。
3. 按助手的说明启用 Skill，新建对话。告诉它当时的场景、大概时间，以及后来发生了什么。

> 用暖暖诊所帮我看看。今晚 8 点左右传送到花愿镇时，游戏突然退回桌面，没有弹窗。先帮我查原因，给我一份报告。

它会按时间对照游戏日志和 Windows 事件，解释可能的原因。诊断只读取记录，收到报告后再决定要做哪些操作。

<details>
<summary>如何校验安装包，或检查 Python 是否可用？</summary>

在 ZIP 所在文件夹打开 PowerShell，运行下面两行。第一行显示的版本号应为 3.10 或以上。第二行的哈希值应与 [SHA256SUMS.txt](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.6.1/SHA256SUMS.txt) 中该 ZIP 对应的值一致，大小写不影响比对。如不一致，请暂停安装，重新从发布页下载。

```powershell
python --version
Get-FileHash -LiteralPath '.\infinity-nikki-doctor-0.6.1.zip' -Algorithm SHA256
```

如果 Windows 找不到 `python`，可以试试 `py -3 --version`。确认版本后，下文命令中的 `python` 也可以换成 `py -3`。

</details>

## 可以这样问

| 你想做什么 | 试着这样说 | 你会得到什么 |
| --- | --- | --- |
| 排查闪退或卡住 | 昨天换装时窗口无响应，五分钟后恢复了，能查到原因吗？ | 区分闪退、黑屏、无响应和加载停滞，列出当时的记录和还缺的线索。 |
| 调整画质 | 我用 2560×1440 的显示器，想保留裙子的纹理，也想尽量跑到 60 帧。 | 按设备和目标给出具体设置，说明先调哪一项、会影响哪些细节。 |
| 管理着色器缓存 | 只看 DirectX 着色器缓存占了多少空间，先别清理。 | 查看文件数量和大小。需要清理或从备份恢复时，可以再单独提出。 |
| 对比复测结果 | 对比我选的上次摘要。关掉悬浮窗后，同一个传送点试了三次，半小时没再闪退。 | 对照两次的场景、版本、改动和新记录，说明问题是否再次出现，以及还需要观察什么。 |

## 看一份诊断报告

**普通模式**先讲原因、依据和不确定的地方，再列出 AI 可以帮你做的事和需要你操作的步骤。切换到**专业模式**，可以核对时间线、错误码、设备信息和日志摘录。

[浏览 22 份样例报告](evidence/quality-review/README.md)。所有样例都使用模拟数据。从索引里选择感兴趣的场景，在 GitHub 文件页点击 **Download raw file** 下载 HTML，再用浏览器离线打开。

## 哪些操作需要我确认？

- **A 项由 AI 协助。** 核对本轮清单后，在当前对话单独发送 `执行 A1`、`执行 A1、A3` 或 `执行全部 A 项`，以实际编号为准。报告里的按钮只复制确认语。你可以随时叫停，旧报告里的授权不会沿用。
- **U 项由你操作。** 游戏内调整画质、退出程序、校验资源和进游戏复测等都由你完成。暖暖诊所不会改写游戏文件或注册表、接触反作弊组件、代装驱动或重启电脑。
- **清理和恢复缓存要确认两次。** 先退出游戏和启动器。第一次确认只允许预览。核对目录、数量、大小、备份位置和风险后，再按当轮提示单独发送 `确认清理缓存 A1` 或 `确认恢复缓存 A1`。只处理获批的通用缓存，删除前会备份并校验，恢复时只补回缺失的文件。清理后第一次进游戏，重新编译着色器可能引起短暂卡顿。[查看缓存安全规则](infinity-nikki-doctor/references/m1_clean_safety.md)

> **如果出现蓝屏、整机意外重启或严重硬件告警**，请先保存工作，暂停复测和压力测试，联系设备技术支持。

## 常见问题

**诊断会上传我的日志吗？**

Python 脚本和 HTML 报告都不联网，也不会自动提交客服工单。AI 助手可能联网查阅官方公告，对话内容和工具输出如何处理取决于你使用的助手及其隐私设置。分享前请检查报告的两种模式，遮盖账号、用户名、路径等个人信息，避免公开原始日志和转储文件。

**下一次还能接着查吗？**

可以。暖暖诊所默认不保存供下次使用的摘要。希望下次对比时，告诉助手“这次请另存一份脱敏摘要”。摘要只保留设备型号、版本、时间、必要读数、错误类别和复测信息等，不含原始日志、图片、路径或操作授权。下一次由你指定这份 JSON 文件。

**能保证找到原因或稳定在 60 帧吗？**

日志不完整时，报告会说明能确认什么、还缺什么。画质建议是试用起点，实际帧率会随场景变化。排查时尽量一次只改一项，回到同一场景观察。若已有硬件监测记录，可提供隐去个人信息的相关读数，无需为了诊断安装监测软件。

**没有支持本地 Skill 的助手，也能用吗？**

可以在 PowerShell 中直接运行下面的脚本。脚本使用内置资料，未核验最新公告时会在报告中注明。对话中的追问和执行确认需要助手支持。

## PowerShell 命令行

在解压出的 `infinity-nikki-doctor` 文件夹里打开 PowerShell。按需选择命令，替换示例中的分辨率、时间、改动和复测结果。`$HOME` 指向你的用户目录。请使用尚未占用的文件名，避开游戏、系统和缓存目录。

**1. 游戏无响应时，导出只读诊断报告**

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom app_hang --format html --output "$HOME\nikki-report.html"
```

**2. 单独咨询画质，在终端查看文字建议**

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --quality-goal balanced --resolution 2560x1440 --target-fps 60
```

**3. 记录传送时的闪退，另存这一次的脱敏摘要**

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom crash_in_play --scenario teleport --summary-out "$HOME\nikki-first.json"
```

**4. 复测后，和第 3 步保存的摘要对比**

示例假设你关闭了悬浮窗，在同一场景测试一次，30 分钟内没有再次闪退。请填写实际的开始时间和时区。若仍有闪退，改用 `--test-result recurred`。只有确认场景相同时才保留 `--same-scene`。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --compare-with "$HOME\nikki-first.json" --scenario teleport --same-scene --test-at "2026-12-25T20:00:00+08:00" --test-minutes 30 --test-runs 1 --test-result no_recurrence --changes overlay_off --format html --output "$HOME\nikki-retest.html"
```

默认输出脱敏 Markdown。`--format json` 输出结构化结果，`--lang en` 切换报告界面语言，原始引文保留原文。已知故障时间时可加 `--incident-at` 并注明时区。更多参数见 `python -B .\scripts\run_diagnosis.py --help` 和 [JSON 字段说明](infinity-nikki-doctor/references/schema.md)。

## 参与项目

[更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md) · [反馈问题](https://github.com/QianQianLuLu1/infinity-nikki-doctor/issues) · [Skill 使用规则](infinity-nikki-doctor/SKILL.md) · [MIT 许可证](LICENSE)

暖暖诊所由玩家社区独立开发，与《无限暖暖》官方无隶属关系。游戏名称、商标及相关权利归各自权利人所有。
