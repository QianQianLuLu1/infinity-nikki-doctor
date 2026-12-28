# 性能诊断、监测记录与对话排查

## 先检查这次能做什么

玩家只问画质且已给足配置时可直接回答。需要读取本机且尚不清楚运行环境时，可在可信的已解压 Skill 目录用系统自带的 Windows PowerShell 运行下方预检。保留当前脚本执行策略。宿主可按环境设置超时，例如 25 秒。

```powershell
& "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -File ".\scripts\check_environment.ps1"
```

- 宿主读取默认 JSON 中的 `mode`、`issues` 和 `choices`，只在本机使用 `executable`。玩家自己运行时可在命令末尾加 `-Player`，英文加 `-Player -Language en`，查看不含路径的说明。若宿主已经提供 Python 的绝对路径，用下方方法验证并优先复用。只有 CIM 失败时无需重装 Python。任何时候都能选择“免安装对话排查”或直接打开[离线向导](../assets/guide.html)。
- `mode=local` 时使用 `executable` 返回的完整路径，配合 `-X utf8 -B` 运行脚本。先检查 PATH 上的 Python，再检查启动器列出的已安装解释器，逐个运行隔离的标准库检查。跳过商店别名、缺失的路径、过旧版本及无法启动的解释器。路径只在本机使用，避免复制到报告或对话。
- 若预检结果为空或超时，先核对已有的环境信息。缺少 PowerShell、执行权限、Python 3.10+ 或 CIM，无法运行本机检查时，基于玩家自愿提供的脱敏截图和文字继续排查。说明本轮哪些检查未运行，按需确认场景、时间、报错或目标帧率，给出可验证的手动步骤和恢复方法。需要 Python 时按下方步骤准备，保持执行策略不变。
- 玩家只看缓存时保持只读，缺少脚本支持时不指导手工删文件。有蓝屏、意外重启、断电或严重 WHEA 时暂停监测和复测，先保存工作、联系设备技术支持。

### 找到可用解释器，缺失时再协助准备

1. 先用宿主自带的 Python 或当前项目已配置的可信解释器。使用其实际绝对路径，不能依靠版本标签、过期的启动器条目或商店别名。已有解释器时直接传 `-PythonPath`，无需更改环境变量。无明确路径时运行上方预检，让它核对 PATH 和 `py -0p` 实际列出的解释器。它会跳过失效记录和 WindowsApps 占位项。
2. 在可信的已解压 Skill 目录，给 `$pythonExe` 赋实际路径，运行下方两条检查。隔离参数避免加载第三方启动脚本或写入字节码。检查输出必须为可用的 Python 3.10 及以上的 3.x，后续按同一绝对路径调用。仅缺少 CIM、权限不足或脚本策略受限时，不重复安装 Python。

```powershell
& $pythonExe -I -S -B -X utf8 -c "import sys,json,csv,statistics; print(sys.version.split()[0]); sys.exit(not ((3,10) <= sys.version_info < (4,)))"
& "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -File ".\scripts\check_environment.ps1" -PythonPath $pythonExe
```

3. 只有确实缺失或版本过旧且本次需要本机功能，才展示安装预览。说明来源 https://www.python.org/downloads/windows/ 、适用架构、具体稳定版、当前用户目录、联网下载及占用、如何卸载和免安装选项。让玩家选“同意为当前用户准备 Python”或“只对话”。已明确同意该范围则不重复询问。拒绝、离线或受管设备禁止安装时继续对话排查。
4. 经同意后优先用系统已有的[官方 Python Install Manager](https://docs.python.org/3/using/windows.html)。先确认 `py help install` 确实列出 `--target`，旧版 Launcher 不支持此操作。在空的新目录定向安装已选版本，例如 `py install --target="$env:LOCALAPPDATA\NikkiDoctor\Python314" 3.14`。核对实际路径，避免使现有环境失效。若该入口不可用，宿主可从上述官方页面获取兼容的 Windows 安装程序，核实 HTTPS 来源、Python Software Foundation 发布者与有效签名，按界面仅安装给当前用户，保留已有版本。安装器许可和 UAC 由玩家完成。不要从第三方镜像下载、修改全局 PATH、改执行策略或强制提权。
5. 用上方两条命令复检新路径并说明结果。失败时区分下载、签名、系统支持、解释器启动和 CIM 权限，不循环安装。按原安装渠道说明卸载方式。Skill 包只含脚本、资料和离线页面，不包含解释器、独立程序或第三方依赖。

## 场景和结果分别记录

按玩家最后描述的现象分诊。`performance` 适用于仍能操作但掉帧、卡顿或越玩越卡。`app_hang` 为窗口无响应，`loading_stall` 为进度停滞，已退回桌面再走闪退排查。明确纠正旧描述时同步更新分支和答案。

- `--scenario` 接受 `launcher`、`login`、`loading`、`teleport`、`world`、`cutscene`、`wardrobe`、`photo`、`home`、`map`、`dungeon`、`event`、`exit`、`unknown`。不保存具体地名、账号或自由文本。优先使用玩家明确选择的场景。自动识别只用于缩小范围，不代表两次在同一位置。
- `--answer performance_pattern=steady` 表示持续低帧率。另可填 `spikes`（间歇性）、`first`（首次进入）、`later`（长时间游玩）。`performance_scope` 可填 `specific`、`all`、`unsure`。目标帧率和分辨率选填，未知时不猜。
- 若有明确时间及其时区，传入 `--incident-at`。只有读数的时间覆盖这次异常才标出该时点。不把故障之后的采样解释成闪退前的实况。

## 监测由玩家选择

初次诊断不启动监测。出现卡顿时先看已有记录。需要新观察且玩家愿意时，列出 `monitor_check` 项，由玩家自己决定如何、何时正常游玩。收到当轮批准并通过 `start_next` 后，按 `references/m4_actions.md` 调用 `monitor_delivery`。它收集约 120 秒读数，返回原方案的结果版。没有监测数据时明确报告失败，不要求刻意复现。

**已开启的本机传感器**　玩家确定已有数据源并单独批准后，可选 `--monitor-source lhm` 或 `ohm`，必须同时指定 `--monitor-seconds`。宿主用[单项授权流程](m4_actions.md)中的 `monitor_delivery`，不要代填批准。通过本机 `root\LibreHardwareMonitor` 或 `root\OpenHardwareMonitor` 的 WMI Sensor 类读取温度、频率、功耗、负载和可用的显存用量。仅匹配已知标识和单位。每次查询最多保留 256 个候选传感器，设备不唯一、读数重名或来源变化时跳过或停止。不启动工具、不安装驱动、不扫描其他提供程序，不推测缺失值。数据源不可用时提示玩家可选的导入路径。

直接使用命令行的玩家也可主动指定 `--monitor-seconds`（省略数值为 120，可填 2–600 的整数）。不传此参数不进行限时采样。与 `--deep` 的 1–15 秒检查互斥。Windows 目标采样间隔 2 秒，记录实际时间，计数器慢时样本可能更少。控制台可用 Ctrl+C 停止。脚本不启动游戏、不附加进程、不采集画面或内核 ETW。CIM 能提供的项目因设备而异，系统最忙 GPU 引擎不等于游戏占用，多显卡无法确认时省略显存。Windows 计数器无法提供可靠的游戏帧率、温度、功耗或逐帧时间。逐帧时间需从已有记录导入。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom performance --scenario home --target-fps 60 --resolution 2560x1440 --monitor-seconds 120 --format html --output "$HOME\nikki-load.html"
```

## 只读导入

每次限用玩家指定的 1–3 份本机普通文件。每份 CSV 最多 32 MB，JSON 最多 4 MB，最多 25 万行、2048 列和 800 万个 CSV 单元格，连续时段最长一天。使用已停止写入的副本，避开受保护目录、硬链接与重解析点。CSV 可用 UTF-8、带 BOM 的 UTF-16、GB18030 或常见西文编码，可用逗号、分号或制表符分隔。未知字段不进入诊断。玩家无需另装工具。

```powershell
python -X utf8 -B .\scripts\run_diagnosis.py --symptom performance --scenario photo --monitor-file "$HOME\sensors.csv" --monitor-offset +08:00 --monitor-file "$HOME\frames.csv" --monitor-start "2026-12-24T20:00:00+08:00" --incident-at "2026-12-24T20:00:30+08:00" --format html --output "$HOME\nikki-photo.html"
```

- **通用表格**使用 `at`（带时区的 ISO 时间）或 `elapsed_s`（从记录起点算起的秒数）。指标为 `cpu_c,gpu_c,hotspot_c,cpu_mhz,gpu_mhz,cpu_w,gpu_w,cpu_pct,gpu_pct,ram_mb,vram_mb,available_mb,fps,frame_ms,game_ping_ms` 中的任意组合。通用 JSON 示例为 `{"samples":[{"elapsed_s":0,"readings":{"gpu_c":66,"fps":58}},{"elapsed_s":2,"readings":{"gpu_c":67,"fps":56}}]}`。未知、读不清或单位不明的数值应省略。通用表中的帧时间是采样值，不能据此计算逐帧分位数。
- **LibreHardwareMonitor CSV** 保留设备标识和传感器名两行原始表头。时间按原始日志格式 `MM/dd/yyyy HH:mm:ss` 读取，已知时区时加 `--monitor-offset +08:00`。按设备标识分组，必要时用 `--monitor-gpu-index` 指定从 1 开始的显卡序号。无从确认设备时，保留可识别的 CPU 指标，略过有歧义的显卡读数。
- **HWiNFO** 识别 Date、Time 或日期、时间两列，支持日.月.年及年-月-日等明确格式，按实际列名和单位读取可识别的传感器。已知本机当时的时区才加 `--monitor-offset +08:00`。跳过重复表头及尾部硬件说明。重名指标默认跳过，仅在确认同名显卡列顺序一致后传 `--monitor-gpu-index 2` 选择第二列。不能确定时请玩家仅保留对应显卡的列。
- **PresentMon** 读取已有控制台 CSV，按列名区分 1.x、2.x 和新版输出。只取 X6Game 或 InfinityNikki 对应游戏可执行文件的单个进程和交换链。多组时请玩家选取目标段。区分提交间隔、应用 CPU 帧起始间隔、实际显示时长与生成帧显示时长。NA 和零帧间隔不计，帧类型未知时单独标注。原始 QPC 计数缺少频率时拒绝换算。相对时钟只在确认记录起点后加 `--monitor-start`，多个文件共享该参数时必须确认起点相同。QPC 毫秒仅按相对间隔分析。`GPUBusy` 按毫秒单独记录，不能直接当作 GPU 占用率。多份文件有绝对时间时显示共同覆盖的秒数，统计保持独立。帧率和占用来自不同文件时不触发调低阴影的建议。
- 游戏加加、小黑盒等截图和文字按 `references/player_guidance.md` 读取。一组读数用 `observations.monitor`，多组读数在 `prepare_delivery` 中传 `monitor_samples`。逐条确认时间和单位，仅保留白名单指标，默认在内存中处理。

## 区分网络波动与掉帧

对 `high_latency` 或 `performance`，只采信玩家确认的**游戏内网络延迟**（毫秒）和实际帧率。截图和文字由能看图的助手核对，单笔用 `observations.monitor`，同一来源的多笔按时间顺序给 `monitor_samples`。截图中只有一个数字或时间不明时只描述观察，不能据此绘制趋势。官网响应、渲染延迟、帧时间都不能代替游戏内延迟。

```csv
at,game_ping_ms,fps
2026-12-25T20:00:00+08:00,36,60
2026-12-25T20:00:02+08:00,38,60
2026-12-25T20:00:04+08:00,37,59
2026-12-25T20:00:06+08:00,81,60
2026-12-25T20:00:08+08:00,129,59
2026-12-25T20:00:10+08:00,146,60
```

- 同一表格优先用同一时间的读数。分别导入时需能唯一识别两列，并有可对齐的绝对时间。允许在重叠区间内互为最近的读数相差至多 0.5 秒，不反复使用同一个样本。仅在玩家确认共用起点后给相对时间表传 `--monitor-start`。PresentMon 仅用实际显示间隔估算每秒帧率。
- 先对齐完整数据，后缩减图表。指定故障时间时只比较覆盖该故障的前 30 秒（含当时）。至少 6 对读数、跨度至少 10 秒才对比首尾各三分之一的中位数。延迟增加至少 30 ms 且至少 50%，帧率下降至少 5 FPS 且至少 10%，分别作为提示。两者都变、只变一项、均未明显变化或数据不足要分开解释。首尾稳定也可能存在瞬时波动。不能据此断定服务器异常。

## 笔记本专项检查

利用已有只读系统检查中的机型和机箱类别识别便携设备，单有电池不足以认定笔记本。分别说明检查时的外接供电和节能状态、Windows 显卡偏好、故障日志中能对应到本机的显卡。缺失或设备不唯一时写明未知。不能将当前供电或偏好当成故障当时的事实。只看游戏程序本身的偏好，忽略同一目录下的启动器。核对故障记录中的 RHI 显卡，或时间覆盖该次异常且能唯一匹配的 D3D12 选用记录。只有显卡枚举顺序时，游戏实际使用的显卡仍未知。

结合已有温度、频率、功耗与帧率记录，只对照同一时段、同一设备的读数。温度升高伴随频率下降，或功耗和帧率同步下降时，请玩家核对通风、适配器、负载和厂商说明，不单凭读数判定过热或限功耗。核对“设置 → 系统 → 电源和电池”及“屏幕 → 图形”。有接电后的性能问题或确实用错显卡时，按 [Windows 单项修复](windows_repairs.md) 协助临时切换计划或调整单个游戏偏好。只读采集不更改设置。

## 如何解释数值

1. 图表每项最多 96 个点，保留首尾和局部极值。完整有效样本用于统计。横轴从记录起点算起，红色虚线标出已对应的异常时刻。明确给出 `--incident-at` 时，对已覆盖该时刻且前后 5 秒内有读数的导入记录，分别统计此前 30 秒（含当时）以及此后 30 秒。后段只用来对照。故障位于记录之外、时间不明或无法按时段统计时，不用整段均值推断故障时的负载。
2. 至少 6 组且跨度至少 10 秒才比较开头和末尾各三分之一样本的中位数。5 °C、200 MHz、10 W、512 MB 是展示变化的筛选值，不代表厂商限制或故障阈值。温度上升并伴随频率下降时，先对照厂商资料、负载与通风。只看某一项不能确认过热或供电故障。
3. 平均帧率按 1000 除以平均有效间隔（毫秒）计算。P95/P99 用最邻近的向上取整排名，至少需要 20/100 帧。1% Low 按最慢的向上取整 1% 帧的平均间隔换算。长帧指超过 50 ms 与中位数两倍中较大值的间隔。生成帧只显示时长，不能与显示帧重复相加。
4. 每次优先给一个可撤回的验证步骤。只有 GPU 占用率和帧率来自同一组时间点，各至少 6 个读数、跨度至少 10 秒，且 GPU 平均占用达到 95%、帧率均值低于目标的 90% 时，才考虑降低一档阴影。设备归属不明、目标未知或其他检查更优先时先核对。记下原值，同场景复测后可恢复原值。记录实际降低阴影用 `shadow_down`。证据不足时不推荐清缓存或换驱动。
