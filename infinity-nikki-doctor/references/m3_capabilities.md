# 只读检查、短时采样与报告交付

诊断脚本不改动游戏文件或系统设置。分诊可能跳过与本轮问题无关的检查，实际覆盖范围见 `probes`。根据玩家需要，可直接说明结论、查看结构化结果或导出离线报告。第 6 节给出 HTML 交付接口。

## 1. 运行库与系统组件

`scripts/collect_runtime_libs.py` 使用只读查询结果核对 VC++ v14 的 `Installed`、`Version` 及 .NET Framework 的 `NDP\v4\Full\Release`，并检查 System32 和 SysWOW64 中指定 DLL 是否存在。用 `runtime_libs.missing_critical` 定位已确认缺失的项目。未查到注册表状态时保留未知，文件存在也无法证明版本兼容、内容完整。

遇到缺失 DLL 或加载失败，先核对故障模块和架构，按需给出微软官方修复入口。诊断脚本不下载安装程序，也不复制单个 DLL。

## 2. 进程与窗口匹配

`scripts/collect_processes.py` 用 `process_name` 匹配已知进程名，用 `window_title` 匹配 `MainWindowTitle` 关键词。报告保留命中类别、`instance_count`、`window_hit_count`、`matched_by` 等信息，不保留完整窗口标题。

进程存在、功能开启和故障期间产生影响需要分别确认。可先问实际启用的录制、悬浮窗或加速功能，再决定是否有必要做单项对照。详见[后台程序排查](community_signals.md)。

## 3. 游戏配置与私有编码

`scripts/collect_game_layout.py` 只统计文件和目录的元数据。配置探针 `scripts/collect_game_config.py` 另行读取符合条件的文件，每个文件上限 128 KiB，跳过链接、重解析点及超限文件。可读文本按白名单取值，兼容 UTF-8、UTF-16 和 GBK。遇到重复键或特殊格式时可按行解析。

| 文件 | 读取范围与解释 |
|---|---|
| `PSOVersion.ini` | 只取 `PreCompiledPSOVersion`。值为 `0` 仅说明配置状态，无法据此判断来源或文件的只读属性。 |
| `GameUserSettings.ini` | 17 个白名单键，含 6 项分辨率、全屏、垂直同步及帧率设置，另有 `sg.ResolutionQuality` 和 10 项画质等级。 |
| `Engine.ini` | 只解析 9 个覆盖键，包括屏幕比例、纹理池、帧率上限和垂直同步等。结合 `user_engine_ini.overridden_keys` 检查可能的配置差异。 |

前两种文件以 `_XYP_` 开头时，返回 `status="private_encoded"` 和空 `values`。工具不逆向解密，也不改写文件或属性。结合 `diagnostics.read_note` 和 `quality_budget.current_reading` 说明哪些画质设置需要在游戏内核对。独立画质咨询只读取相关用户设置。

## 4. 转储文件

`scripts/collect_log_source_scan.py` 先登记 `.dmp` 的路径、大小与修改时间。若运行转储结构探针，`scripts/collect_dump_structure.py` 再按修改时间从新到旧选取至多 6 份，跳过大于 64 MiB 的文件。它打开二进制文件检查 MINIDUMP 头和流目录，按范围解析模块、异常、系统、线程计数等结构信息。

- `crash_evidence.dumps_metadata.structure` 区分检查、成功和拒绝的数量。`items` 中的 `exception_code`、`exception_name` 和 `top_modules` 可供核对。模块列表最多展示 6 个基名，无法据此认定故障模块。
- `MemoryList` 和 `Memory64List` 只记录存在标志，不读取转储内存载荷，不附加调试器或进行符号化。发现文件但未解析成功时，说明检查限制。

## 5. `--deep` 短时采样

普通诊断默认不启动短时采样。`scripts/run_diagnosis.py --deep` 默认请求 5 秒，`--deep-seconds` 可指定 1–15 秒。`scripts/collect_deep_sampler.py` 用 Windows PowerShell 读取以下 CIM 计数器，每轮之间等待 1 秒，实际耗时还包括查询时间。

| 字段 | 含义 |
|---|---|
| `cpu_percent` | 全机 CPU 占用 |
| `available_mb` | 可用物理内存 |
| `pages_per_sec` | 每秒换页数 |
| `pagefile_percent` | 页面文件使用率 |
| `disk_queue` | 平均磁盘队列长度 |
| `gpu_max_percent` | 采到的最忙 GPU 引擎占用 |

`deep_profile` 汇总有效读数的最小值、最大值与均值。峰值或低点只反映采样窗口内的压力，无法确定是哪个进程造成，也无法还原之前的故障。此处没有逐帧、温度、功耗或内核 ETW 数据。

限时监测使用独立参数 `--monitor-seconds`，不能与 `--deep` 同用。两类主动采样由宿主代办时都要先说明范围并取得本轮批准。出现蓝屏、意外重启或相关严重硬件事件时先暂停采样与复测。监测导入和截图读数见[性能指南](performance.md)。

## 6. 按需交付离线 HTML

可从本轮诊断直接用 `--format html` 输出。若需先复核证据与宿主权限，可使用以下流程，复用已有的本轮脱敏结果。

1. 在 Skill 根目录运行 `python -X utf8 -B scripts/run_diagnosis.py --format json`。按需补充症状、故障时间和可用的 `--official-snapshot`。未传快照时使用内置基线，注明资料时效。检查退出码为 0、标准输出为有效 JSON 且 `redaction.applied=true`。
2. 核对 `analysis`、`crash_evidence.incident_records`、`crash_evidence.ue_sessions` 和玩家反馈。区分本次错误、历史记录、可能诱因及证据缺口。时间不符时先核对故障时刻与时区。见[分诊说明](m4_triage.md)。
3. 按本轮权限重建分工。A 项仅列宿主能协助的操作，U 项列玩家手动步骤。需要导出 HTML 时用 `scripts/report_writer.py` 的 `export_delivery`，该函数会再次脱敏并调用 `scripts/report_html_report.py`。

下面的 Python 片段在宿主可导入 `scripts` 的环境中使用。`snapshot` 表示本轮脱敏诊断对象，`output` 是现有安全目录中尚未使用的 `.html` 路径。`game_root` 和 `steam_libraries` 填入已知的实际目录，未知时传 `None`。不要用脱敏占位符构造路径。

```python
from scripts.report_decision import prepare_delivery
from scripts.report_writer import export_delivery

# 示例宿主仅具备诊断能力。按本轮实际能力设置。
report = prepare_delivery(snapshot, capabilities={"diagnostics": True})
plan = report["repair_plan"]
current_plan_id = plan["plan_id"]
export_delivery(report, output, game_root=game_root, steam_libraries=steam_libraries)
```

- 显式传入的 `capabilities` 会替换默认值，未列能力关闭。无操作权限时传 `{}`。清单与复制的确认语都不授予执行权限，不能沿用旧报告的授权。修改清单后重新展示并单独确认。独立画质咨询和缓存请求分别使用 `quality_delivery`、`cache_delivery`。操作与结果流程见[授权说明](m4_actions.md)。
- 复核结论时可用 `review`，以非空的 `basis` 短句列表说明依据，按需修订 `cause`、`factors`、`limitations`、`confidence`、`direction`。用 `exclude_ids` 排除已试或不适用的动作。复测反馈可用 `follow_up` 提供 `summary` 和 `next_step`。发生系统严重异常时保留暂停复测提示。
- `export_delivery` 不覆盖已有文件。导出位置避开游戏、Steam 库、缓存、系统及反作弊目录。不要把标准错误中的本地路径写入交付内容。
- HTML 内嵌样式、图标与交互，加载时不请求外部资源。普通模式说明结论和分工，专业模式按问题类型展示证据、时间线或性能趋势。禁用 JavaScript 时仍可切换模式和展开内容。复制按钮只复制文字，由玩家决定是否发送。分享前检查两种模式中的个人信息。
- 报告和向导页底「关于」中的四个固定链接仅在玩家点击时打开外部网站，不附带诊断内容或答案。诊断资料里的网址仍以纯文本显示。

## 7. 中英文报告

`scripts/report_i18n.py` 归一化 `--lang`，读取 `assets/i18n_zh-CN.json` 或 `assets/i18n_en.json`。日志与证据摘录保留脱敏原文。`catalog_completeness` 检查词典缺项和多余键。调整语言支持时还需核对参数校验、渲染器中的文案、引导卡及双语样例。

## 8. 真机能力矩阵

`scripts/matrix_run.py` 汇总 17 项检查，输出 Markdown 或 JSON。它默认请求 3 秒短时采样，可用 `--no-deep` 跳过。采集和渲染覆盖率仅反映本轮检查结果。运行示例和状态判定见[真机能力矩阵](m3_matrix.md)。

## 分诊、系统旁证与候选动作

| 能力 | 检查方式与限制 |
|---|---|
| 症状分诊 | `scripts/triage_planner.py` 按分支与答案选择探针，记录跳过原因。`--no-triage` 跳过自适应分诊，不能用于监测流程。 |
| 系统策略 | `scripts/collect_system_policy.py` 核对 TDR、页面文件和显卡首选项，不修改注册表或系统策略。 |
| 后台 GPU | `scripts/collect_gpu_usage.py` 汇总一次 GPU 引擎读数，不注入或结束进程。 |
| WHEA 事件 | `scripts/parse_event_log_parser.py` 将 17、19、47 归入已纠正，18、46 归入严重。单条记录不能确定损坏的部件。 |
| 资料核验 | `scripts/parse_official_snapshot.py` 检查所提供的来源、日期、版本与配置表。脚本不自行联网，核验状态见[资料核验说明](official_verification.md)。 |
| 专业候选与客服草稿 | 故障诊断加 `--emit-actions` 可生成候选动作、重启提示和客服草稿。诊断过程不执行候选、不自动重启或上传附件。 |
