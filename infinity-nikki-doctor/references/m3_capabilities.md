# M3 与 M4 的只读能力和报告交付

## 一、使用范围

执行 Agent 负责核验官方资料与分析。诊断脚本只读采集、复核快照、输出脱敏结果。**最终交付 HTML 时执行第 6 节**。M4 增量见文末。

| M3 入口 | 读取边界 |
|---|---|
| `scripts/collect_runtime_libs.py` | 注册表与系统文件存在性 |
| `scripts/collect_processes.py` | 进程名和窗口标题关键字计数 |
| `scripts/collect_game_config.py` | 配置白名单，最多 128 KB |
| `scripts/collect_dump_structure.py` | 转储结构 |
| `scripts/collect_deep_sampler.py` | CIM 计数器 |
| `scripts/report_html_report.py` | 脱敏数据生成统一双模式 HTML，主题、基础件、总览及明细见同目录 `report_html_*.py` |
| `scripts/report_i18n.py` | `assets/i18n_zh-CN.json`、`assets/i18n_en.json` |
| `scripts/matrix_run.py` | 复用只读诊断，无新增采集 |

## 二、逐项要点

### 1. 运行库与系统组件（`runtime_libs`）
- 注册表只读。VC++ 查 `HKLM\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes` 的 Installed/Version，.NET 按 `NDP\v4\Full\Release` 映射 4.x。系统 DLL 仅查存在性。
- `missing_critical[]` 仅列关键缺失项，供引导卡参考。
- 如需修复，引导用户手动访问微软官网。禁止下载或静默安装。

### 2. 覆盖层窗口级检测
- 全项目禁用 `ctypes`，不枚举窗口句柄，无法取得窗口类名。
- `process_name` 匹配白名单进程名，`window_title` 根据 `MainWindowTitle` 关键字识别 OBS 等界面。
- 标题在内存匹配后立即丢弃。仅保留 `instance_count`、`window_hit_count`、`matched_by`。
- 命中不等于"已挂钩游戏"，报告统一表述为"建议手动退出后对照测试"。

### 3. `.ini` 只读白名单键与 `_XYP_` 边界
- `PSOVersion.ini` 只取 `PreCompiledPSOVersion`；`GameUserSettings.ini` 只取白名单 17 个键（分辨率、全屏模式、垂直同步等 + 10 个 `sg.*` 画质子项，含 1.5 新增的 `sg.PostProcessQuality`）。`Engine.ini` 只读解析有限覆盖键用于发现玩家自建覆盖。
- UE 的 ini 方言（`+Key=Value`、重复键、区段嵌套）会让 `configparser` 抛错并丢键，因此实现为"先 `configparser`，失败则行级 fallback"，**两者共用同一白名单**；读取前先判 `_XYP_` 魔数前缀，非私有编码再按 BOM/NUL 比例/GBK 容错解码（`decode_ini_bytes`）。
- UTF-8、UTF-16（含无 BOM）、GBK 按白名单读取。遇 `_XYP_`（`format="xyp_private_encoded"`）只报 `private_encoded` 和空 `values`，禁止解密或修改。通过 `diagnostics.read_note` 和 `quality_budget.current_reading` 提示游戏内核对。
- 读取前必须 `lstat` 再判链接：`is_reparse_or_link()` 对不存在的路径 fail-closed 返回 `True`，直接用它会把"文件不存在"误报成 `skipped_link`。
- 用途是回答"是不是被改成 `PreCompiledPSOVersion=0` 并置只读了"和"明文设置是否可读"，**不是**提供修改入口。发现值为 `0` 时只做风险提示与官方路径引导。

### 4. `.dmp` 结构级解析
- 只读 `MINIDUMP_HEADER`（签名/版本/流目录数与偏移）、`ModuleListStream`（模块基址/大小/名称基名）、`ExceptionStream`（异常码/地址/线程）、`SystemInfoStream`（架构/系统版本）。
- `MemoryList`/`Memory64List` **只标记存在**，绝不读取内存载荷；不调用 `dbghelp`、不附加调试器。
- 输出 `exception_code`/`exception_name`（如 `0xC0000005` `ACCESS_VIOLATION`）与 `top_modules`（仅基名，用于判断"崩在显卡驱动还是游戏模块"），供六维分类里的 `gpu_crash`/`init_failure` 交叉印证。

### 5. `--deep` 短时采样

此处指短时检查。限时监测、导入和截图读数见 `references/performance.md`。在对话中两种采样都需先展示范围并取得批准。
- 采样项为 CPU 占用、可用内存、进程私有工作集、句柄/线程数等 CIM 计数器，默认 5 秒、上限 15 秒，1 秒一轮。
- 结论只写"是否观察到压力信号"（如可用内存持续低于阈值），不写"是内存不足导致的崩溃"——单次短采样不能证因果。
- 与 ETW 的差别必须在报告里讲清楚：ETW 能看到内核栈与驱动等待，`--deep` 只能看到计数器趋势。

### 6. HTML 交互报告

#### 先作判断，再做交付

1. 在 Skill 根目录运行 `python -X utf8 -B scripts/run_diagnosis.py --format json`，传入已核验的快照、已知症状及本次时间。只读退出码 0 的 UTF-8 stdout，检查 `redaction.applied=true`。已有本轮结果直接复用。
2. 先读 `analysis`。用 `crash_evidence.incident_records`、`ue_sessions`、实际用户反馈和适用的官方公告逐项复核。直接错误、可能诱因、反证和无法确认的细节分开写。指定时间和记录不符时优先补证，不把历史推论套给用户。参考 `references/m4_triage.md`。
3. 核对宿主工具和当前权限。只把有依据、真的可以操作的内容列入 A 项，其他可行的交互步骤列为 U 项。区分预览、检查与后续变更。排除已尝试无效的项目。方法见 `references/m4_actions.md`。
4. 用共享的 `scripts/report_html_report.py` 渲染单个 HTML。直接导出 `--format html` 走同一流程。普通模式保留结论和「AI 可以帮你做的」「需要你操作的」两栏。独立画质咨询在玩家要求导出时沿用同一布局。必须保留双方空态、对话确认方式及当前真实状态。严禁用另写的单视图或简短摘要代替最终页面。

#### 交付接口

在宿主的受信任 Python 上下文中将 Skill 根目录加入模块搜索路径。下面的 `snapshot` 是本轮脱敏 JSON 对象，`output` 位于已有的安全交付目录。不要从用户提供的旧文件继承计划或授权。

```python
from scripts.report_decision import prepare_delivery, result_delivery
from scripts.report_writer import export_delivery

# 按当前宿主实际权限赋值。缺少的能力默认关闭。
caps = {"diagnostics": True, "cache_preview": True, "cache_apply": True, "sfc_verify": False}
report = prepare_delivery(snapshot, capabilities=caps)
export_delivery(report, output, game_root=game_root, steam_libraries=steam_libraries)
plan = report["repair_plan"]
current_plan_id = plan["plan_id"]
```

- `game_root` 与 `steam_libraries` 使用已掌握的本机实际目录，未知时传 `None`，不把脱敏占位符当作本机路径。不要在游戏、Steam 库、缓存、系统或反作弊目录中交付。只在撰写报告时导出，`export_delivery` 不覆盖已有文件。路径与 stderr 不写入成品。
- 复核有补充时传入 `review`，其 `basis` 必须给出具体依据的短句列表。可同时修订 `cause`、`factors`、`limitations`、`confidence`、`direction`。原始签名和执行资格由程序保留。若所指故障有变，先修正时间并重新分析。用 `exclude_ids` 排除已试、失效或不适用的动作，重新展示并取得批准。复测时可传 `follow_up={"summary": 问题变化, "next_step": 下一步}`，分别标明用户反馈和可比的新记录。
- 闪退报告专业模式保留完整历史的 Top-3、分诊、六维评分、分轨时间线、日志与核验来源。性能报告单列对应时段的趋势、帧率、设备与检查记录，不把旧闪退候选列作修复步骤。对话复测反馈仅展示实际提供的内容和历史对比。所有分数仅表示参考排序。缺值保持未知，独显基准和稳定性试验分开。需要客服草稿时采集阶段加 `--emit-actions`。用户自行决定是否提交或分享附件。
- HTML 内联样式、图形与交互，不引入网络资源。仅允许复制文本和本页导航，不能调用外部程序。复制确认文字不会发送或执行。禁用脚本仍可切换两种模式和展开文字。中英文界面由 `--lang` 设置，日志及引用保留原文。
- 核对普通页首屏、手机宽度、专业证据、复测结论、隐私和确认语句。对话先告诉用户发生了什么、为什么、谁做哪项，再附报告链接并等候答复。结果另存流程见 `references/m4_actions.md`。

### 7. 中英双语
- `normalize_lang` 归一语言码，读取 `i18n_{code}.json`。
- 两种语言的键必须一致，`catalog_completeness` 的 `missing`、`extra` 均为空。
- 新旧视图均按所选语言显示界面、图注与玩家指引。**日志和证据摘录保留脱敏原文**。
- 新增语言只需在 `assets/` 下放一个 `i18n_<语言码>.json` 并在 `SUPPORTED_LANGS` 登记。

### 8. 真机能力矩阵（`scripts/matrix_run.py`）
- 一次只读诊断 → 17 行能力矩阵（状态、判定、证据字段、备注）+ 机器指纹（系统版本、GPU、驱动、内存、Python），Markdown 默认输出，`--json` 给机器读。
- 状态语义：`ok`（正常）/ `degraded`（`not_found`、`partial`、`skipped` 等"本机无证据"）/ `fail`（渲染或模块异常）。**只有 `fail` 需要排查**。

## 三、验证方式

```powershell
# 真机能力矩阵（默认带 3 秒深挖采样；--no-deep 更快）
python -B scripts/matrix_run.py --no-deep
```

矩阵反映是否读到数据，不能据此判定设备或游戏正常。填写模板与判定标准见 `references/m3_matrix.md`。

## 四、M4 增量

| 能力 | 落点 | 只读手段 | 明确不做 |
|---|---|---|---|
| 症状自适应分诊 | `scripts/triage_*.py`（`symptom_branches`/`hypothesis`/`questionnaire`/`planner`） | 纯数据分支表 + 快照打分；跳过的探针在 `_probe` 包装层记 `skipped` 并写理由 | 不猜结论、不隐藏已跳过的检查项；`--no-triage` 跳过自适应分诊，保留本版本其他报告字段 |
| 系统策略快照 | `scripts/collect_system_policy.py` | 经 `win_cim` 只读读 `TdrLevel/TdrDelay/TdrDdiDelay/HwSchMode` 与页面文件、双显卡首选项 | 不写注册表（因此绕开 `winreg`，红线 AST 审计禁止该导入）、不改页面文件、不改 TDR |
| 后台 GPU 占用 | `scripts/collect_gpu_usage.py` | 单次 `Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine` 采样 + 纯聚合 | 不持续轮询、不挂钩进程、不结束进程 |
| WHEA 硬件纠错旁证 | `win_cim` 事件网关 + `event_log_parser`（`kind="whea"`） | 只读事件查询，17/19/47 归入已纠正，18/46 归入严重 | 不判硬件好坏、不劝换件；同期严重事件、蓝屏或意外重启时先暂停游戏复测 |
| `Engine.ini` 覆盖检测 | `scripts/collect_game_config.py`（`user_engine_ini` 白名单键） | 只读白名单键 + `overridden_keys` | 不改文件、不写游戏目录；仅作为候选对照方向提示先备份再验证 |
| 官方核验 | `scripts/collect_official_snapshot.py`、`scripts/parse_official_snapshot.py`、`scripts/validate.py` | 按 `references/official_verification.md` 校验路径、来源、全文、日期、版本、三档与修复状态 | 不信自报标签，不以旧覆盖新，降级说明原因和确认步骤 |
| 候选动作与重启 | `scripts/actions_*.py` | 见 `references/m4_actions.md`。生成待批准的分工清单，另保留专业候选项，限制参数及域名，驱动仅物理独显和厂商交互页 | 不执行、不静默安装、不自动重启，`pending_reboot.json` 只作参考 |
| 客服材料草稿 | `scripts/report_support_bundle.py` | 由报告纯函数生成工单标题/正文草稿与附件清单（`packaging_owner="agent_draft_user_confirm"`） | 不打包、不上传、不改动任何原始日志；提交与否由用户决定 |
