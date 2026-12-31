# Nikki Doctor · 暖暖诊所更新日志

## [v0.13.0](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/tag/v0.13.0) · 正式发布

[通用包](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.13.0/infinity-nikki-doctor-0.13.0.zip) · [平台包](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.13.0/infinity-nikki-doctor-0.13.0-marketplace.zip) · [SHA-256 校验清单](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.13.0/SHA256SUMS.txt)

- **画质对照**　[中英文离线向导](infinity-nikki-doctor/assets/guide.html)可分别补充调整前后的读数来源、时长和有效样本数，未知可留空。手填信息只供核对，单次读数仍并列展示。
- **月度趋势**　[本机档案](evidence/quality-review/health-history.html)按月展示闪退次数与复测结果。帧率和显存按同设备、驱动、版本、场景和测量条件分组，至少两个月可比才画中位数趋势，缺测月份留空。
- **反复异常**　档案仍默认关闭。开启后，近 30 天同类异常至少 2 次时可在[查看档案](infinity-nikki-doctor/references/health_history.md)时回顾。常规诊断遇到新的同类故障会简短提醒。同一次故障只计一次，提示不改变诊断结论或修复方案。
- **操作前提示**　全部 [Windows 单项修复与撤销](infinity-nikki-doctor/references/windows_repairs.md)、[缓存清理与恢复](evidence/quality-review/cache-only.html)在确认前说明预计耗时、操作难度和重启要求。保留逐项授权与缓存两次确认。

## v0.12.0 · 本地构建，尚未发布

- **画质优化**　按设备、目标和场景排列 8 项设置，说明画面取舍与恢复办法。用玩家自己的两组记录[对比帧率和显存](evidence/quality-review/quality-trial.html)，条件不一致时仅展示读数。
- **健康档案**　[本机档案](evidence/quality-review/health-history.html)默认关闭。玩家开启后滚动保留 12 个月脱敏摘要，可暂停、恢复、跳过本次、查看和预览清除。独立导出仍由玩家选择。
- **更新体检**　玩家说明更新后可单独做[只读体检](evidence/quality-review/update-check.html)。已开启档案时，常规诊断或画质咨询发现版本已确认变化，会附上检查结果。
- **修复体验**　显示[本轮修复进度](evidence/quality-review/repair-recovery.html)、核验结果和下一步。可复制恢复预览请求，档案开启时支持下次跟进。保留原单项授权及缓存两次确认。
- **离线交付**　中英文向导增加更新和档案入口。补充 8 份模拟报告，更新两种发行包的隔离检查。独立客户端仍留待后续规划。

## [v0.11.0](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/tag/v0.11.0) · 正式发布

[通用包](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.11.0/infinity-nikki-doctor-0.11.0.zip) · [平台包](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.11.0/infinity-nikki-doctor-0.11.0-marketplace.zip) · [SHA-256 校验清单](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.11.0/SHA256SUMS.txt)

从 v0.9.0 可直接升级到本版。下方 v0.10.0 的 Windows 单项修复、恢复记录和复测改进也包含在本次发布中。

- **离线向导**　[四个入口](infinity-nikki-doctor/assets/guide.html)分别用于故障排查、画质、着色器缓存和复测。中英文可切换，支持返回修改、预览和复制，禁用脚本时可手填。页面不采集设备或上传信息。
- **画质方案**　可以在本机按场景命名、保存、查看和[比较两套建议](evidence/quality-review/quality-profiles.html)。覆盖或删除前单独确认。玩家在游戏内手动调整，方案管理不写游戏配置。
- **网络读数**　优先分析玩家提供的延迟、帧率和[丢包率](evidence/quality-review/packet-loss.html)。分别说明相邻延迟差值、非零丢包读数组、故障前后与同步帧率变化。没有数据时保留未知。未增加联网探测，限时监测仍为 2–600 秒。
- **场景和报错**　按版本、区服、场景、交互及适用时段核对 20 条版本资料。区分历史修复、维护和功能说明，去除重复提示。新增 11 个 Windows 报错标签，附微软文档。现有 34 个标签，来源包括 Microsoft、Epic 和 Steam。
- **复测**　诊断报告与向导共用[反馈表](evidence/quality-review/feedback.html)。用 `--feedback-for` 对比本次反馈和指定旧摘要，不重新采集。继续读取 v1 至 v3，按需另存 v3，最多保留首次和最近 9 轮。新增 6 份示例，共 [59 份模拟报告](evidence/quality-review/README.md)。

## v0.10.0 · 随 v0.11.0 发布

- **按项修复**　Windows 诊断默认只读。新增 6 个固定脚本动作，覆盖临时电源计划、游戏显卡偏好、明文画面设置备份重置、系统管理页面文件、DISM 和 SFC。另有 4 个宿主协助流程，覆盖官方客户端校验、微软 VC++、官方驱动及正常退出已确认冲突的应用。详见 [单项修复](infinity-nikki-doctor/references/windows_repairs.md)。
- **确认与恢复**　每张修复卡只确认一次，不接受批量授权。可恢复的设置先写本机恢复记录，执行前后核对状态。区分已核验、已恢复、待重启、未执行、取消、失败和结果未知。缓存写入保留两次确认。UAC、安装器关键确认、登录与重启由玩家决定。
- **报错与画质**　宿主可解读玩家提供的截图，内置 23 个报错标签及官方出处。离线向导增加频率、区服、已做尝试和同一时刻的帧率与游戏内延迟。画质咨询增加拍照、换装、大世界、家园和稳定性优先建议。
- **复测与资料**　按问题、版本和场景汇总玩家选定的单项复测，去除重复或结果不明的轮次。新写 `diagnosis_summary.v3`，兼容读取 v1、v2。`repair_plan.v3` 不沿用旧授权。复核配置表、游戏公告与驱动说明，新增离线复核清单和 9 份模拟报告，当时共 53 份。
- **运行环境**　优先复用宿主或系统已有的可用 Python。缺失时可经同意协助当前用户安装，再次验证。ZIP 不包含运行环境或独立程序。

## [v0.9.0](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/tag/v0.9.0) · 正式发布

[通用包](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.9.0/infinity-nikki-doctor-0.9.0.zip) · [平台包](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.9.0/infinity-nikki-doctor-0.9.0-marketplace.zip) · [SHA-256 校验清单](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.9.0/SHA256SUMS.txt)

从 v0.6.1 升级时，也会获得下方 v0.7.0 和 v0.8.0 中列出的功能，无需逐版安装。

- **环境准备**　自动查找并复用可用的 Python。缺少时提供安装指引、重新检测和免安装对话入口，保留系统策略。
- **分诊向导**　对话中可点选问题或按编号回答。[离线图文向导](infinity-nikki-doctor/assets/guide.html)支持中英文切换、返回修改、跳过和复制描述。
- **故障时间**　记不清是哪次闪退时，先从近期记录中选择。可选“都不是”，无需重新采集。
- **延迟和帧率**　对齐玩家提供的游戏内延迟与帧率读数，区分两者的变化。支持截图或文字在对话中核对，以及 CSV 和 JSON 导入。
- **笔记本**　只读核对供电、节能和游戏使用的显卡，结合同期温度、频率和功耗记录说明判断依据。设置由玩家调整。
- **版本对比**　可用 `--compare-summaries` 直接比较两份自选脱敏摘要。逐次选择保存，不自动记录历史。
- **资料更正**　移除“PC 教学界面卡住已在 2.5 修复”的记录。[官方更新说明](https://infinitynikki.infoldgames.com/zh-TW/news/115)未列出这项修复。
- **求助**　普通报告可预览并复制社群版或客服版，默认只展开信息较少的社群版。新增 6 份样例，当时共 44 份模拟报告。

## v0.8.0 · 未单独发包，随 v0.9.0 发布

- **网络分诊**　登录失败、掉线、高延迟独立处理。默认只核对本机事件。玩家另行批准时，仅解析选定区服的固定官网并尝试一次 TCP 443 连接。
- **性能监测**　增强 HWiNFO、PresentMon 导入，读取 LibreHardwareMonitor 双表头 CSV。获单项批准后可读取已运行的 LibreHardwareMonitor 或 OpenHardwareMonitor 本机 WMI 数据。不同文件的指标独立计算。
- **系统稳定性**　补充 WHEA 分类、内存诊断历史和内存速度。区分玩家反馈和实测记录，突然断电等系统级异常暂停复测。
- **驱动兼容性**　按唯一显卡、系列和厂商版本对应关系展示 5 条厂商说明。无法确认的版号保留未知。
- **游戏版本**　新增 4 条带适用范围的版本资料。计划维护仅在区服、版本和故障时间均吻合时关联。新版本或资料超过 30 天时提示按需核对原文。
- **诊断依据**　区分官方资料、本机证据和技术推断。移除玩家帖子及其检索入口，旧快照里的非厂商补充来源和外部核对步骤不再采用。
- **判断与建议**　候选原因最多 3 项，证据不足时可以为空。仅有缓存非空或后台程序运行等环境信息时，不据此归因或要求改动。没有适用的官方结论时，只在本次故障线索支持下建议低风险、可恢复的单项对照。
- **个人记录**　可主动选择最多 8 份脱敏摘要，回顾相近场景下做过的改动和结果。这些记录与本轮复测分开。
- **缓存管理**　`--targets` 精确选择通用着色器缓存。复核目录摘要、备份 SHA-256 和清单，`verify` 只读核验。恢复以排他方式补缺，避免覆盖重建文件。诊断中实际清理后提醒复测。
- **离线报告**　中英文操作卡增加分步示意图。聊天优先说明关键一步。新增 11 份样例，当时共 38 份模拟报告。

## v0.7.0 · 未单独发包，随 v0.9.0 发布

- **按场景分诊**　独立记录游戏当时的场景和最终现象。换装、拍照、传送、家园、副本、特定地图和限时活动都有对应检查。区分持续低帧、首次进入卡顿、间歇停顿和长时间游玩后变卡。
- **监测和导入**　限时监测默认关闭。可在对话中批准本轮监测，或在命令行指定 `--monitor-seconds` 读取 Windows 系统计数器。支持导入 HWiNFO、PresentMon、通用 CSV 或 JSON，也可由助手核实截图和文字读数。
- **离线趋势**　中英文 HTML 双模式报告增加时间曲线、故障标记、分段统计及逐帧指标。不同来源和生成帧分开标注。只在相应证据充足时建议单项可撤回的验证。
- **多轮复测**　保存须逐次选择。摘要 v2 保留首次诊断和最近 9 轮复测，兼容读取 v1。对话反馈无需再次采集。符合条件时跳过已单独尝试且仍复现的改动。不会沿用旧授权。
- **资料维护**　按需核查游戏公告、厂商说明和社区线索，分别记录版本和时效。超过 30 天未复核时提醒重查。脚本及报告保持离线。
- **运行环境**　增加只读 Windows PowerShell 预检。缺少可用 Python 3.10+、CIM 或权限时继续对话排查，不自动安装。
- **报告与构建**　当时的 27 份模拟报告覆盖新增功能。安装包分通用版及平台版，当前构建方法见[贡献指南](CONTRIBUTING.md)。

## [v0.6.1](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/tag/v0.6.1) · 首次公开发布

本版面向《无限暖暖》Windows PC 玩家。安装后，可以在支持本地 Skill 的 AI 助手里直接描述遇到的问题，也可以用 PowerShell 运行诊断。

### 玩家功能

- **闪退与卡顿排查**　按故障发生的时间对照游戏日志、Windows 事件和设备信息，区分闪退、黑屏、窗口无响应和加载停滞。离线 HTML 报告可切换普通和专业模式。
- **画质建议**　根据分辨率、目标帧率和设备配置，选择画面优先、流畅优先或兼顾两者。设置由玩家在游戏内调整。
- **着色器缓存管理**　可以只查看占用。清理和恢复都需先预览再确认，删除前备份并校验文件，恢复时只补回缺失文件。
- **复测对比**　可自选保存脱敏摘要。下次指定这份摘要后，对比同一场景中的改动、观察时长和新记录。

### 安装与示例

下载 [infinity-nikki-doctor-0.6.1.zip](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.6.1/infinity-nikki-doctor-0.6.1.zip)，按 v0.6.1 的[中文说明](https://github.com/QianQianLuLu1/infinity-nikki-doctor/blob/v0.6.1/README.md)或[英文说明](https://github.com/QianQianLuLu1/infinity-nikki-doctor/blob/v0.6.1/README.en.md)安装。安装包只包含运行所需文件、说明和许可。该版本的 [22 份模拟报告](https://github.com/QianQianLuLu1/infinity-nikki-doctor/blob/v0.6.1/evidence/quality-review/README.md)可单独下载查看。
