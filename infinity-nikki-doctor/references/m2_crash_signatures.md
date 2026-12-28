# M2 崩溃证据、签名与时间关联

`crash_evidence` 汇总历史记录，`crash_classification` 提供六个方向的参考排序，`analysis` 用于解释本次故障。先核对故障时间、时区和游戏场景，再查看对应证据。历史高分项可能与这次退出无关。

## 1. 证据来源与上限

下表列出默认采集范围。分诊可跳过部分探针，权限不足、文件缺失或达到预算也会限制结果。结合 `probes` 中的状态与原因说明本轮实际检查了什么。

| 来源 | 搜索位置与限制 |
|---|---|
| UE 运行日志 | 安装目录及 `%LOCALAPPDATA%` 下的 `X6Game\Saved\Logs`，也可用 `--log-path` 指定额外的日志目录。每个入选的崩溃子目录至多再取 1 份日志。所有 `.log` 和 `.txt` 候选按修改时间合并排序，最多读取最近 16 份。大文件取头部 64 KiB 与尾部 512 KiB。 |
| UE 崩溃上下文 | 对应的 `X6Game\Saved\Crashes` 下最多检查最近 12 个崩溃子目录。单份 `CrashContext.runtime-xml` 上限 512 KiB。日志和 XML 共用 8 MiB、5 秒的读取预算。 |
| 转储文件 | `scripts/collect_log_source_scan.py` 仅登记 `.dmp` 的文件元数据。独立的 `scripts/collect_dump_structure.py` 可打开最近至多 6 份转储，单份上限 64 MiB，读取有限的二进制结构，不提取内存载荷。结果见 `crash_evidence.dumps_metadata.structure`。 |
| Windows 事件 | Windows PowerShell 的 `Get-WinEvent` 按日志、来源和开始时间筛选，并对各组限制数量。默认查询最近 7 天，`--crash-days` 允许 1–90 天，该批查询默认超时 20 秒。 |
| WER 文件 | `%ProgramData%` 与 `%LOCALAPPDATA%` 下 `Microsoft\Windows\WER` 的 `ReportArchive` 和 `ReportQueue`。扫描直接子目录中的 `Report.wer`，至多 300 个子目录、单文件 256 KiB、时间预算 5 秒。 |

日志扫描器跳过链接、重解析点、受保护路径和 `.ini` 文件。独立的配置探针可以只读提取指定键，详见[配置与转储边界](m3_capabilities.md)。WER 和事件解析会过滤反作弊及无关应用记录。分享前仍需检查摘录和路径。

## 2. 显卡与显存证据

`scripts/parse_ue_log_parser.py` 可从 `LogD3D12RHI` 启动段提取以下信息。

```text
LogD3D12RHI: Found D3D12 adapter 0: NVIDIA GeForce RTX 3080 (VendorId: 10de, DeviceId: 2206, ...)
LogD3D12RHI:   Adapter has 10067MB of dedicated video memory, 0MB of dedicated system memory, and 130990MB of shared system memory, 3 output[s]
LogD3D12RHI:   Driver Version: 546.17 (internal:31.0.15.4617, unified:546.17)
LogD3D12RHI:      Driver Date: 11-9-2023
```

- 有编号的适配器记录按索引 0 取值，不能从编号推定实际渲染设备。日志缺少相关字段时，可结合 CrashContext 的图形接口记录核对。`dedicated_vram_mb` 表示日志报告的专用显存，独立于 WMI 的 `AdapterRAM`。
- `driver_changed_since_log` 只对照可唯一识别的显卡。按厂商核对内部版本和公开版本，支持已核验的 AMD 对应表及 NVIDIA 编号转换，Intel 采用完整版本号。版本缺失、对应不明或两种编号结论矛盾时保留未知。驱动日期不代表安装时间。详见[版本与驱动核对](network_and_cases.md)。
- `Local Used`、`Local Budget`、`System Used`、`System Budget` 按相邻采样记录归组。对于最近会话的末次统计，有有效本地预算时，`Local Used > 1.05 × Local Budget` 才置 `vram_over_subscription=true`。没有有效预算时，可用 `Local Used > 1.15 × dedicated_vram_mb` 作估算。数值不足时保留未知。这两条是解析器的技术推断阈值。
- 本次故障分析另行从同一日志会话选择故障时段内时间可靠的预算样本，核对显卡匹配和实际用量。专用显存容量无法代替本地预算，超预算也不能证明已经发生换页或显卡超时。详见[UE5 图形崩溃](ue5_gpu_crash.md)。

## 3. 六个分类方向

`scripts/parse_signature_rules.py` 定义文本规则和结构化信号。证据标签区分官方资料、本机证据和技术推断。官方文档可以确认错误码的含义，具体诱因仍需结合本轮记录。

| 维度 | 典型证据 | 解读 |
|---|---|---|
| `gpu_crash` | `DEVICE_REMOVED`、`DEVICE_HUNG`、`DEVICE_RESET`、驱动内部错误、`CrashType=GPUCrash`、Display 4101、LiveKernelEvent 141/117 | 核对游戏与系统记录是否同时出现。单个设备错误、驱动模块名或超时无法确认硬件损坏或后台软件干扰。 |
| `cache_corruption` | 着色器编译失败、PSO 创建或编译失败、`LogPakFile` 或 `LogIoStore` 同行出现读取或校验错误 | 普通 `PSO`、`failed` 字样或缓存体积不足以定因。资源包异常优先核对启动器修复或 Steam 完整性验证，详见[缓存排查](community_signals.md)。 |
| `resource_exhaustion` | `Out of memory`、`E_OUTOFMEMORY`、分配失败、崩溃时 OOM 标志、内存余量及显存预算压力 | 分配失败文本通常不足以区分系统内存与显存。压力信号用于辅助判断。 |
| `init_failure` | `0xc000007b`、`0xc0000135`、`0xc000012f`、`0xc0000428`、`0xc0000221`、明确缺失的 DLL、登录或在线服务初始化失败 | 结合失败模块、位数和登录阶段核对。仅确认相关运行库缺失时才建议对应的官方修复入口，不从第三方下载单个 DLL。 |
| `scene_or_version_issue` | 光追与明确错误同行，或与版本公告相符的场景线索 | 核对当前版本和公告范围。玩家提及光追只提供方向。Application Hang 1002 与 AppHang 可确认无响应现象，`application_hang` 不参与六维计分。 |
| `system_policy` | 驱动兼容性提示、软渲染、TDR 与页面文件策略、引擎设置覆盖和 WHEA 记录 | 策略差异不能单独说明故障原因。蓝屏、意外重启或严重硬件错误时先暂停复测并联系设备支持。 |

## 4. 文件与事件解析

### 崩溃上下文

`scripts/parse_crash_context_parser.py` 拒绝含 `<!DOCTYPE` 或 `<!ENTITY` 的 XML，按 `_SAFE_SCALAR_TAGS` 读取并截断允许的字段。超限文件在采集阶段计入 `skipped_oversize_context`。

| 字段组 | 读取内容 |
|---|---|
| 基本信息 | `CrashType`、`ErrorMessage`（最多 800 字符）、`TimeOfCrash`、`CrashDateTime`、引擎和构建版本、主 GPU、可执行文件名、启动后秒数及 Ensure、Stall、Assert 标志 |
| `MemoryStats.*` | 物理内存总量、可用量、用量与峰值、`bIsOOM`、`OOMAllocationSize`。可用比例低于 8% 时记录 `low_free_ram_pressure`，OOM 标志为真或 OOM 分配大小大于零时记录 `crashcontext_oom_flag`。 |
| `RHI.*` | 图形接口、适配器、驱动版本与日期、特性级别、厂商与设备标识、集成显卡标志及 DRED 数据存在标志 |

从 `CallStack`、`PCallStack` 和崩溃线程中提取至多 10 个去重模块基名，排除路径与偏移噪声，不输出整段调用栈。命令行、用户名、登录标识、游戏账号、机器标识、游戏自定义数据等不在提取白名单内。

`TimeOfCrash` 支持 Windows FILETIME、自 1601 年起的秒数、Unix 秒、ISO 日期时间和部分 UE 日期格式。无法转换时可回退文件修改时间，该时间不适合精确关联故障。

### UE 日志与私有编码

日志中的 `[YYYY.MM.DD-HH.MM.SS:fff]` 按本机时区解释后转成 UTC。无法解析时间的记录使用文件修改时间并标注 `time_estimated`。跨时区复制的日志需要额外核实来源时区。

匹配 `_XYP_` 私有编码格式的行跳过签名匹配，不做逆向解密。非空行达到 20 行时计算 `obfuscated_line_ratio`，否则该比例记为 0。比例达到 0.3 时置 `obfuscated_log_observed=true`。少量明文或没有命中不能排除故障。

### WER 与 Windows 事件

`scripts/parse_wer_parser.py` 读取 UTF-16 或 UTF-8 的 `Key=Value` 文本，筛选游戏相关报告及 GPU 实时内核事件。

- `EventTime` 按 FILETIME 转换为 UTC，转换失败或年份超出 2000–2100 时回退文件修改时间。
- `APPCRASH` 优先使用 `AppName`、`ModName`、`ExceptionCode`，缺项时分别回退 `Sig[0]`、`Sig[3]`、`Sig[6]`。`AppHang` 系列保留无响应线索。`LiveKernelEvent` 代码归一为带 `0x` 前缀的小写形式。
- 事件查询覆盖 Application 1000、1001、1002 及 System 中的 Display 4101、Kernel-Power 41 和 WHEA-Logger。各组独立捕捉查询异常，空组可能是没有记录，也可能是查询受限。消息在 PowerShell 端截断至 2000 字符，解析器识别中英文常用标签及 WER 参数行。
- Kernel-Power 41 仅说明上次未正常关机。WHEA 17、19、47 按已纠正处理，18、46 按严重事件处理。单独出现时均不足以认定具体部件有故障。

## 5. 时间窗口与判定阈值

1. **历史聚类**　`scripts/parse_crash_correlator.py` 将时间统一为 UTC，按时间排序并去重。每簇从第一条事件起算，默认超过 10 分钟就另起一簇。输出最近 8 簇及最近 24 条时间线记录。时间相近不代表因果关系。
2. **重复信号**　同一 `rule_id` 涉及至少两类来源或累计出现至少三次时，`corroborated=true`。多次出现可能来自一次故障的重复记录。
3. **本次故障**　`scripts/parse_analysis.py` 优先匹配 `--incident-at` 前后 10 分钟内最接近的游戏故障。没有游戏记录时可核对同时段的超时信号。未指定时间时优先选最近可识别的游戏故障。估算时间不参与精确关联。不同启动会话的证据分开处理。
4. **分类分数**　`scripts/parse_blame_ranker.py` 将各维度分数限制在 0–100。症状提示在每个维度至多加 18 分。最高分低于 40 时 `leading_dimension=null`，`classification_status="insufficient_evidence"`。分数反映证据排序，不能当成故障概率。
