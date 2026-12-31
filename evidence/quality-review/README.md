# Nikki Doctor 暖暖诊所 · 模拟报告

[使用说明](../../README.md) · [Skill 入口](../../infinity-nikki-doctor/SKILL.md) · [v0.13.0 变更](../../CHANGELOG.md)

点击下方样例，在 GitHub 文件页选择 **Download raw file**，用浏览器离线打开下载的 HTML，即可切换普通和专业模式。

**67 份报告均使用模拟的诊断数据**，未对真实设备执行操作。演示时钟固定在 2026 年 12 月 29 日，模拟探针耗时按 0 计。部分样例使用测试快照，无法反映最新公告。确认按钮只复制文字，不能发送消息或执行操作。

All 67 reports use simulated diagnostic data with a fixed example date of December 29, 2026. Probe durations are set to zero. Select **English report** or **Frame intervals in English** below, choose **Download raw file** on GitHub and open the HTML locally. Switch between **Summary** and **Technical** to review the evidence. Approval buttons only copy text.

## v0.13.0 反复异常提醒、月度趋势与操作准备

离线向导可分别填写调整前后的读数来源、采样时长和样本数。判断性能是否持续改善，需要两段可比的监测记录。

| 样例 | 重点 |
|---|---|
| [本机健康档案](health-history.html) | 近 30 天三份报告对应两次传送闪退。展开图表下的每月数值，查看去重后的次数、复测结果和同条件读数的中位数 |
| [近 115 天 · Health history](health-history-en.html) | September’s two readings give a median of 47 FPS. November’s 39 FPS appears only in the timeline because the game version was unknown |
| [P1 游玩中闪退](P1.html) | 从首屏提醒查看档案中的两次闪退。诊断读取的 5 份崩溃日志中，3 份可用内存低于 8%。频次不能确定原因 |
| [显卡偏好预览](repair-gpu.html) | 确认前查看预计耗时、难度和重启提示，核对单个程序、原值、目标、风险及恢复方式 |
| [只想清理着色器缓存](cache-only.html) | 核对 DirectX 和 NVIDIA 的清理范围与准备时间。首次确认只查看文件清单，写入前仍要再次确认 |
| [从备份恢复](restore.html) | 先核对准备事项与备份，另行确认后只补回缺失的文件 |

## v0.12.0 画质实测、更新体检与修复跟进

| 样例 | 重点 |
|---|---|
| [画质实测](quality-trial.html) | 同一路线下比较阴影调整前后的采样帧率、显存、GPU 占用和温度 |
| [两张截图 · Single readings](quality-trial-en.html) | Two individual readings cannot establish sustained gains |
| [更新体检](update-check.html) | 比较两个已确认的版本和可读设置，对照适用的官方资料 |
| [缺少版本 · Update check](update-check-en.html) | An unknown build stays unverified. Private settings need an in-game check |
| [恢复预览](repair-recovery.html) | 展示操作核验、待复测和只复制请求的恢复入口 |
| [下次使用](next-visit.html) | 再次咨询画质时，查看待跟进操作和因已确认版本变化附上的只读体检 |

## v0.11.0 场景、丢包、画质方案和复测反馈

| 样例 | 重点 |
|---|---|
| [两套画质方案](quality-profiles.html) | 对照「周末拍照」与「日常跑图」的分辨率、帧率和逐项画质差异。玩家在游戏内手动调整 |
| [丢包时帧率稳定](packet-loss.html) | 读数中的丢包区间与延迟波动。故障之后的峰值单独看，不用于解释此前的问题 |
| [丢包时也掉帧 · Packet loss and FPS](packet-loss-en.html) | Review simultaneous changes in ping, reported loss and FPS, then try the offline retest editor |
| [传送卡加载](scene-resources.html) | 3.0 的资源管理功能提供一处核对入口，无法据此判定资源损坏 |
| [订制工坊无响应](scene-studio.html) | 核对 2.11 公告的具体界面与触发条件。不能套用到任意版本的换装卡顿 |
| [只按玩家反馈复测](feedback.html) | 用上次脱敏摘要接续本次反馈。展开「填写复测反馈」，预览后可复制回对话，页面本身不存档 |

## v0.10.0 单项修复、报错与画质

| 样例 | 重点 |
|---|---|
| [截图报错](screenshot.html) | 识别设备移除与挂起提示，区分玩家描述和现场日志。只保留已核对的报错标签 |
| [临时电源计划已恢复](repair-restored.html) | 已恢复原值和游戏是否仍卡顿要分别核实 |
| [运行库待重启 · Pending restart](repair-restart-en.html) | A successful installer exit can still require verification after a restart |
| [拍照](quality-photo.html) | 保留光影，比较同一机位的细节 |
| [换装](quality-wardrobe.html) | 优先保证服装纹理，降低背景开销 |
| [大世界跑图](quality-world.html) | 在相同路线对照视距和反射的影响 |
| [家园建造](quality-home.html) | 比较密集场景的物件阴影与特效 |
| [稳定性优先](quality-stable.html) | 给加载留出更多余量，记录同场景表现 |

## v0.9.0 故障选择、性能对照和求助

| 样例 | 重点 |
|---|---|
| [选择故障时间](incidents.html) | 根据时间和现象选出要看的那次故障，也可选“都不是”。未选择时不生成操作清单 |
| [笔记本掉帧](notebook.html) | 区分检查时的供电、节能状态、显卡偏好与游戏实际使用的显卡 |
| [对照游戏延迟与帧率](ping-fps.html) | 在相同时间轴上核对游戏内延迟和帧率的读数，区分网络波动和掉帧 |
| [游戏延迟与帧率 · Ping and FPS](ping-fps-en.html) | Compare in-game ping and FPS over the same interval without treating correlation as proof |
| [更新前后对比](versions.html) | 只看两份选定的脱敏摘要，核对版本、测试条件和指标变化 |
| [复制求助摘要](share.html) | 默认展示精简的社群版。展开客服版核对额外信息后，可单独复制 |

## v0.8.0 网络、监测和资料核对

所有游戏记录、个人案例、授权和检查结果均为模拟数据。游戏公告和厂商资料均标注原始出处。展开相应栏目查看适用范围和日期。

| 样例 | 重点 |
|---|---|
| [登录失败](maintenance.html) | 对照国服 3.0 预告的计划维护时段，实际开服时间需另查 |
| [游玩中掉线](disconnect.html) | 先查看同时段的无线断开记录，单独批准后才检查对应区服官网 |
| [高延迟 · Website reachability](latency-en.html) | A simulated successful DNS and TCP check cannot determine in-game latency |
| [本机传感器](sensors.html) | 单独确认后读取已开启的 LibreHardwareMonitor，无需安装软件 |
| [温度与频率](thermal.html) | 导入双表头传感器日志，温度升高、频率降低只表明需要进一步核对 |
| [两份记录 · Overlapping traces](overlap-en.html) | Frame intervals and sensor readings share part of a time window. They remain separate |
| [厂商驱动说明](driver.html) | RTX 5070 与驱动版本匹配，区分厂商通用问题与本次诊断 |
| [个人记录对照](cases.html) | 按同版本、同问题、同场景汇总所选摘要的单项复测。区分仍复现和暂未复现 |
| [意外断电](power-loss.html) | 暂停复测，整理记录并联系设备技术支持 |
| [独立备份校验](cache-verify.html) | 只核对清单与副本，保留已有冲突项，不发恢复令牌 |
| [精确选择缓存](cache-targeted.html) | 仅选定 DirectX D3DSCache 和 NVIDIA DXCache，未授权其他目录 |

## v0.7.0 场景与趋势 · New in v0.7.0

| 样例 | 重点 |
|---|---|
| [家园掉帧](performance.html) | 查看同一时段的帧率与 GPU 占用，区分异常前后，尝试只调整一项 |
| [拍照时卡顿 · Frame intervals in English](frames-en.html) | Separate application and display intervals, long frames, 1% Low and P99 |
| [申请限时监测](monitor.html) | 没有现成读数时，先列出两分钟采样的范围和确认语 |
| [衣柜换装闪退](wardrobe.html) | 没有对应报错时先核对具体操作和时间 |
| [多轮复测](retests.html) | 对照首次诊断、关闭悬浮窗后复现、降低贴图后暂未复现的记录 |

## 清理与恢复

| 样例 | 重点 |
|---|---|
| [只能查看缓存](cache-readonly.html) | 只看 DirectX 缓存数量和大小，不提供删除步骤 |
| [着色器报错](cache.html) | 同样是清理缓存，故障诊断会另外解释编译失败的依据和局限。清理前仍须核对目标和备份，再次确认 |

## 独立画质咨询

三份报告使用同一模拟配置，桌面 RTX 3060 12 GB、Ryzen 5 5600 和 16 GB 内存，目标为 2560×1440、60 FPS。实际使用时默认先在对话中给出设置，需要时才导出报告。

| 样例 | 重点 |
|---|---|
| [画面优先](quality-visuals.html) | 保留服装贴图和场景细节 |
| [兼顾两者](quality-balanced.html) | 贴图、特效和视距选高，阴影和反射选中 |
| [流畅优先](quality-smooth.html) | 降低阴影和反射，缩短视距。三个方案都保留同一硬件参考档位，不承诺实际帧率 |

## 闪退、无响应和系统稳定性

| 样例 | 重点 |
|---|---|
| [P3 两次故障](P3.html) | 较早的设备移除与较新的内存分配失败分开判断。后者显存占用 15320 MB，预算 14200 MB。只调整一项画质 |
| [游戏无响应](hang.html) | 事件 1002 能确认窗口无响应。具体原因和最后是否恢复仍需玩家反馈 |
| [卡在加载界面](loading.html) | 先问停在哪个界面、等待时长和进度变化。缺少对应记录时不建议清理缓存 |
| [系统异常](system.html) | 蓝屏或整机重启和严重 WHEA 事件触发暂停复测。两种模式均只引导查看已有记录、联系设备支持 |
| [监测数据与硬件检查](stability.html) | 对照游戏加加读数、WHEA 19 已纠正事件、降压与 EXPO 反馈。单次温度不能确定是否过热 |
| [悬浮窗与录制](software.html) | 已知游戏加加悬浮窗开启，暂停 OBS 录制没有改善。只核对一项相关功能 |
| [下载与加速器](network.html) | 核对下载失败时的线路和错误码，不改系统代理或关闭安全软件 |
| [证据不足](empty.html) | 说明缺少的信息，两栏都没有合适操作时不要求确认 |
| [英文界面 · English report](english.html) | 与 P3 对应的英文说明和确认语。原始引文保留原语言 |

## 复测与结果

| 样例 | 重点 |
|---|---|
| [与上次诊断对比](comparison.html) | 两份合成摘要比较同一场景、版本、时长和故障时间。明确关闭悬浮窗后仍出现问题。展开详细依据可看两次的读数 |
| [仍然闪退](still.html) | 避免重复刚做过且无效的操作 |
| [暂未复现](improved.html) | 记录观察时长，不宣称已修复 |
| [客服草稿](support.html) | 当前没有可执行权限。玩家自行检查隐私并决定是否提交 |
| [只确认 A1 的结果](result.html) | 对应 P1 的模拟结果。A1 采样完成、A2 跳过，保持原编号且不再显示授权按钮。检查完成不等于游戏问题解决 |

## 如何验证样例

[生成器](../../tools/render_samples.py) 使用测试数据和正式的诊断、授权与渲染代码生成上述报告。[自动化测试](../../infinity-nikki-doctor/tests/test_release_06.py)检查双模式内容、授权状态和安全提示。[浏览器检查](../../tools/check_reports.py)在 Chromium 和 Firefox 中离线验证桌面与手机宽度下的交互，并在 Chromium 下检查 A4 打印效果。运行方法见[贡献指南](../../CONTRIBUTING.md)。

这些检查只验证报告内容和交互。玩家仍需在相同场景下复测，才能判断某项调整是否有帮助。
