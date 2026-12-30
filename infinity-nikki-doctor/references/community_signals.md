# 后台程序与着色器缓存排查

先说明本机实际记录到了什么，再检查对应的故障时间、游戏场景和启用的功能。引用官方资料时核对版本、设备和触发条件。任何对故障诱因的推断都应附上验证方法。

## 后台程序、覆盖层与远程显示

- Epic 的 UE-148289（`assets/official_links.json` 中的 `ue_issue_afterburner_rtss`）记录了特定环境中运行 MSI Afterburner 或 RTSS 时打开 UE 项目出现 GPU 崩溃的案例。它不能证明《无限暖暖》中的同类报错由该软件引起。
- `scripts/collect_processes.py` 匹配已知进程名和窗口标题关键词。Discord、Xbox Game Bar、OBS、NVIDIA Overlay、游戏加加或小黑盒等命中时，先核对故障期间是否开启了悬浮窗、录屏或串流。普通 `nvcontainer` 服务不足以证明启用了覆盖层。即使命中程序，也无法由此确认它已挂接游戏。
- 若故障与切屏、录制或叠加显示同时出现，可先记录原设置，暂时关闭一项相关功能并在相同场景复测。暂停录制会影响素材保存，测试后从同一入口恢复。记录测试次数、时长及是否再次出现相同错误，复用已有结果。
- 诊断脚本只读进程信息。确认某个应用与故障冲突且玩家已保存工作后，具备界面操作能力的助手可按 [Windows 单项修复](windows_repairs.md) 预览 `quit_app`，经单独确认后从应用菜单正常退出。遇到保存提示由玩家决定，不强制结束进程。
- 远程控制软件可能带有虚拟显示适配器（`virtual_remote`）。核对故障发生在本地屏幕还是远程串流期间。虚拟屏不计入物理独显数量，也不能据此判断独显异常。

## 何时考虑缓存

| 观察 | 下一步 |
|---|---|
| 固定进度停滞、更新后首次启动变慢、刚进入新区域时卡顿 | 确认持续时间、能否恢复、是否仍在下载或编译。仅凭等待时间或缓存体积无法确认缓存损坏。 |
| 同一时段出现着色器编译失败或图形管线状态创建失败 | 该错误只定位失败环节，不能确认缓存损坏。结合驱动、游戏版本和渲染接口核对报错。若考虑清理通用缓存，先说明范围、重建成本与恢复限制。 |
| `LogPakFile`、`LogIoStore` 出现读取失败、签名或哈希不匹配 | 优先核对对应平台的资源修复或完整性验证入口。通用着色器缓存清理无法修复损坏的游戏资源包。 |

`cache_corruption` 是诊断分类名，涵盖着色器、管线和资源包异常。缓存较大、目录存在或驱动版本变化都不能单独支持清理。签名判定见[崩溃证据与关联](m2_crash_signatures.md)。

## 只读清单与清理范围

`scripts/run_diagnosis.py` 可列出缓存状态、数量、大小和修改时间，不会调用清理器。独立入口 `scripts/clean_cache.py` 只允许处理下列位于 `%LOCALAPPDATA%` 的七个目录。

| 分组 | 允许清理的相对目录 |
|---|---|
| DirectX | `D3DSCache` |
| NVIDIA | `NVIDIA\DXCache`、`NVIDIA\VkCache`、`NVIDIA\GLCache` |
| AMD | `AMD\DXCache`、`AMD\GLCache` |
| Intel | `Intel\ShaderCache` |

Steam 库中的 `steamapps\shadercache`、引擎共享的 `UnrealEngine\Common\DerivedDataCache` 和 `%ProgramData%\NVIDIA Corporation\NV_Cache` 仅可列入只读清单。以清理器的白名单及本次所选分组为准。

游戏运行时也可预览占用。由助手代办清理或恢复时，首次授权只允许预览。要写入时，先确认游戏和启动器已退出，核对最新预览中的目标、备份位置和风险，再单独确认。清理前备份并校验，恢复时只补回缺失且校验通过的文件，保留冲突项。详见[清理与恢复安全说明](m1_clean_safety.md)及[命令说明](../scripts/clean_README.md)。

通用缓存供多个程序使用。清理后首次启动或进入新场景可能因重新编译着色器而变慢，其他程序也可能受影响。备份不能保证撤销清理后产生的所有变化。

## 游戏私有文件的读取边界

- `scripts/collect_game_layout.py` 统计游戏 `Saved` 下 `PSOVersion.ini` 的文件元数据、`PaperBin` 目录和 `*.upipelinecache` 文件信息。
- 当配置探针运行时，`scripts/collect_game_config.py` 可从符合条件的明文 `PSOVersion.ini` 读取白名单键 `PreCompiledPSOVersion`。遇到 `_XYP_` 私有编码则报告 `private_encoded`，不解密。读到值为 `0` 仅说明配置状态，不能据此推断是谁改过文件或是否设置了只读属性。
- `Engine.ini` 有自定义值时，核对变更时间与游戏内选项。保留文件原样，不要求玩家改名、删除或重写。单凭配置差异不能判断来源或故障原因。
- 这些对象均在清理范围之外。手改 PSO 配置、改写只读属性或删除游戏私有缓存可能影响加载、更新和完整性校验。工具不执行这些操作。出现光追报错时核对当前版本和游戏内开关，历史修复条目只说明当时的适用范围。
