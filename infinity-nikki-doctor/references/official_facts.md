# 官方确认事实库（【官方确认】）

## 发布前复核

- 维护时由宿主查阅原始公告全文，核对发布日期、适用游戏版本和三档 PC 的 CPU、显卡、内存及系统要求。核实后同步 `assets/tier_map.json` 的基线与复核日期、`assets/official_links.json` 和此文。仅有搜索摘要、跳转页或空壳页面时保留原复核日期并标注未核实项。
- 检查 `assets/official_known_issues.json` 的来源键、适用版本、原文和修复状态。保留旧版本语境。厂商说明和社区来源独立记录，不据此改写游戏公告。核查失效链接、对照两个语言的报告，再运行官方核验及来源测试。
- 2026-12-27 已对照 `news/1173` 全文复核 3.0 三档 PC 配置，未发现与内置表的差异。`news/109` 与繁中 `news/115` 为历史版本资料。此次访问帮助中心只得到页面外壳，以下帮助步骤沿用已有资料，使用时请核对原文和版本。此次维护无法确认是否存在更新的配置公告。

本文件仅收录游戏官方帮助页/公告、Epic/引擎厂商官方文档、Microsoft Learn 官方文档明确确认的事实、错误码含义与排查入口。报告中的三级标记 `【官方确认】` 只能引用本文件内容，**不得把社区偏方、未标修复版本的公告表述或经验推断写入本文件**。

## 1. 官方 PC 排查三步（来源：官方帮助页 `help2.html`）
官方帮助页（`game_help_official`）给出的闪退排查顺序收敛为三项：
1. **检查预留存储空间**：建议 PC 端预留存储空间为 **60GB 以上**（`MIN_FREE_SPACE_GB = 60` 的依据）。
2. **检查是否切换至独立显卡模式**：给出 N 卡（NVIDIA 控制面板 / Windows 图形设置）与 AMD 显卡切换至独立显卡的官方路径说明。
3. **在独立显卡模式下更新显卡驱动**：确认驱动为最新或适配稳定版本；驱动应去厂商官网核对，Epic 建议不要只依赖 Windows Update 判断驱动新旧。

## 2. 官方配置门槛沿革与当前三档标准（必须区分历史版本，不可混用）

### 2.1 当前生效基线：3.0《机型配置说明》（`game_tier_spec_3_0`，`news/1173`，2026-11-25，适用版本 `3.0`）
官方按 **PC 硬件配置门槛**明确给出三档，结构落盘于 `assets/tier_map.json`（`schema_version: "2.0"`）：

| 官方配置名称 | 报告基准档位标签（key） | 参考 CPU | 参考 GPU | 内存 | 官方 OS 要求 | 存储 |
|---|---|---|---|---|---|---|
| 平衡配置 | 平衡档（`balanced`） | i5 6600 / R5 1600X | GTX 1060 6GB / RX 580 8GB / Arc A380 | 16GB | Windows 10 22H2 及以上 | 推荐 SSD |
| 精致配置 | 精致档（`refined`） | i7 6700 / R5 2600 | RTX 2060 / RTX 3050 Laptop / RX 5700 XT / Arc A580 | 16GB | Windows 11 24H2 及以上 | 推荐 SSD |
| 极致配置 | 极致档（`ultra`） | i7 10700 / R5 5600 | RTX 3060 / RX 7600 XT / Arc A750 | 16GB | Windows 11 24H2 及以上 | 推荐 SSD |

**判定规则（与报告一致）**：
- **硬件门槛 ≠ 游戏内画质子项数值**：平衡/精致/极致是官方定义的**配置参考档**；游戏内「设置 → 图像」的画质子项档位为低/中/高/极致（`level_labels`：`0=低, 1=中, 2=高, 3=极致`）。Skill 把硬件参考档映射为同名基准建议档位（平衡档/精致档/极致档）。
- **显卡对照基准**：RTX 5070 高于极致参考显卡 RTX 3060，官方基准建议档位为 **极致档**（同样定位或更高的硬件同理）。即使实测显存超预算或系统低于 Win11 24H2，也**只如实列出差异与候选稳定性对照**，不把官方建议档位下调成其它档。
- **官方列名 vs 型号外推**：`effective_tiers[].gpu` 来自生效公告的列名型号（【官方确认】），内置基线取 `assets/tier_map.json` 的 `tiers[].gpu`。仅当显卡门槛未变时才使用 `reference_rules`（如 `RTX 5070` 归极致参考）属于按同系档位定位做的对照规则，报告中 `tier_basis` 标明 `official_gpu_match`，说明文字解释匹配依据。完全未知显卡不硬编固定档位名。

### 2.2 官方口径沿革（说明“为什么初设两档与现在三档说法不同”）
- **1.5 优化动向**（`game_1_5_optimization`，`news/317`，2025-04-28）：官方在优化说明中给出支持/推荐/极致参考图，正文写明“在精致和极致的画面设置下”，并引入「后期质量」（`sg.PostProcessQuality`）、DLSS 超分与 Reflex 等说明；其中极致参考显卡为 RTX 3060 / RX 7600 XT / Arc A750。
- **2.5《机型配置说明》**（`game_tier_spec_2_5`，`news/854`，2026-04-23）：官方明确将 PC 配置档位调整为 **平衡配置 / 精致配置 / 极致配置** 三档名称。
- **1.0 公测初设（历史两档，仅作历史说明）**（`game_config_announcement` → `news/67` 2024-12-03 与 `game_1_0_faq` → `news/76`）：当时给的是「支持配置」与「推荐配置」两档**硬件门槛**（GTX 1060 / RX 590 / Arc A380 与 RTX 2060 / RX 5700 XT 等，16GB，Win10 22H2 及以上）。`assets/official_links.json` 中 `game_config_announcement` 标签已注明为“1.0 初设历史基线”，**严禁**再把这里的“推荐配置”（RTX 2060 档）当成 3.0 时期的通用“推荐档”，更严禁把 RTX 5070 归为那一档。

### 2.3 通用安装与运行环境官方提示（`news/67` / 帮助中心 `help2.html`）
- **运行内存门槛**：16GB 及以上（报告以 16GB 作为物理内存门槛核对线；考虑系统保留占用，15.6GB 左右实测容量按容差判满足，不误判）。
- **安装路径**：自定义安装路径中“尽可能避免非英文字符或特殊字符”。因此非 ASCII 路径属于官方明确提示的高危项。
- **预留空间**：建议预留 **60GB** 以上。

## 3. 官方已确认的闪退与异常记录（版本化口径，严禁夸大修复状态）
结构化数据落盘于 `assets/official_known_issues.json`，每条显式区分 `status`：

### 3.1 `fixed_in_version_notes`（官方版本说明明确列为“已修复”）
来源：1.0 版本说明 `news/109`（`game_1_0_patch_notes`）。官方在 1.0 版本说明中称《无限暖暖》是“首款尝试以 UE5 引擎开发移动端乃至多平台”的产品，性能优化是长期课题，并明确列出以下已修复闪退项：
1. `official_1_0_raytracing_crash`：部分 PC 端开启**【光线追踪】**后导致闪退的问题（`fixed_in_version: "1.0"`）。
2. `official_1_0_wishing_orb_crash`：部分设备**获取奇想星后**闪退的问题（`fixed_in_version: "1.0"`）。
3. `official_1_0_blackout_rescue_crash`：部分设备**进入【停电大抢救】关卡**时闪退的问题（`fixed_in_version: "1.0"`）。

**Skill 标准指引口径**：
- 若用户当前客户端版本未知或疑似旧版，第一建议是通过官方启动器**更新至当前最新版本**，并在游戏内做“关闭光线追踪”单变量 A/B 对照。
- 对已在最新版仍复现的情况，**劝阻套用改 `PSOVersion.ini`（`PreCompiledPSOVersion=0`）并置只读等过时社区偏方**（官方 1.0 已修复该特定光追问题，过时偏方可能引入新副作用；Skill 自身永不读取/修改该文件）。

### 3.2 `acknowledged_in_statement`（官方致歉信/说明中提及，原文未逐一标明修复版本号）
来源：1.5 版本致歉信（`game_1_5_statement`，Bilibili 官方专栏 `cv41507111`）。
1. `official_1_5_login_init_and_resolution`：提及“**登录初始化失败、闪退、画面分辨率异常**”（`fixed_in_version: null`）。
2. `official_1_5_region_material_lighting`：提及星海、无忧岛、无题之地等区域的**材质与灯光表现问题**（`fixed_in_version: null`）。

**诚实表述铁律**：
- 此类条目在报告与 `official_issue_matches` 中 `fixed_in_version` 恒为 `null`，Markdown 显示为 **“无（原文未标修复版本）”**，状态文案明确写“官方说明提及，原文未标修复版本；请以最新官方公告为准”。
- **绝不**把 `acknowledged_in_statement` 写成“已在 X 版本修复”（`fixed_in_version_notes` 与 `acknowledged_in_statement` 必须严格区分）。
- “登录初始化失败”同时具有官方服务端/版本因素与本地运行库初始化可能，归入“核对官方公告/客服 + 启动器修复 + 检查运行库”组合指引，而不是盲目清缓存。

## 4. 微软官方 DXGI 错误码与 NTSTATUS 口径（M2 签名【官方确认】依据）
来源：`ms_dxgi_error_doc`（DXGI 错误码）、`ms_com_dxgi_error_zh`（COM/DXGI 中文错误码）、`ms_ntstatus_erref_doc`（MS-ERREF Windows 协议 NTSTATUS 官方列表，URL 末段 UUID `596a1078-e883-4972-9bbc-49e60bebca55` 为文档永久标识，**脱敏时必须保留完整 URL 不改成 `<GUID>`**）：

- **`0x887A0005` `DXGI_ERROR_DEVICE_REMOVED`**：显卡设备已移除（物理拔出、驱动停止响应被重置、硬件/驱动/超频或系统级 GPU 超时导致设备丢失）。微软与 Epic 均将其作为 GPU 崩溃核心识别码。注意：错误码本身【官方确认】，但具体触发诱因（超频、驱动 bug、显存换页压力、后台软件干扰）属于后续排查推断，不能单凭一个码断定硬件损坏。
- **`0x887A0006` `DXGI_ERROR_DEVICE_HUNG`**：GPU 未能及时完成提交的命令（常见于单帧负载超时/TDR、驱动卡死或超频不稳）。
- **`0x887A0020` `DXGI_ERROR_DRIVER_INTERNAL_ERROR`**：显卡驱动内部错误。
- **`0x887A0007` `DXGI_ERROR_DEVICE_RESET`**：设备重置。Epic 与微软官方均指出它**很可能是由同时运行的其他应用程序**（异常命令提交/并发 GPU 负载）引起，因此引导优先排查并发 3D 负载、录屏/串流/覆盖层软件，而非直接判游戏或显卡损坏。
- **NTSTATUS 状态码**（MS-ERREF 官方定义）：
  - `0xC0000005`（访问冲突）、`0xC0000409`（栈缓冲区溢出/安全检查失败）等通用异常码：仅说明异常类型，需结合故障模块与上下文归因。
  - `0xC000007B` `STATUS_INVALID_IMAGE_FORMAT`：常见于 **32/64 位运行库或 DLL 位数不匹配**；微软开发者支持官方归档博客（`ms_c000007b_diag_blog`）专门讲解其诊断方法。
  - `0xC0000135` `STATUS_DLL_NOT_FOUND`：找不到所需 DLL（配合具体缺失 DLL 名如 `VCRUNTIME140_1.dll` / `MSVCP140.dll` 判断运行库缺失）。
  - `0xC000012F` `STATUS_INVALID_IMAGE_NOT_MZ`、`0xC0000428` `STATUS_INVALID_IMAGE_HASH`、`0xC0000221` `STATUS_IMAGE_CHECKSUM_MISMATCH`：映像格式/签名哈希/校验和不匹配，指向运行库或系统文件损坏、DLL 被替换等问题；建议官方 VC++ 运行库修复与系统/启动器完整性检查，**严禁引导用户去第三方“DLL 下载站”单下 DLL 覆盖系统目录或游戏目录**。

## 5. 微软 Live Dump（实时内核转储）代码口径（非蓝屏死机）
来源：`ms_live_dump_0x141_doc`（0x141 `VIDEO_ENGINE_TIMEOUT_DETECTED`）、`ms_live_dump_0x117_doc`（0x117 `VIDEO_TDR_TIMEOUT_DETECTED`）、`ms_live_dump_codes_ref`（内核实时转储代码参考）：
- **Live Dump（实时转储）不是蓝屏崩溃**：系统捕获问题时未发生致命 BugCheck 蓝屏停机，只是记录了一个驱动/内核子系统异常现场。
- **`0x141`**：视频引擎超时检测（显示/GPU 引擎未及时响应）；**`0x117`**：视频 TDR 超时检测（显示驱动超时未恢复）。两者在 WER 中对应 `LiveKernelEvent`（常见 `Sig[0]=141/117`），与游戏侧 `DXGI_ERROR_DEVICE_REMOVED` 互为跨源印证。
- 微软 0x117 文档列出的常见诱因范围包括驱动更新/回归、显卡超频、内存兼容性/时序、散热、供电与后台程序负载等——报告中作为**排查方向对照**列出，不直接判定某硬件损坏。

## 6. 事件日志与 WER 只读查询官方依据
- **PowerShell `Get-WinEvent`**（官方文档 `ms_get_winevent_doc`）：使用 `-FilterHashtable @{LogName=...; ProviderName=...; Id=...; StartTime=...} -MaxEvents N -ErrorAction Stop` 由 Windows 事件日志服务在服务端过滤，是纯只读操作（Skill 从不调用 `Clear-EventLog`/`wevtutil` 清除日志）。
- `Application` 日志：Provider `Application Error`（事件 ID `1000`）与 `Windows Error Reporting`（事件 ID `1001`）可记录应用故障模块与异常码。Application Hang 1002 和 WER AppHang 可帮助确认窗口无响应；`System` 日志：Provider `Display`（ID `4101`，显示驱动停止响应并恢复）与 `Microsoft-Windows-Kernel-Power`（ID `41`）。
- **Kernel-Power 41 口径**：官方含义为“系统上次未正常关机即重新启动”，原因极广（断电、长按电源、硬件掉电、蓝屏后未生成转储、驱动崩溃等），**单独出现绝不作为游戏闪退根因定因依据**，只作上下文计数并在无其它证据时明确说明不能定因。
- WER 本地 `Report.wer` 是微软 Watson 错误报告公开文本格式（`Key=Value`，常见 UTF-16LE）；Skill 仅只读解析相关报告，跳过无关应用与反作弊报告，不回写或删除 WER 目录。

## 7. Visual C++ Redistributable 与 Epic 官方文档依据
- **VC++ v14 运行库**（`ms_vc_redist_official_doc`，Microsoft Learn《最新受支持的 Visual C++ Redistributable 下载》）：微软官方提供 x64/x86/arm64 安装包，已安装同名运行库时官方安装器支持“**修复（Repair）**”功能。Skill 仅给出官方 URL 与手动修复步骤，绝不自动下载、静默安装或打包 DLL。
- **Epic GPU 崩溃指南**（`epic_gpu_crash_guide` / `epic_gpu_crash_guide_en`）：GPU 崩溃常见分类（内容负载超时、驱动 bug、显存耗尽换页、硬件超频/过热、其他应用连带 GPU 超时等）、`LogD3D12RHI` 显存与驱动版本字段含义、识别 `GPU Crashed or D3D Device Removed` 与 `DXGI_ERROR_DEVICE_REMOVED`。
- **Epic 崩溃报告机制**（`epic_crash_reporting_zh`）：`CrashContext.runtime-xml` 是 UE 崩溃报告器生成的崩溃上下文文件；Skill 仅按白名单读取安全诊断字段，忽略个人账号/命令行等敏感字段，`.dmp` 二进制从不打开。
- **UE 官方已知问题库 UE-148289**（`ue_issue_afterburner_rtss`）：Epic 官方 Issue 跟踪库确认 MSI Afterburner / RTSS 在特定情况下引发 `GPU Crashed or D3D Device Removed`，链接为 Epic 官方域名；本 Skill 对社区叠加层风险仍按 `【社区高频】`（附 UE 官方 Issue 佐证）标注，保持分级严谨。

## 8. Windows `ms-settings:` URI 深链（仅文本展示依据）
来源：`ms_learn_launch_settings_doc`（Microsoft Learn《Launch settings (URI scheme)》官方 `ms-settings:` URI 支持表）。
- 本 Skill 使用的 3 个 URI 均来自该微软官方列表：`ms-settings:display-advancedgraphics`（高级图形/图形设置入口，Windows 11 支持；部分 Windows 10 版本名称不同，报告同时给出手动点击路径兜底）、`ms-settings:display`（显示设置）、`ms-settings:about`（系统关于，含高级系统设置入口）。
- **合规边界**：微软文档确认这些 URI 可由用户通过 Win+R“运行”框输入打开系统设置页，因此本 Skill **只在报告与引导卡中以反引号纯文本展示**（如 `` `ms-settings:display-advancedgraphics` ``），并同时给出鼠标逐步点击路径。**脚本、Skill 流程与代码绝不调用 `Start-Process`、`os.startfile`、`explorer.exe` 或 `webbrowser.open` 自动启动设置程序或浏览器**，也不写注册表 `UserGpuPreferences` 替用户指定独显。

## 9. 文件完整性与官方链接获取边界
- **Steam 验证游戏文件完整性**（`steam_verify_integrity`，Steam 官方帮助）：是处理资源损坏/缺失的标准动作；官方说明本地配置文件校验差异属正常现象，不应盲目替换。
- **边界**：Skill 不重实现 pak 哈希校验器（无官方完整清单，第三方重算极易误报），只在报告中给出官方启动器“修复”或 Steam“验证游戏文件的完整性”的手动点击路径。
- 内置可展示 URL 统一存放于 `assets/official_links.json`（带 `label` 和 `url` 的 HTTPS 链接及 `ms-settings:` 文本 URI）。执行 Agent 实时联网检索到的新官方公告 URL 则通过 `--official-snapshot` 快照的 `sources` 传入，经官方域名独立校验后进入报告 `official_verification.sources`。
- **联网分工**：所有 Python 脚本与报告生成器运行全程**零联网请求**、只展示链接纯文本、不自动打开浏览器或设置程序；联网检索由执行 Agent 用宿主工具完成（SOP 见 `references/official_verification.md`）。

## 10. 官方驱动下载入口（只展示、不代下）
- NVIDIA：`nvidia_drivers_official`（`https://www.nvidia.cn/geforce/drivers/`）
- AMD：`amd_drivers_official`（`https://www.amd.com/zh-cn/support`）
- Intel：`intel_drivers_official`（`https://www.intel.cn/content/www/cn/zh/download-center/home.html`）
Skill 绝不自动下载、安装或卸载显卡驱动，也不修改显卡控制面板设置。

## 11. 2.x / 3.0 版本口径补充（M4 知识库刷新）

以下条目用于解释 `assets/official_known_issues.json` 中新增记录的来源，避免把社区信息写成官方承诺。

- **官方 PC 必读指南**（`game_pc_required_guide`）：官方明确 `0xc000007b`／缺少 `MSVCP140.dll` 一类问题属运行库缺失，安装 `vc_redist.x64`；黑屏白屏建议**加入杀软白名单并点启动器【一键修复】**；若弹出 `Known issues with graphics driver` 提示，说明**引擎内置了驱动版本黑名单**，应按提示更换驱动版本。该提示可作为“驱动不匹配”的强信号。
- **3.0 资源管理**（`game_3_0_update_notes`）：PC 端新增资源管理入口（登录页右上角，或游戏内 `Pear-Pal > 设置 > 资源管理`），可按「全部/区域/功能/服装」分批下载或删除。磁盘空间紧张或疑似资源缺失时，优先走该入口，而不是重装整个游戏。60GB 预留口径在 3.0 仍适用。
- **1.6 PC 登录黑屏**　社区曾转述 Win11 24H2 更新后出现黑屏或卡加载，只有玩家截图时不能当成官方修复记录。先确认卡住的阶段和系统版本，不能据此建议卸载系统更新。
- **2.5 修复内容**（`game_2_5_update_notes`）：官方版本更新「修复内容」段落明确列有「搭配比拼玩法中使用【推荐搭配】功能有几率出现闪退」「PC 端部分教学说明界面卡住或显示异常」「【定格瞬间】/【大喵相机】部分动作导致暖暖模型表现异常」等条目，均可作为版本级已修复依据。
- **更新或资源异常**　区分下载失败、启动失败与进入游戏后才闪退。核对实际报错、剩余空间和官方帮助中心的适用说明。通用排查步骤不能作为已知问题或修复版本的证明。
- **分级纪律**：新增条目的 `source_link_key` 必须真实存在于 `assets/official_links.json`；凡链接指向社区贴者，`evidence_level` 必须是 `社区高频`，并在 `notes` 中说明“为何不是官方链接”。
