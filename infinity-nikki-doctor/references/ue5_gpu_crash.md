# UE5 GPU 崩溃分类、显存换页机制与 M1+M2 取证边界

## 1. Epic 官方 GPU 崩溃分类（来源：Epic《Dealing with a GPU Crash When Using Unreal Engine》）
Epic 官方文档（`epic_gpu_crash_guide` / `epic_gpu_crash_guide_en`）把 Unreal Engine GPU 崩溃的常见诱因归纳为以下几类，说明“闪退不是一个病”，不能把 GPU 报错笼统归为“显卡坏了”：
1. **内容/资产侧错误**：过密网格、HLSL 着色器死循环、Niagara GPU 粒子超时等。
2. **自定义渲染 Pass 耗时过长**：单帧 GPU 工作超出 Windows TDR（Timeout Detection and Recovery）阈值。
3. **引擎资源管理或页错误**。
4. **显卡驱动 Bug**：特定驱动版本与特定渲染管线组合不稳定（既可能“太旧”，也可能“太新与缓存/特性组合不适配”）。
5. **硬件过热或稳定性问题**：GPU 温度/供电不稳、核心或显存超频/降压不稳（超频不稳常表现为游戏 `GPU Crashed / Device Removed` 而非整机蓝屏）。
6. **显存耗尽（VRAM exhaustion）**：Windows 对显存做了虚拟化；显存超额分配后系统会把数据换页到共享内存/系统内存，来回换页极慢，容易进一步触发 GPU 超时（TDR）。
7. **其他应用引发的 GPU 超时连带拖垮引擎**：Epic 官方文档明确提到其他程序占用 GPU 超时也可能导致引擎 Device Removed（与覆盖层/监控软件问题相互印证）。

## 2. 关键日志标记与取证常识（M2 已实现只读解析）
- **`DXGI_ERROR_DEVICE_REMOVED`（`0x887A0005`）**：识别 GPU 崩溃的核心标记；伴随 `DXGI_ERROR_DEVICE_HUNG`（`0x887A0006`）、`D3D12` 错误时通常指向 GPU 超时/驱动/显存压力方向。
- **`LogD3D12RHI` 启动段与报错段**：UE 日志中记录显卡适配器名称、`dedicated video memory`（专用显存 MB）、`shared system memory`（共享内存 MB）与驱动版本（`Driver Version: 546.17 (internal:31.0.15.4617, unified:546.17)`）及 `Driver Date`（构建日期）。
  - M2 已只读提取并展示 `adapter_runtime_info`（来自 `LogD3D12RHI`，弥补 WMI `AdapterRAM` 32 位约 4GB 截断缺陷，如日志读得 `10067MB` 而 WMI 只显示约 4GB）。
  - 驱动版本对比采用**末两段数字**（如 `15.4617` vs `16.2147`）以兼容 NVIDIA 内部 `31.` 与 WMI `32.` 前缀差异；`Driver Date` 标注为“构建日期”而非“安装日期”。
- **日志路径与读取上限**：打包 UE 游戏日志位于 `<游戏根>\X6Game\Saved\Logs`、`<安装盘同级或 LOCALAPPDATA>\X6Game\Saved\Logs`（精确为 `%LOCALAPPDATA%\X6Game\Saved\Logs`）与 `Saved\Crashes` 崩溃子目录内 `.log`/`.txt`（另支持用户显式 `--log-path` 指定普通日志目录）。M2 只读有界窗口（每文件头 64 KiB + 尾 512 KiB、总字节预算 ≤8 MiB、最多 16 个日志文件、时间预算 5s），绝不读取任何 `.ini` 正文，绝不跟随符号链接/Reparse Point。
- **`_XYP_` 私有编码标记（真机观察，诚实降级）**：
  - 真机实测中，本机《无限暖暖》部分 `Saved\Logs` 日志行使用带 `_XYP_` 标记的私有编码/混淆格式（本次真机 18 探针运行观测到日志行混淆占比指标 `obfuscated_line_ratio ≈ 0.987`）。
  - 本 Skill **严守合规边界：不逆向工程、不解密 `_XYP_` 私有编码算法**。解析器统计观测到的 `_XYP_` 行比例并设置 `obfuscated_log_observed=True`，在报告 `privacy_and_time_notes` 与 `obfuscation_note` 中如实说明“日志含私有编码内容，工具按安全边界不做逆向解密，日志侧可见信号可能不完整”。
  - 因此：日志侧只命中少量明文签名（或明文行少）**不等于游戏没有崩溃**，必须结合不依赖日志明文的 `CrashContext.runtime-xml`、WER `Report.wer` 与系统事件日志跨源关联。
- **`-gpucrashdebugging` 启动参数的适用边界**：Epic 文档推荐的该调试参数主要面向**编辑器/开发构建**；对于商业打包发行版，不能假定添加该参数即可获得有效 Aftermath 调试信息。M1/M2 不修改任何启动参数、不引导用户改启动项注入调试器。
- **WER 与 `LocalDumps`**：Windows 错误报告（WER）是微软官方 dump 采集通道。写入 `HKLM\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps` 注册表属于**系统策略写操作**，本 Skill **永不代写注册表**；M2 只读扫描已存在的 `Report.wer` 文本元报告，**从不读取 `.dmp` 二进制崩溃转储**（只 `lstat` 统计数量、大小与 mtime），也不附加调试器。

## 3. `CrashContext.runtime-xml` 白名单、内存与 RHI 洞察（M2 实现细节）
`scripts/parse_crash_context_parser.py` 对 `CrashContext.runtime-xml` 实施**严格白名单解析**（先检查 `<!DOCTYPE` / `<!ENTITY` 防 XXE，再用标准库 `xml.etree.ElementTree`，单文件大小上限 `512 KiB`，超限直接 `skipped_oversize_context` 不打开读取）：

1. **允许提取的白名单字段**（长度各自截断，防止超长文本）：
   - 基本崩溃字段：`CrashType`（如 `GPUCrash`、`Exception`、`Assert`）、`ErrorMessage`（≤800 字符）、`TimeOfCrash`（FILETIME/自 1601 秒数/Unix 秒/ISO 字符串多格式归一 UTC）、`CrashDateTime`、`EngineVersion`、`BuildVersion`、`ExecutableName`、`SecondsSinceStart`、`IsEnsure`、`IsStall`、`IsAssert`。
   - GPU 型号字段：`MiscPrimaryGPUBrand` / `Misc.PrimaryGPUBrand`。
   - 内存统计字段（`MemoryStats.*`）：`TotalPhysicalGB`、`AvailablePhysical`、`UsedPhysical`、`PeakUsedPhysical`、`bIsOOM`、`OOMAllocationSize`。据此识别 `low_free_ram_pressure`（崩溃瞬间可用物理内存低于总量约 8%）与 `bIsOOM` 内存耗尽标志。
   - 图形接口字段（`RHI.*`）：`RHIName`、`AdapterName`、`UserDriverVersion`、`InternalDriverVersion`、`DriverDate`、`FeatureLevel`（如 `SM5`、`SM6`）、`GPUVendor`、`DeviceId`、`IntegratedGPU`、`DREDHasBreadcrumbData`、`DREDHasPageFaultData`（DRED 标志位仅记录是否存在面包屑/页错误数据标志）。
2. **调用栈只取模块基名**：从 `CallStack` / `PCallStack` / 崩溃线程字段中用正则提取 `Module.dll!` / `Module.exe` / `name 0xaddr` 形式的模块基名（剥离全部目录路径与 `0x...` 偏移地址，拒绝纯 hex 短偏移噪声如 `de918e`，去重保留前 10 个），用于识别 `nvlddmkm`/`nvwgf2umx`（NVIDIA 驱动）、`amdkmdag`/`atikmdag`（AMD）、`igdkmd*`（Intel）、`KERNELBASE.dll`、`ntdll.dll` 等故障归属模块。**绝不输出原始大段 PCallStack 字符串或内存地址**。
3. **解析层直接忽略（永不进入数据结构）的敏感标签**：
   `CommandLine`、`UserName`、`SessionUserName`、`LoginId`、`EpicAccountId`、`MachineId`、`HostName`、`GameData`、`PaperSDK.User.*`（含 OpenID）、`__sentry` 块、`ExecutionGuid`/`CrashGUID`、`EngineBuildUrl`/`ProjectBuildUrl`、`UserDescription`、`GameSessionID`。
   —— 它们在解析器白名单阶段就被直接丢弃，比脱敏器更前置一层保护。

### `FeatureLevel = SM5` 与光追排除线索
- 当崩溃上下文记录的 `FeatureLevel` 集合**仅为 `SM5`**，且日志没有光线追踪报错签名、用户 `--symptom-hint` 也未提到光追时，`blame_ranker` 明确写入一条“关键排除线索”：当前崩溃发生在 SM5 特性级别而非光追典型路径，**不把“开启光追”列为第一主因**。
- 这避免了“只要看到官方有光追公告就万事归因光追”的偷懒逻辑；若用户提示光追或日志有光追报错，再做游戏内光追开关 A/B 对照与 1.0 已修复版本核对。

### 换驱动时点核对（`driver_changed_since_log`）与多驱动复现（`multi_driver_recurrence`）
- **换驱动时点**：当真机历史崩溃发生在旧驱动 `31.0.15.4617`（统一版号 `546.17`），而当前 WMI 驱动已是 `32.0.16.2147` 时，末两段 `15.4617 != 16.2147` → `driver_changed_since_log = True`。
  - **方向解释（极易混淆，务必写对）**：是**崩溃日志生成之后才更换了驱动**，而不是“这个新驱动导致了上个月的那次旧崩溃”。引导卡 `driver_tiered_guidance` 据此提示：如果换驱动正是为了修这批旧崩溃，应先观察当前新驱动下是否产生**新的**崩溃目录（看 `Saved\Crashes` 文件夹修改时间即可），不要继续频繁来回换驱动；若新驱动下仍持续新增崩溃，再转向内存压力、超频/叠加层或回退稳定版对照。
- **多驱动复现**：统计多份 `CrashContext` 中 `RHI.UserDriverVersion` 的去重版本数。若多次 `GPUCrash` 横跨 ≥2 个不同显卡驱动版本（`multi_driver_recurrence=True`），提示“不像是单一驱动版本更新引入的孤立回归”，从而把排查重心更多放到内存压力、显卡超频/硬件稳定性、特定场景负载或游戏自身版本问题上。

## 4. 为什么“页面文件关闭/过小”与“物理内存余量极低”是合理加剧因素（标注【技术推断】）
- 物理内存门槛官方定为 16GB。UE5 大世界流式加载在传送、切区域时会瞬时占用大量内存与显存映射。
- 若用户手动关闭 Windows 页面文件（分页文件），或固定上限过小，一旦提交内存（Commit）超出物理内存 + 分页文件总和，轻则分配失败（OOM），重则加剧 GPU 显存换页压力与进程异常退出。
- **当前真机实测区分口径**：本机当前为 `manual`（手动设置，`D:\pagefile.sys` 分配 49152 MB，可用物理内存约 3.47 GB / 总物理内存 15.62 GB）。因此它是“16GB 内存偏紧、换页缓冲依赖手动 48GB 页面文件”的资源压力背景，**不是 `pagefile_disabled`（关闭页面文件）**；`low_ram_memory_pressure` 只有在 CrashContext 实证崩溃瞬间可用物理内存不足 8% 时才触发（基础分 68，页面文件关闭时升至 74），并且清楚标注 `【技术推断】`（内存紧张是诱因或放大器，不是已证实的唯一根因）。
- **合规边界**：页面文件属于系统级策略。Skill 只检测并给出状态与手动路径说明（恢复“自动管理所有驱动器的分页文件大小”），绝不写注册表、绝不调用 `wmic`/`bcdedit` 修改页面文件或 TDR 设置。

## 5. 为什么 M1+M2 不加载 LibreHardwareMonitor 等内核监控驱动
- 温度、风扇转速、实时电压等传感器读取需要 Ring0 内核驱动（WinRing0 / PawnIO 等）访问 MSR/PCI 配置空间。
- 在装有游戏反作弊系统的 PC 上加载第三方内核驱动，存在被反作弊驱动拦截、误报或冲突的风险；同时加载驱动通常需要管理员权限，且会在系统上留下驱动加载/服务记录（不再是纯只读）。
- 因此 M1+M2 所有硬件信息均取自 Windows 原生 WMI/CIM 静态信息与 PowerShell `Get-WinEvent` 只读查询，**零内核驱动加载、零管理员要求、零驱动写入**。
