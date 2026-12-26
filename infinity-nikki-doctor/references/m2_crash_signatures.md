# M2 崩溃证据签名、日志/WER/事件日志口径与时间线关联说明

本文件说明 M2 只读崩溃证据采集与纯函数解析的依据、字段口径、三级证据分级与已知限制。所有官方错误码与文档链接均来自 Microsoft Learn / Epic Games 官方公开文档，URL 统一存放于 `assets/official_links.json`。

## 1. 四个证据来源与严格安全边界

| 来源 | 位置与范围 | 读取方式与上限 | 安全与隐私边界 |
|---|---|---|---|
| UE 运行日志 | `<游戏根>\X6Game\Saved\Logs`、`%LOCALAPPDATA%\X6Game\Saved\Logs`（及显式 `--log-path`），以及 `Saved\Crashes` 崩溃目录内 `.log` | 仅 `.log`/`.txt`；按 mtime 取最近 ≤16 个普通日志；每文件只读**头部 64 KiB** + **尾部 512 KiB**；总字节 ≤8 MiB；时间预算 5s | **绝不读取任何 `.ini`**；不跟随符号链接/Reparse Point；反作弊目录剪枝；超长行截断至 2000 字符；摘录经 `Redactor` 强脱敏 |
| UE 崩溃上下文与转储 | `Saved\Crashes` 与 `%LOCALAPPDATA%\X6Game\Saved\Crashes` 下 `CrashContext.runtime-xml`、`*.dmp` | XML ≤512 KiB、≤12 个崩溃目录；`.dmp` **仅 `lstat` 元数据**（数量/大小/mtime） | XML 含 `<!DOCTYPE`/`<!ENTITY` 直接拒绝解析；**只取白名单标签**；`.dmp` **绝不打开二进制、绝不附加调试器** |
| Windows 事件日志 | Application（Application Error 1000、Windows Error Reporting 1001、Application Hang 1002），System（Display 4101、Microsoft-Windows-Kernel-Power 41、WHEA-Logger 17/18/19/46/47） | 原生只读 `Get-WinEvent -FilterHashtable`（服务端按 Provider/ID/StartTime 过滤 + `-MaxEvents`）；最近 `--crash-days` 天（默认 7，1–90）；独立 PowerShell 子进程 20s 超时 | 只读查询，无 `Clear-EventLog`/`Remove-EventLog`；只保留与游戏、显示驱动或系统稳定性相关项；**反作弊相关事件直接丢弃**；无关应用事件只计数不输出名称/路径 |
| WER 报告文件 | `%ProgramData%\Microsoft\Windows\WER\{ReportArchive,ReportQueue}` 与 `%LOCALAPPDATA%\Microsoft\Windows\WER\{ReportArchive,ReportQueue}` 的直接子目录中的 `Report.wer` | 最多扫描 300 个子目录、单文件 ≤256 KiB、时间预算 5s；`PermissionError` 降级 `partial` | 只保留游戏相关 `APPCRASH` 或 GPU `LiveKernelEvent`（如 141/117）；其余只计数 `other_reports_skipped`；展示来源标签（如 `WER ReportArchive`），不展示含 bucket 哈希的用户原始目录全路径 |

## 2. UE `LogD3D12RHI` 与显存预算字段口径

依据 Epic 官方文档 *Dealing with a GPU Crash When Using Unreal Engine*，典型行格式：

```text
LogD3D12RHI: Found D3D12 adapter 0: NVIDIA GeForce RTX 3080 (VendorId: 10de, DeviceId: 2206, ...)
LogD3D12RHI:   Adapter has 10067MB of dedicated video memory, 0MB of dedicated system memory, and 130990MB of shared system memory, 3 output[s]
LogD3D12RHI:   Driver Version: 546.17 (internal:31.0.15.4617, unified:546.17)
LogD3D12RHI:      Driver Date: 11-9-2023
```

- `dedicated_vram_mb`（如 `10067`）：来自引擎实际识别的独立显存，**弥补 WMI `Win32_VideoController.AdapterRAM` 32 位上限（约 4 GB）截断缺陷**；报告中明确标注其来自日志而非 WMI。多显卡机器若出现多条 adapter 行，默认取索引 0 的主渲染适配器（若行中包含 `Found D3D12 adapter N:`，优先取与主独显匹配或编号最小者）。
- 驱动版本对比：日志 `internal:31.0.15.4617` 与 WMI `DriverVersion`（如 `32.0.15.4617` 或 `32.0.16.2147`）在 NVIDIA 驱动体系里常见 `31.`/`32.` 首段差异，因此 `driver_changed_since_log` **比较版本号末两段数字**（`15.4617` vs `15.4617`）并在注释/说明中写明口径；AMD/Intel 驱动版本若末两段一致亦判为一致。
- `Driver Date`（如 `11-9-2023` 按 `M-D-YYYY` 解析为 `2023-11-09`）是驱动构建/打包日期，不等同于用户本机安装驱动的日期，报告中明确标注“驱动构建日期”。

### 显存预算与换页压力（【技术推断】与日志观察区分）
UE 在 D3D12 RHI 下输出的显存统计行形如：
```text
LogD3D12RHI: Error: Local Used: 18497.06 MB
LogD3D12RHI: Error: Local Budget: 11000.00 MB   （或 System Budget / Local Available 等变体）
LogD3D12RHI: Error: System Used: 994.05 MB
```
- 当 `Local Used` 超过 `Local Budget`（如 `>= 1.0 * Local Budget`）或超过日志报告的专用显存 `dedicated_vram_mb` 的约 1.15 倍（表明进入共享显存/系统内存换页区间）时，记录 `vram_over_subscription` 信号，证据等级标 **【技术推断】**（结合 Epic“显存虚拟化超额换页易诱发超时”的机制解释），并与 `pagefile.policy == "disabled"` 联动提示页面文件风险。
- 不把“显存使用较高”单独等同于“一定因显存不足闪退”，需与 OOM 文本或 `DEVICE_REMOVED` 时间接近才加权。

## 3. 签名规则目录与归因维度

`crash_classification` 从以下六个维度分析证据。

1. **`gpu_crash`（GPU 崩溃 / 设备移除或超时）**
   - `DXGI_ERROR_DEVICE_REMOVED` / `0x887A0005` / `GPU Crashed or D3D Device Removed`（Epic 明确为识别 GPU 崩溃关键标记，`【官方确认】`）。
   - `DXGI_ERROR_DEVICE_HUNG` / `0x887A0006`、`DXGI_ERROR_DRIVER_INTERNAL_ERROR` / `0x887A0020`（Microsoft DXGI 官方错误码表，`【官方确认】`）。
   - `DXGI_ERROR_DEVICE_RESET` / `0x887A0007`：注意 Epic 与微软官方均指出 **`DEVICE_RESET` 很可能是由同时运行的其他应用程序（提交无效命令/异常 GPU 负载）引起**，因此归因动作优先提示退出并发 3D/录屏/串流/覆盖层应用对照，而非直接断定本游戏或显卡损坏。
   - `LiveKernelEvent` 代码 `0x141`（`VIDEO_ENGINE_TIMEOUT_DETECTED`）与 `0x117`（`VIDEO_TDR_TIMEOUT_DETECTED`）：来自 Windows 实时转储代码，含义是显示引擎/显示驱动未及时响应（不一定是蓝屏死机）。微软 0x117 文档列出的常见诱因包括驱动更新、超频、内存兼容性/时序、散热不足、电源不足、后台程序/视觉效果过多——这些仅作为对照排查提示，不武断判定硬件损坏。
   - 事件日志 `Display` 事件 `4101`（显示器驱动程序已停止响应并已恢复）；故障模块名为 `nvlddmkm` / `nvwgf2umx` / `amdkmdag` / `atikmdag` / `igdkmd64` / `igdkmdnd64` 等显卡驱动内核模块时作为旁证。
2. **`cache_corruption`（着色器/PSO 或资源包读取异常）**
   - 着色器编译/PSO 失败：`Shader compilation failed`、`Failed to compile shader`、`CreateGraphicsPipelineState` 失败、`PSO` 与 `failed/error` 同行等 → `【社区高频】`（机制上与驱动/版本更新后缓存失配吻合，引导先官方校验，再可选 M1 通用缓存备份清理）。
   - Pak / IoStore 读取损坏：日志类别 `LogPakFile`、`LogIoStore`、`LogStreaming` 与 `corrupt`/`mismatch`/`failed`/`invalid`/`read error` 锚点同行（避免单行仅出现普通单词误判） → 引导**官方启动器修复或 Steam 验证完整性**（`【官方确认】` 校验途径），Skill 不自研 pak 哈希校验器，也绝不自动清理游戏目录私有缓存。
3. **`resource_exhaustion`（内存/显存/资源耗尽）**
   - 明确 OOM 文本：`Out of memory`、`OutOfMemory`、`E_OUTOFMEMORY`、`DXGI_ERROR_OUT_OF_MEMORY`（`0x887A0005` 之外的 `DXGI_ERROR_OUT_OF_MEMORY` 官方码）、`Memory allocation failed` → 内存/显存分配失败直接证据。
   - 显存超额换页证据（`Local Used` 超预算）+ 系统内存偏小（≤16GB）或页面文件关闭 → 标注 `【技术推断】` 并联动恢复自动管理页面文件手动指引。
4. **`init_failure`（初始化失败 / 运行库或 DLL 加载异常）**
   - `0xc000007b`（`STATUS_INVALID_IMAGE_FORMAT`，MS-ERREF 已核实；常见于 32/64 位运行库 DLL 位数混用，微软开发者支持博客有专门诊断说明）。
   - `0xc0000135`（`STATUS_DLL_NOT_FOUND` 名称）与具体缺失 DLL 文本：`VCRUNTIME140*.dll`、`MSVCP140*.dll`、`d3dcompiler_*.dll`、`xinput*.dll`、`xaudio*.dll` 的 `missing`/`not found`/`丢失`/`无法找到` 文本。
   - 镜像损坏/校验类 NTSTATUS（MS-ERREF 已核实）：`0xc000012f`（`STATUS_INVALID_IMAGE_NOT_MZ`）、`0xc0000428`（`STATUS_INVALID_IMAGE_HASH`）、`0xc0000221`（`STATUS_IMAGE_CHECKSUM_MISMATCH`）→ 核对具体失败模块与架构。仅确认 VC++ 缺失时才对照微软对应架构的运行库说明，游戏文件异常时核对启动器校验入口；**明确警示不要从第三方“DLL 下载站”单独下载 DLL 放进游戏目录**。
   - `登录初始化失败` / `Failed to initialize` 登录或引擎初始化上下文 → 联动 1.5 官方致歉信提及记录，优先建议核对官方公告/客服与启动器修复，不盲目清缓存。
5. **`scene_or_version_issue`（光线追踪 / 特定场景关卡 / 版本已知问题）**
   - `RayTracing`/`光线追踪`/`PathTracing` 与 `Error`/`Fatal`/`Failed` 同现，或用户 `--symptom-hint` 明确提到光追 → 关联官方 1.0 版本说明“开启【光线追踪】后闪退已修复”条目。
   - 崩溃上下文中出现 `奇想星`、`停电大抢救`（1.0 公告列为已修复）或 `星海`、`无忧岛`、`无题之地`、`登录初始化失败`（1.5 致歉信提及，**状态标为提及而非已修复**）。
   - 对 `fixed_in_version_notes` 命中项，报告提示“该现象与官方 X 版本已修复项相似，请先通过官方启动器确认游戏已更新至最新版本，勿再使用过时的 `PSOVersion.ini` 偏方”；客户端版本号若无法从日志/XML 确认则如实显示“未确认”。

6. **`system_policy`（系统策略和硬件事件旁证）**
   - 对照页面文件、显卡超时策略与同一时段的 WHEA 事件。策略差异或异常关机记录不能单独解释游戏崩溃。若出现严重硬件错误，暂停复测并建议联系设备支持。

## 4. 文件格式解析细节

### 4.1 `CrashContext.runtime-xml` 白名单
位于 `Saved\Crashes\UECC-Windows-*`（或其他崩溃子目录）中。解析前检查原文不含 `<!DOCTYPE` 与 `<!ENTITY`（大小写不敏感），单文件大小超过 `MAX_CONTEXT_XML_BYTES = 512 KiB` 时在采集层直接跳过（计入 `skipped_oversize_context`，不打开文件）；随后用标准库 `xml.etree.ElementTree` 解析，杜绝外部实体（XXE）读取本地文件。

**白名单允许提取的标量标签**（`_SAFE_SCALAR_TAGS`，括号外值为最大保留字符数，防止超长注入）：
- 基本字段：`CrashType`(60)、`ErrorMessage`(800)、`TimeOfCrash`(60)、`CrashDateTime`(40)、`EngineVersion`(120)、`BuildVersion`(120)、`MiscPrimaryGPUBrand`/`Misc.PrimaryGPUBrand`(120)、`ExecutableName`(64)、`SecondsSinceStart`(20)、`IsEnsure`(10)、`IsStall`(10)、`IsAssert`(10)。
- 内存与 OOM 字段：`MemoryStats.TotalPhysicalGB`(20)、`MemoryStats.AvailablePhysical`(30)、`MemoryStats.UsedPhysical`(30)、`MemoryStats.PeakUsedPhysical`(30)、`MemoryStats.bIsOOM`(10)、`MemoryStats.OOMAllocationSize`(30)。据此识别 `low_free_ram_pressure`（崩溃瞬间可用物理内存 < 总量约 8%）与 OOM 计数。
- 图形接口与 DRED 标志字段：`RHI.RHIName`(20)、`RHI.AdapterName`(120)、`RHI.UserDriverVersion`(40)、`RHI.InternalDriverVersion`(40)、`RHI.DriverDate`(40)、`RHI.FeatureLevel`(20)、`RHI.GPUVendor`(30)、`RHI.DeviceId`(20)、`RHI.IntegratedGPU`(10)、`RHI.DREDHasBreadcrumbData`(10)、`RHI.DREDHasPageFaultData`(10)。
- 模块基名提取：从 `CallStack`、`PCallStack` 及崩溃线程字符串中按 `Module.dll!` / `name!` / `name 0xaddr` 模式提取模块基名，剥离所有路径目录与偏移地址、过滤纯 hex 短偏移噪声（如 `de918e`），去重保留前 10 个用于识别 `nvlddmkm`/`nvwgf2umx`/`amdkmdag`/`igdkmd`/`KERNELBASE.dll` 等驱动或系统模块。

**显式丢弃、任何模式都不输出的字段**：`CommandLine`、`UserName`、`SessionUserName`、`LoginId`、`EpicAccountId`、`MachineId`、`HostName`、`GameData`、`PaperSDK.User.*`（含 OpenID）、`__sentry` 块、`ExecutionGuid`/`CrashGUID`、`EngineBuildUrl`/`ProjectBuildUrl`、`UserDescription`、`GameSessionID` 以及原始大段 `PCallStack` 文本——全部在白名单解析层直接忽略，不进入中间结构，也不依赖报告脱敏器兜底。

**日志私有编码 `_XYP_` 说明**：对 UE 运行日志解析器，检测到含 `_XYP_` 标记的非明文/私有编码行时**不逆向解密**（合规红线），仅统计 `obfuscated_line_ratio` 与 `obfuscated_log_observed` 并在报告 `obfuscation_note` / `privacy_and_time_notes` 中如实说明，防止用户把“无法解析私有编码”误读为“日志没有任何崩溃”。

`TimeOfCrash` 兼容三种数值口径：
- `1e14 < v < 1e18`：Windows NT FILETIME 100ns 计数 → `(v - 116444736000000000) / 10^7` 秒；
- `3e9 < v < 1e11`：自 1601-01-01 起的秒数 → `v - 11644473600`；
- `1e9 <= v <= 3e9`：Unix 时间戳秒；
- 字符串 ISO 日期时间按 `datetime.fromisoformat` 解析。转换失败回退文件 `mtime_utc`。

### 4.2 WER `Report.wer`
纯文本 `Key=Value`（常见 UTF-16LE BOM，亦兼容 UTF-16BE BOM 与 UTF-8）：
- `EventType`：如 `APPCRASH`、`AppHangB1`、`LiveKernelEvent`。
- `EventTime`：NT FILETIME（自 1601-01-01 的 100ns 数），换算 `(ticks - 116444736000000000) / 10**7` 得到 Unix 秒 → UTC ISO；若年份超出合理范围（2000–2100）则视为无效并回退文件 mtime。
- `APPCRASH` 的 `Sig[n].Name` / `Sig[n].Value` 对应 Watson 桶签名 `P(n+1)`：`Sig[0]` 应用名（P1）、`Sig[1]` 应用版本、`Sig[2]` 时间戳、`Sig[3]` 故障模块名（P4）、`Sig[4]` 模块版本、`Sig[5]` 模块时间戳、`Sig[6]` 异常码（P7）。若存在直接字段 `AppName`、`ModName`、`ExceptionCode` 作为补充或回退。
- `LiveKernelEvent` 的 `Sig[0].Value` 常为十六进制字符串（如 `141`、`117`），归一为小写 `0x` 前缀形式输出。

### 4.3 事件日志 `Get-WinEvent` 过滤与中文/英文消息解析
- 查询脚本对每类事件单独包裹 `try { Get-WinEvent ... -ErrorAction Stop } catch { @() }`，因为 PowerShell `Get-WinEvent` 在零匹配时会抛出异常；空结果属于正常情况而非探针失败。
- 中文 Windows 消息形如：`错误应用程序名称: X6Game-Win64-Shipping.exe，版本: ...，错误模块名称: KERNELBASE.dll，异常代码: 0xc0000005`；英文为 `Faulting application name: ...`。解析器同时支持中英文常见标签以及 WER 1001 消息中的 `P1:`–`P10:` 参数行。
- `Message` 在 PowerShell 端即截断至 2000 字符，Python 解析后仅保留必要结构化字段和脱敏摘录。

## 5. 时间窗口关联、证据分级与归因诚实性

1. **时间归一**：所有跨源时间统一转为 UTC ISO 8601（秒级）。UE 行首时间戳 `[YYYY.MM.DD-HH.MM.SS:fff]` 是**不带时区的本地时间**，按本机当前时区解释转为 UTC（在报告中明确注明该假设）；行内无时间戳时使用日志文件 `mtime_utc` 并标 `timestamp_estimated=True`。
2. **聚类与跨源印证**：以最新捕获到的崩溃相关时间戳为锚点，相邻关键事件间隔 `<=10` 分钟的归入同一崩溃事件簇（`clusters`）；同一 `rule_id` 若同时出现在 ≥2 个独立来源（如 `ue_log` + `wer` 或 `ue_log` + `event_log`）或在多个不同时刻重复出现（`total_count >= 3`），标记 `corroborated=True` 并在 Top-3 评分与置信度中加权。
3. **`leading_dimension` 判定阈值**：六个维度的原始得分归一截断至 0–100；最高分须 `>= 40` 才作为 `leading_dimension` 输出，否则 `leading_dimension=null`、`classification_status="insufficient_evidence"`（区分“扫了日志但无典型崩溃签名”与“未找到可读取日志”）。用户 `--symptom-hint` 标签提供方向加权，但**用户提示本身的加权上限低于日志/事件实证**，不会把无证据的提示伪装成实锤。
4. **M0 静态指标与 M2 证据互补**：即使 M2 捕获到明确的 `gpu_crash` 或 `init_failure` 证据，`storage`/`pagefile`/`overlay` 等静态环境因素仍作为交叉依据写入 `evidence` 与动作建议中（例如“检测到 RTSS 运行，与 GPU Device Removed 共同出现，建议优先退出 RTSS 对照”），发挥“环境 + 崩溃签名”联合归因价值。
