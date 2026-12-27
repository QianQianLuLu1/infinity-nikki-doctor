# Nikki Doctor · 暖暖诊所更新日志

## v0.8.0 · 本地构建，尚未发布

- **网络分诊**　登录失败、掉线、高延迟独立处理。默认只核对本机事件。玩家另行批准时，仅解析选定区服的固定官网并尝试一次 TCP 443 连接。
- **性能监测**　增强 HWiNFO、PresentMon 导入，读取 LibreHardwareMonitor 双表头 CSV。获单项批准后可读取已运行的 LibreHardwareMonitor 或 OpenHardwareMonitor 本机 WMI 数据。不同文件的指标独立计算。
- **系统稳定性**　补充 WHEA 分类、内存诊断历史和内存速度。区分玩家反馈和实测记录，突然断电等系统级异常暂停复测。
- **驱动兼容性**　按唯一显卡、系列和厂商版本对应关系展示 5 条厂商说明。无法确认的版号保留未知。
- **游戏版本**　新增 4 条带适用范围的版本资料。计划维护仅在区服、版本和故障时间均吻合时关联。新版本或资料超过 30 天时提示按需核对原文。
- **案例参考**　收录 7 条附原帖的社区案例，保留混合反馈和未解决记录。支持主动选择最多 8 份脱敏摘要，个人案例、公开案例和连续复测互相独立。
- **缓存管理**　`--targets` 精确选择通用着色器缓存。复核目录摘要、备份 SHA-256 和清单，`verify` 只读核验。恢复以排他方式补缺，避免覆盖重建文件。诊断中实际清理后提醒复测。
- **离线报告**　中英文操作卡增加分步示意图。聊天优先说明关键一步。[38 份模拟报告](evidence/quality-review/README.md)包含 11 份新增样例。

## v0.7.0 · 源码已公开，尚未发布正式安装包

- **按场景分诊**　独立记录游戏当时的场景和最终现象。换装、拍照、传送、家园、副本、特定地图和限时活动都有对应检查。区分持续低帧、首次进入卡顿、间歇停顿和长时间游玩后变卡。
- **监测和导入**　限时监测默认关闭。可在对话中批准本轮监测，或在命令行指定 `--monitor-seconds` 读取 Windows 系统计数器。支持导入 HWiNFO、PresentMon、通用 CSV 或 JSON，也可由助手核实截图和文字读数。
- **离线趋势**　中英文 HTML 双模式报告增加时间曲线、故障标记、分段统计及逐帧指标。不同来源和生成帧分开标注。只在相应证据充足时建议单项可撤回的验证。
- **多轮复测**　保存须逐次选择。摘要 v2 保留首次诊断和最近 9 轮复测，兼容读取 v1。对话反馈无需再次采集。符合条件时跳过已单独尝试且仍复现的改动。不会沿用旧授权。
- **资料维护**　按需核查游戏公告、厂商说明和社区线索，分别记录版本和时效。超过 30 天未复核时提醒重查。脚本及报告保持离线。
- **运行环境**　增加只读 Windows PowerShell 预检。缺少可用 Python 3.10+、CIM 或权限时继续对话排查，不自动安装。
- [27 份模拟报告](evidence/quality-review/README.md)覆盖新增功能。安装包分通用版及平台版，构建方法见[贡献指南](CONTRIBUTING.md)。

## [v0.6.1](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/tag/v0.6.1) · 首次公开发布

本版面向《无限暖暖》Windows PC 玩家。安装后，可以在支持本地 Skill 的 AI 助手里直接描述遇到的问题，也可以用 PowerShell 运行诊断。

### 玩家功能

- **闪退与卡顿排查**　按故障发生的时间对照游戏日志、Windows 事件和设备信息，区分闪退、黑屏、窗口无响应和加载停滞。离线 HTML 报告可切换普通和专业模式。
- **画质建议**　根据分辨率、目标帧率和设备配置，选择画面优先、流畅优先或兼顾两者。设置由玩家在游戏内调整。
- **着色器缓存管理**　可以只查看占用。清理和恢复都需先预览再确认，删除前备份并校验文件，恢复时只补回缺失文件。
- **复测对比**　可自选保存脱敏摘要。下次指定这份摘要后，对比同一场景中的改动、观察时长和新记录。

### 安装与示例

下载 [infinity-nikki-doctor-0.6.1.zip](https://github.com/QianQianLuLu1/infinity-nikki-doctor/releases/download/v0.6.1/infinity-nikki-doctor-0.6.1.zip)，按 v0.6.1 的[中文说明](https://github.com/QianQianLuLu1/infinity-nikki-doctor/blob/v0.6.1/README.md)或[英文说明](https://github.com/QianQianLuLu1/infinity-nikki-doctor/blob/v0.6.1/README.en.md)安装。安装包只包含运行所需文件、说明和许可。该版本的 [22 份模拟报告](https://github.com/QianQianLuLu1/infinity-nikki-doctor/blob/v0.6.1/evidence/quality-review/README.md)可单独下载查看。
