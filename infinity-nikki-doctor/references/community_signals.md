# 社区线索与着色器缓存排查

社区反馈可提示复测方向。说明来源、受影响的场景、玩家实际开启的功能，以及还缺少什么证据。报告中的「社区高频」是线索类别，不代表统计发生率。引用游戏公告或引擎资料时，区分原文确认的事实与对当前设备的推断。

## 后台程序、覆盖层与远程显示

- Epic 的 UE-148289（`assets/official_links.json` 中的 `ue_issue_afterburner_rtss`）记录了特定环境中运行 MSI Afterburner 或 RTSS 时打开 UE 项目出现 GPU 崩溃的案例。它不能证明《无限暖暖》中的同类报错由该软件引起。
- `scripts/collect_processes.py` 匹配已知进程名和窗口标题关键词。Discord、Xbox Game Bar、OBS、NVIDIA Overlay、游戏加加或小黑盒等命中时，先核对故障期间是否开启了悬浮窗、录屏或串流。普通 `nvcontainer` 服务不足以证明启用了覆盖层。即使命中程序，也无法由此确认它已挂接游戏。
- 若故障与切屏、录制或叠加显示同时出现，可由玩家暂时关闭一项相关功能，在相同条件下复测并记录结果。复用已经做过的对照，不重复要求退出无关软件。工具不终止进程。
- 远程控制软件可能带有虚拟显示适配器（`virtual_remote`）。核对故障发生在本地屏幕还是远程串流期间。虚拟屏不计入物理独显数量，也不能据此判断独显异常。

## 何时考虑缓存

| 观察 | 下一步 |
|---|---|
| 固定进度停滞、更新后首次启动变慢、刚进入新区域时卡顿 | 确认持续时间、能否恢复、是否仍在下载或编译。仅凭等待时间或缓存体积无法确认缓存损坏。 |
| 同一时段出现着色器编译失败或图形管线状态创建失败 | 结合驱动与游戏版本核对报错。若考虑清理通用缓存，先向玩家说明范围、重建成本与恢复限制。 |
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

由宿主代办时，首次授权只允许预览。只想查看占用时到此结束。写入前需核对游戏和启动器已退出、目标与备份位置，并单独取得本轮确认。清理前备份并校验，恢复时只补回缺失且校验通过的文件。发生冲突时保留现有文件。流程和异常处理见[清理与恢复安全说明](m1_clean_safety.md)及[命令说明](../scripts/clean_README.md)。

通用缓存供多个程序使用。清理后首次启动或进入新场景可能因重新编译着色器而变慢，其他程序也可能受影响。备份不能保证撤销清理后产生的所有变化。

## 游戏私有文件的读取边界

- `scripts/collect_game_layout.py` 统计游戏 `Saved` 下 `PSOVersion.ini` 的文件元数据、`PaperBin` 目录和 `*.upipelinecache` 文件信息。
- 当配置探针运行时，`scripts/collect_game_config.py` 可从符合条件的明文 `PSOVersion.ini` 读取白名单键 `PreCompiledPSOVersion`。遇到 `_XYP_` 私有编码则报告 `private_encoded`，不解密。读到值为 `0` 仅说明配置状态，不能据此推断是谁改过文件或是否设置了只读属性。
- 这些对象均在清理范围之外。手改 PSO 配置、改写只读属性或删除游戏私有缓存可能影响加载、更新和完整性校验。工具不执行这些操作。出现光追报错时核对当前版本和游戏内开关，历史修复条目只说明当时的适用范围。
