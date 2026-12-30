# 官方资料、适用版本与故障代码

游戏公告用于确认特定版本的配置表、修复记录和帮助入口。Microsoft、Epic 与硬件厂商文档用于解释错误码和机制。引用资料时说明来源、版本及触发条件，区分官方资料、本机证据和技术推断。

## 发布前复核（源码仓库）

- 维护配置基线时，逐项比对公告全文中的发布日期、适用版本及三档 PC 的 CPU、显卡、内存和系统要求。核实后同步 `assets/tier_map.json`、`assets/official_links.json` 与本页。只有摘要、跳转页或空壳页面时保留原 `baseline_reviewed_on`，标注未确认项。
- 核对 `assets/official_known_issues.json` 的 `source_link_key`、原文、适用版本和修复状态，检查引用链接与双语报告。在源码仓库的 Skill 目录中，可用 `tests/test_official_verification.py` 和 `tests/test_references.py` 验证核验规则。发行包不含测试目录。更新复核日期前仍需核对官网全文。
- 内置资料记录的 3.0 配置表复核日期为 **2026-12-28**。配置表依据 `news/1173` 正文。版本和驱动说明分别记录复核日期，不能据此声称已查遍帮助中心或确认当前没有新公告。

诊断脚本离线运行。需要核实近期变化且宿主能够访问来源时，可按[资料核验说明](official_verification.md)制作快照并通过 `--official-snapshot` 传入。未提供快照时使用内置基线，明确复核日期与局限。采用哪份配置表以 `official_verification.tier_source` 和 `effective_tiers` 为准。`reference_sources` 仅记录厂商资料，不改写游戏官方档位或修复状态。

## 1. PC 环境和官方帮助入口

`assets/official_links.json` 收录来源键和实际地址。下列内容沿用项目收录的帮助与安装说明（`game_help_official`、`game_config_announcement`、`game_pc_required_guide`）。按对应故障选取检查项。

- **磁盘与资源**　历史说明建议预留 60 GB 以上。`scripts/collect_storage_path.py` 按 `MIN_FREE_SPACE_GB = 60` 检查可用空间。更新解压或额外资源包可能需要更多空间，结合启动器当前提示核对。3.0 更新预告（`game_3_0_update_notes`）介绍了资源管理入口，可核对实际可用的区域、服装或功能资源。
- **安装路径**　旧版安装说明建议尽量避免非英文字符或特殊字符。路径含中文只能提示核查兼容性，不能据此确认故障或要求迁移游戏。
- **图形设备与驱动**　双显卡设备可核对游戏实际使用的显卡、Windows 图形首选项及厂商驱动说明。提示 `Known issues with graphics driver` 时记录设备型号、驱动版本和提示原文，核对适用范围。Windows Update 显示无更新不能证明当前驱动最适合游戏。
- **启动、黑屏与下载**　先区分无法下载、初始化失败、加载停滞和进入游戏后的异常退出。游戏文件报错可核对官方启动器修复或 Steam 完整性验证（`steam_verify_integrity`）。本地配置差异未必代表资源损坏。仅凭黑屏不建议关闭防护、添加排除项或卸载系统更新。

## 2. 内置 PC 配置基线

3.0《机型配置说明》（`game_tier_spec_3_0`，`news/1173`，2026-11-25）的三档配置存放在 `assets/tier_map.json`，数据版本为 `2.0`。

| 官方配置与键 | 参考 CPU | 参考 GPU | 内存 | 系统要求 |
|---|---|---|---|---|
| 平衡配置 `balanced` | i5 6600 / R5 1600X | GTX 1060 6GB / RX 580 8GB / Arc A380 | 16GB | Windows 10 22H2 及以上 |
| 精致配置 `refined` | i7 6700 / R5 2600 | RTX 2060 / RTX 3050 Laptop / RX 5700 XT / Arc A580 | 16GB | Windows 11 24H2 及以上 |
| 极致配置 `ultra` | i7 10700 / R5 5600 | RTX 3060 / RX 7600 XT / Arc A750 | 16GB | Windows 11 24H2 及以上 |

### 解读显卡参考档位

- `scripts/parse_quality_budget.py` 优先匹配生效表中的显卡型号。公告注明显存容量时，还要核对容量。内存与显存比较允许 5% 的采集容差，这是工具的比较规则。内存和系统版本差异单列，显卡匹配不能证明整机全部达标。
- 公告未列出的型号，只有在生效表与内置显卡参考条件一致时，才可使用 `gpu_reference.reference_rules` 推算。例如，桌面 RTX 5070 可按现有规则参考极致档，属于**技术推断**。标记 `comparison_only` 的规则仅供对照。未列名的移动型号还需核对显存与功耗。
- `tier_basis="official_gpu_match"` 同时用于直接匹配和型号推算，解读时结合匹配依据与证据等级。无法可靠定位时保留未知。诊断中的 `settings_reference`、`vram_reference` 是补充估算。
- 硬件参考档位、游戏内实际设置和性能建议分别说明。图像子项的 `level_labels` 将 0–3 映射为低、中、高、极致。具体画质建议与显存上限估算不构成官方帧率承诺。

历史资料中，1.0 的 `news/67` 与 `news/76` 使用支持、推荐两档。1.5 优化说明 `news/317` 介绍画质细节与图形技术。2.5 配置说明 `news/854` 使用平衡、精致、极致三档。解释旧记录时按对应版本核对。

## 3. 已知问题与修复状态

`fixed_in_version_notes` 表示版本说明明确列为已修复。`acknowledged_in_statement` 仅表示资料提及，`fixed_in_version` 为空。相似关键词只能提示核对版本和触发条件。

| 来源 | 资料中记录的现象 | 可确认的范围 |
|---|---|---|
| 1.0 版本说明 `game_1_0_patch_notes` | 部分 PC 开启光追后闪退，部分设备获取奇想星或进入「停电大抢救」时闪退，部分机型登录界面与服务器断开 | 1.0 说明列为已修复。新版本出现相似现象时另查本轮证据。 |
| 1.5 官方账号历史专栏 `game_1_5_statement` | 登录初始化失败、闪退、分辨率异常，以及星海、无忧岛、无题之地等区域材质与灯光表现问题 | 第三方平台发布的历史声明，未逐项给出修复版本。不能充当本次官网全文核验。 |
| 2.5 更新说明 `game_2_5_update_notes` | 搭配比拼使用推荐搭配时闪退、部分相机动作导致模型异常 | 2.5 说明列为已修复。模型显示异常本身不能证明游戏崩溃。 |
| [2.10 版本记录](https://infinitynikki.infoldgames.com/zh-TW/news/134) | 金鬃逐晓或独角誓约骑乘中切换捕虫可能无法脱离骑乘 | 仅涉及该操作组合，先区分键位、角色动作和窗口无响应 |
| [2.11 家园](https://infinitynikki.infoldgames.com/zh-TW/news/138) 与 [工坊、活动](https://infinitynikki.infoldgames.com/zh-TW/news/140) | 家具染色后家园建造无法保存、订制工坊界面卡住、收集赠礼候鸟时交互距离异常 | 分别核对保存步骤、具体界面或活动对象。不能用来解释所有建造、换装或活动问题 |
| [3.0 资源说明](https://infinitynikki.infoldgames.com/zh-TW/news/156) | 传送、地图、家园、活动、拍照或衣柜加载时可查看「设置 → 资源管理」的相关资源状态 | `guidance` 仅提示 PC 功能，不能据此认定文件损坏或该版本有已知故障 |
| 3.0 两轮维护 | 11 月 27 日上线及 12 月中旬计划维护 | `maintenance` 仅按对应区服和故障时间核对，见 [网络排查](network_and_cases.md) |
| 通用帮助 `game_help_official` | 核对空间、独显和驱动 | 仅供环境排查。`official_3_0_launch_download_failure` 的记录类型为通用帮助，不能据其标识推断 3.0 存在已确认的下载缺陷。 |

[版本资料](../assets/version_notes.json) 的复核日期为 2026-12-29，含 20 条按问题、场景或区服拆分的记录。按已知主次版本匹配，允许相同版本系列的点更新。没有版本或交互不符时不宣称命中。若 2.5 换装闪退尚未确认是否使用推荐搭配，只能询问触发步骤。历史关键词参考与已匹配的同一问题按标识去重，不能因此增加诊断把握或触发修复。

有光追相关报错时可核对当前版本、游戏内开关和复现条件。工具可在配置检查中读取明文 `PSOVersion.ini` 的 `PreCompiledPSOVersion`，不修改该值、文件属性或私有缓存。详见[后台程序与缓存边界](community_signals.md)。

## 4. DXGI、NTSTATUS 与运行库

内置 34 个报错标签，包括带来源名称的 [Win32](https://learn.microsoft.com/en-us/windows/win32/debug/system-error-codes--0-499-)、[Windows Sockets](https://learn.microsoft.com/en-us/windows/win32/winsock/windows-sockets-error-codes-2) 与 [WinHTTP](https://learn.microsoft.com/en-us/windows/win32/winhttp/error-messages)。例如 `Win32 23`、`WSA 10061`、`WinHTTP 12030` 分别表示数据校验、连接被拒绝及连接错误。不要把孤立数字当成已核实的系统错误，或把系统码写成游戏专属错误码。只有明确来源和原文后才使用 `--error-code`。

错误码来源包括 `ms_dxgi_error_doc`、`ms_com_dxgi_error_zh`、`ms_ntstatus_erref_doc` 和 `ms_c000007b_diag_blog`。

| 代码 | 含义与核查方向 |
|---|---|
| `0x887A0005` DEVICE_REMOVED | 原图形设备不可用。结合设备移除原因和同一时段的系统记录分析。 |
| `0x887A0006` DEVICE_HUNG | 设备处理应用提交的命令时出现异常。单凭此码无法确认硬件故障。 |
| `0x887A0007` DEVICE_RESET | 设备重置。结合提交命令、驱动与同期负载核对，无法直接归因于后台程序。 |
| `0x887A0020` DRIVER_INTERNAL_ERROR | 驱动发生内部错误。记录版本和复现条件。 |
| `0xC0000005`、`0xC0000409` | 访问冲突、栈缓冲区溢出或快速失败等异常。需结合故障模块和上下文。 |
| `0xC000007B` STATUS_INVALID_IMAGE_FORMAT | 映像格式无效，可核对应用与 DLL 架构。该码不能单独证明缺少 VC++。 |
| `0xC0000135` STATUS_DLL_NOT_FOUND | 未找到所需 DLL。结合具体名称，如 `VCRUNTIME140_1.dll`、`MSVCP140.dll`，定位依赖。 |
| `0xC000012F`、`0xC0000428`、`0xC0000221` | 分别涉及映像格式、映像哈希和校验和。核对失败文件的来源及对应的官方修复入口。 |

确认 VC++ v14 组件缺失或需要修复时，使用 `ms_vc_redist_official_doc` 核对适用架构及微软官方安装器。工具不从第三方 DLL 站点获取文件，不替换游戏或系统目录中的 DLL，也不自动安装运行库。

## 5. Windows 事件和 UE 崩溃报告

- `ms_live_dump_0x141_doc`、`ms_live_dump_0x117_doc` 与 `ms_live_dump_codes_ref` 说明了视频引擎和显示驱动超时。WER 中的 LiveKernelEvent 141 或 117 可与游戏侧记录对照，不能单凭实时内核转储认定发生过蓝屏。
- `ms_get_winevent_doc` 说明事件查询方法。Application 1000、1001 可包含故障模块与异常码。Application Hang 1002 和 WER AppHang 反映无响应，是否恢复或退出仍需确认。Display 4101 表示显示驱动停止响应后恢复，Kernel-Power 41 表示上次没有正常关机。
- 结合 `ms_whea_doc`、`ms_tdr_doc` 核对硬件事件与超时机制。出现蓝屏、意外重启或严重硬件错误时，建议保存工作、暂停刻意复现并联系设备支持。工具不更改 TDR 或其他注册表策略。
- `epic_gpu_crash_guide`、`epic_gpu_crash_guide_en`、`epic_crash_reporting_zh` 解释 UE 图形崩溃与崩溃报告。工具按白名单提取崩溃上下文字段，独立探针可打开 `.dmp` 解析有限的结构信息，不读取转储内存载荷。见[证据解析](m2_crash_signatures.md)和[GPU 故障判断](ue5_gpu_crash.md)。
- `ue_issue_afterburner_rtss` 是 Epic 记录的特定项目案例。玩家设备上出现同类工具时仍需核对实际开启的功能与时间。

## 6. 设置与驱动入口

`ms_learn_launch_settings_doc` 收录 Windows 设置 URI。项目中的 `ms-settings:display-advancedgraphics`、`ms-settings:display` 和 `ms-settings:about` 用于提示玩家定位设置页。不同 Windows 版本的菜单可能不同，工具不自动打开设置或改写显卡首选项。

厂商驱动入口在 `assets/official_links.json` 中分别为 `nvidia_drivers_official`、`amd_drivers_official` 和 `intel_drivers_official`。结合显卡型号、系统版本和厂商支持范围核对，工具不自动下载、安装或卸载驱动。
