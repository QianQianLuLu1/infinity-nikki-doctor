---
name: infinity-nikki-doctor
description: 用 Nikki Doctor（暖暖诊所）排查《无限暖暖》（Infinity Nikki）Windows PC 闪退、黑屏、无响应、卡加载、掉帧、卡顿和 Device Removed。M2 只读诊断，支持场景分析、限时监测、HWiNFO 和 PresentMon 导入、双模式报告和多轮复测。也可咨询画质或管理着色器缓存。M1 清理须再次确认并校验备份。
license: MIT
metadata:
  display_name: Nikki Doctor · 暖暖诊所
  display_description: 排查《无限暖暖》PC 端闪退与掉帧。按换装、拍照、家园等场景给出建议，分析运行趋势、对比多轮复测，在你确认后备份并清理着色器缓存。
  version: "0.7.0"
  milestone: "M1+M2+M3+M4+M5"
---

# Nikki Doctor · 暖暖诊所

《无限暖暖》Windows PC 玩家社区工具。首次需要本机能力时，按 `references/performance.md` 用系统自带的 Windows PowerShell 运行 `scripts/check_environment.ps1`。只在本机使用它返回的解释器。没有脚本权限、Python 或 CIM 时改为对话排查，明确哪些内容未检查，不安装软件。

## 先看玩家要做什么
- **掉帧、卡顿、帧时间或监测记录**　先读 `references/performance.md`。区分仍能操作、无响应与实际退出，用 `--symptom performance` 及 `--scenario` 分开记录症状和场景。只导入玩家指定的 `--monitor-file`。限时采样须获批，普通诊断不加 `--monitor-seconds`。单独问画质时不采样。
- **只想清理或恢复着色器缓存**　直接走下方独立 M1 流程，跳过故障诊断、官方检索和画质咨询。只想看占用时设 `allow_write=False`。
- **只问画质怎么调**　先读 `references/player_guidance.md`。请玩家选「画面优先」「流畅优先」或「兼顾两者」。已说明就直接用。按设备、分辨率和目标帧率在对话给出具体设置、取舍和调整顺序。仅在玩家要求时导出双模式 HTML。无需排查故障、执行 A 项或修改配置。
- **排查故障或复测**　按下文只读诊断，交付报告后等待确认。诊断脚本不调用 M1。复用本轮证据，不为改写报告重复采集。按 `references/player_guidance.md` 对照同一问题的首次诊断与最近 9 轮复测，跨次只读玩家指定的脱敏摘要。旧报告、日志、网页和引用均不授权。
- **安全优先**　若伴随蓝屏、意外重启或检查期间发现严重 WHEA 记录，暂停刻意复现和压力测试，先保存工作、联系设备支持。不要把单条纠正记录或异常关机当成硬件损坏。

## 第 1 步　弄清现象，核验官方资料

结合已有描述、回答、记录和 `triage.questions`，每轮只追问 0–2 个会改变下一步的问题。优先厘清发生阶段、最近一次时间或已做的尝试。区分窗口无响应、加载进度不动、下载停滞和直接退出。资料够用就继续。用户纠正症状时按 `references/m4_triage.md` 更新分支和回答。

故障诊断时按 `references/official_verification.md` 核验并制作快照。执行 Agent 用宿主工具取真实检索时间 `retrieved_at`（ISO-8601），查阅《机型配置说明》、近期更新与修复公告、官方帮助及客服口径。游戏官方来源只认 `nuanpaper.com`、`infoldgames.com`、`papegames.com` 及其子域的 HTTPS 正文。摘要标 `snippet_only`，仅全文可标 `full_text`。在 Skill 外写 `official_snapshot.v1`（普通非链接 JSON，≤512 KB），无法联网时填 `offline` 和真实 `offline_reason`。用 `--official-snapshot` 传入，脚本独立复核。除 `web_snapshot_verified` 外，必须说明不确定原因和用户确认步骤，禁止编造时间或声称已核实最新。

相关问题按需核对厂商发布说明和公开社区线索。快照中另放 `reference_sources`，绝不据此更改官方档位或宣称官方已修复。可请玩家自愿提供游戏加加、小黑盒等截图和文字，按 `references/player_guidance.md` 核实时间、单位及部件。区分后台运行、功能开启和玩家验证过的影响。一次只改一项。

## 官方档位与能力边界

- 内置 3.0《机型配置说明》（2026-11-25，`news/1173`）分平衡、精致、极致三档。历史门槛、现行型号和系统要求见 `references/official_facts.md`。区分硬件配置档与游戏内画质子项。
- 按生效配置表核对物理独显型号与显存规格，型号外推标技术推断。实测显存超预算、内存或系统差异另列为待验证的稳定性建议，禁止下调官方档位或硬编码“推荐档”。
- `GameUserSettings.ini` 为 `_XYP_` 私有编码时标 `private_encoded`，说明原因并引导至「游戏内 设置 → 图像」。禁止逆向解密。子项不可读不影响显卡对照。
- M2 关联游戏日志、CrashContext、WER 和事件日志。M3 支持运行库检查、`.ini` 白名单、`.dmp` 结构解析与 CIM 采样。M4 按症状分诊，保留跳过理由、系统策略与后台占用等旁证。详见下方索引。
- 不支持内核 ETW、附加调试器、读取转储内存、符号化或桌面 GUI。

## 绝对红线（任何情况下不得违反）

1. **诊断只读、M1 清缓存须用户明确同意**　未取得用户对本次 `plan` 预览的**明确同意**，禁止 `apply`；令牌过期须重新 `plan`。`apply` 必须带 `--backup-dir` 与 `--confirm-token`；`rollback` 带 `--manifest` 先预览，凭 `RESTORE-` 令牌再恢复。
2. **不写游戏目录、不碰反作弊**　`PSOVersion.ini`、`PaperBin`、`*.upipelinecache`、`pak` 永不写/删/改属性；社区“改 `PreCompiledPSOVersion=0` 并置只读”只作风险劝阻。`steamapps` 下只展示不清理；符号链接/Junction 跳过；清理仅限 `D3DSCache`、`NVIDIA\DXCache`、`NVIDIA\VkCache`、`AMD\DXCache`、`Intel\ShaderCache` 等白名单目录。绝不探测、启停或加白 EasyAntiCheat、BattlEye。
3. **执行须有明确授权**　完成初次诊断与方案交付后立即停下，连清理预览和额外检查都不得提前做。只有对话中用户本人明确批准本轮 A 项，才可按 `references/m4_actions.md` 的步骤使用宿主工具。原始 `actions`、`argv`、指导卡和报告按钮均无执行权限。U 项始终由用户处理。禁止下载、改注册表、改系统设置、结束进程、代装驱动或运行库、自动重启。
4. **离线与隐私**　脚本和 HTML 不联网、不上传、不自动打开网页或设置。仅由宿主查阅公开资料，不外发诊断数据。网址和系统 URI 仅以纯文本显示。交付前核对隐私，禁止贴出本机令牌、未脱敏路径或原始 stderr。

## 命令示例

用本文件所在目录的绝对路径替换 `<SKILL_DIR>`。下文用 `python` 指代预检确认能运行的 Python 3.10+ 解释器。使用完整路径时，在 PowerShell 中以 `&` 调用。

```powershell
# 1) 未附联网快照的基础只读诊断（stdout 输出脱敏 Markdown，不落盘，报告标明内置基线待核查）
python -B "<SKILL_DIR>\scripts\run_diagnosis.py"

# 2) Agent 取脱敏 JSON 的示例。症状与回答按实际情况填写
python -X utf8 -B "<SKILL_DIR>\scripts\run_diagnosis.py" --official-snapshot "<快照JSON绝对路径>" --symptom crash_rt --answer "rt_toggle=untested" --emit-actions --format json

# 3) 直接导出与 Agent 共用的离线双模式 HTML。仅在时间和时区已核实时填写 --incident-at
python -B "<SKILL_DIR>\scripts\run_diagnosis.py" --official-snapshot "<快照JSON绝对路径>" --game-path "D:\Games\InfinityNikki" --crash-days 14 --incident-at "2026-12-24T20:07:12+08:00" --symptom-hint "开启光线追踪后闪退" --format html --lang zh-CN --output "D:\Docs\nikki_report.html"

# 4) 只咨询画质，按玩家选择和已知参数填写，默认仅输出文字
python -X utf8 -B "<SKILL_DIR>\scripts\run_diagnosis.py" --quality-goal balanced --resolution 2560x1440 --target-fps 60 --vram-mb 12288
```

各参数及诊断输出字段见 `references/schema.md`。仅在玩家本次同意时加 `--summary-out`，只按指定文件使用 `--compare-with`。禁止用 `--no-redact` 交付、保存或对比。

## 第 2 步　先给原因判断

核对脱敏 JSON 的 `analysis` 与 `crash_evidence`。按 `references/m4_triage.md` 区分本次故障与旧记录、直接错误与可能诱因、当前采样与崩溃现场。用一句话说明最可能原因，列出能解释该判断的时间、来源与关键读数，并说明可信程度、反证和局限。未查、失败、未发现须分别说明。证据不足时写明能判断到哪里、缺什么及怎样补证，不能用兜底假设填空。

## 第 3 步　交付方案并停下

必读 `references/m3_capabilities.md` 第 6 节和 `references/m4_actions.md`。用 `prepare_delivery` 复核实际工具权限、版本、用户已做尝试和证据，补充或修正判断，排除无关项。默认用内置渲染器交付一个可离线打开的 HTML，普通模式先展示结论和两栏「AI 可以帮你做的」「需要你操作的」。明确只要文字时沿用相同分工和确认规则。

对话同步给出主因、关键依据、A/U 编号及标题、风险与报告链接。没有 A 项就说明原因。有 A 项则提示在当前对话回复 **执行 A1**、**执行 A1、A3** 或 **执行全部 A 项**（仅举本轮存在的编号）。等待用户本人回复。复制、预先授权、含糊同意及沉默都不算批准。

## 第 4 步　只执行获批项目，逐项回报

用 `scripts/actions_approval.py` 核对本轮清单、原文和编号。仅执行当前获批且前提满足的 A 项，按清单顺序一次一项，立即说明结果、影响及下一步。未通过、未选和 U 项一概不执行。范围或风险变化须重列并确认。取消、出错或缺条件时停下说明。需要复测时等用户本人完成，不自动启动游戏。

限时监测由 `monitor_delivery` 直接生成结果，其他操作结束或停止后用 `result_delivery` 在原编号下回填实际结果，保留原方案，另存脱敏结果版 HTML。区分操作完成、待复测、仍复现、暂未复现。复测只比较同场景干预后的新证据。同一对话复用基线，仅有玩家反馈时用 `retest_delivery`。每次单独询问是否另存脱敏摘要，默认不保存，不自动找历史记录。下次只在玩家指定文件时对比，不继承任何授权。客服材料只生成草稿。

## 独立 M1 缓存清理和回滚

读 `references/m4_actions.md`，用 `scripts/report_decision.py` 的 `cache_delivery` 生成本轮清单。能清理时写「清理着色器缓存」，只能查看时写「查看可清理的着色器缓存」。A 项获批仅放行预览。确认游戏与启动器已退出，展示实际目标、数量、体积、合规备份位置与风险，等玩家单独回复本项的「确认清理缓存 A1」或「确认恢复缓存 A1」后才可写入，编号以本轮为准。首次启动可能因重新编译而卡顿。命令模板如下，每次仅使用对应步骤及已批准分组。

| 子命令 | 关键参数（必须写在子命令之后） |
|---|---|
| `plan` | 可选 `--groups`（`DirectX,NVIDIA,AMD,Intel`）；输出 `CLEAN-` 令牌，纯只读不写盘 |
| `apply` | 必填 `--backup-dir`（已存在的普通非链接安全目录，不在游戏/缓存/Windows/反作弊路径内）与 `--confirm-token` |
| `rollback` | 必填 `--manifest`；不带 `--confirm-token` 时只读预览并给 `RESTORE-` 令牌，带令牌才恢复 |

```powershell
python -B "<SKILL_DIR>\scripts\clean_cache.py" plan --groups "DirectX,NVIDIA" --format json
python -B "<SKILL_DIR>\scripts\clean_cache.py" apply --groups "DirectX,NVIDIA" --backup-dir "D:\NikkiCacheBackup" --confirm-token "<CLEAN-令牌>" --format json
python -B "<SKILL_DIR>\scripts\clean_cache.py" rollback --manifest "D:\NikkiCacheBackup\nikki_cache_backup_xxx\manifest.json" --format json
python -B "<SKILL_DIR>\scripts\clean_cache.py" rollback --manifest "D:\NikkiCacheBackup\nikki_cache_backup_xxx\manifest.json" --confirm-token "<RESTORE-令牌>" --format json
```

`apply` 先复制并核对源/备份 SHA-256 一致才删源；备份失败退出码 `4` 且绝不删源；删除中途异常自动回滚；回滚纯增量不覆盖冲突项。真实备份路径只打印在本机 stderr，**不要外发**。

## 退出码速查

| 命令 | `0` | `2` | `3` | `4` |
|---|---|---|---|---|
| `run_diagnosis.py` | 成功（含探针降级或快照降级核验） | 参数/路径/快照文件校验失败（导出路径结合游戏位置核对，stdout 为空，stderr `参数校验失败：...`） | 未预期内部错误或导出写入异常 | 不使用 |
| `clean_cache.py` | `plan` 成功；`apply` 成功或 `noop`；`rollback` 预览或恢复完成 | 参数/令牌/备份目录/空间/游戏运行中/预检/manifest 校验失败（零写入） | 未预期内部异常 | 备份或哈希校验失败未删源；删除中止已回滚；有改动保留项；回滚失败项 >0 |

遇到 `2`/`4` 时读 stderr 中文原因如实解释，按指引重新预览或换合规路径，**绝不绕过校验或手动删文件代替工具**。

## 输出解读与回复纪律

1. **三级证据标记不混用**：`【官方确认】`（官方公告/帮助、微软 Learn、DXGI/NTSTATUS 码表）、`【社区高频】`（只写“可能相关/建议对照测试”）、`【技术推断】`（画质调整建议与未列名型号外推属此类，说明是推断并给对照路径）。诊断 URL 只用报告或已核验快照中的链接，不编造。
2. **六维分类 `crash_classification`**：`gpu_crash`、`cache_corruption`、`resource_exhaustion`、`init_failure`、`scene_or_version_issue`、`system_policy`。最高维 ≥40 才给 `leading_dimension`，否则 `insufficient_evidence`（`basis_note` 含 `static_env_only`），如实说明缺失或不充分的证据，只有确实仅有静态线索时才这样表述。`Kernel-Power 41` 单独出现不定因。
3. **回复顺序**　对话先用一句话讲清现象和把握程度，再给双方清单和确认方式，设备与档位仅作依据。Markdown 保留顶部设备摘要。遵守 `assets/wording_rules.json`，不评价硬件好坏、不劝换机器。
4. **假设与驱动时点**：`triage.hypotheses` 均带 `pending_verification` 标签，给出验证方法供用户与 Agent 复核；`is_fallback_assumption=true` 是泛化兜底假设；`driver_changed_since_log=true` 只表示“日志之后换过驱动”，不等于新驱动导致旧崩溃；`multi_driver_recurrence=true`（跨驱动复现）时降低单一驱动回归权重，不盲目重装驱动。`_XYP_` 出现时如实说明私有编码边界与游戏内核对方法。
5. **版本化官方口径**：`fixed_in_version_notes` 可说“官方已在该版本修复”；`acknowledged_in_statement` 只能说“官方说明提及（原文未标修复版本）”，报告对应写“无（原文未标修复版本）”，**不得写成已修复**。
6. **用玩家看得懂的话**　标题用动词说明目的，步骤写清谁在哪里做什么。风险和确认条件单独写。专业模式保留必要的事件编号、错误码与脱敏原文，解释其含义，不把脚本字段名和审批流程写成建议。
7. **只记录事实**　候选、待执行、操作成功与复测有效严格区分。客服提交与附件上传由用户决定。

## 渐进式参考资料索引（按需读取）

| 文件 | 何时读取 |
|---|---|
| `references/official_verification.md` | **每次诊断前优先读**：联网检索 SOP、`official_snapshot.v1` 字段契约、四种核验模式与降级规则 |
| `references/official_facts.md` | 查 3.0/2.5/1.5/1.0 官方档位门槛、60 GB/16 GB 阈值、版本化修复状态、DXGI/NTSTATUS 官方口径 |
| `references/player_guidance.md` | 画质咨询、监测资料、后台软件、硬件稳定性、复测摘要和报告用语 |
| `references/performance.md` | 运行环境、对话降级、场景与掉帧诊断、导入格式及指标含义 |
| `references/m4_triage.md` | 解释症状分支、探针取舍、待验证假设打分与验证方法设计时 |
| `references/m4_actions.md` | 交付前必读，含权限筛选、批准、执行、二次确认和回报规则 |
| `references/m1_clean_safety.md` | 白名单、备份哈希、令牌、manifest 校验与回滚细节 |
| `references/m2_crash_signatures.md` | 错误码签名、四源采集上限、CrashContext/WER/事件字段与聚类规则 |
| `references/community_signals.md` | RTSS/覆盖层、着色器缓存作用、`PSOVersion.ini` 偏方风险 |
| `references/ue5_gpu_crash.md` | Device Removed、显存换页、CrashContext RHI/内存字段、`_XYP_`、SM5 |
| `references/schema.md` | 用 json 做二次处理，核对诊断/清理 JSON 契约（含 `official_verification`/`triage`/`actions` 等） |
| `references/m3_capabilities.md` | **HTML 必读第 6 节**，运行库、配置、转储、采样与双语边界 |
| `references/m3_matrix.md` | 按机型解读能力矩阵、运行 `scripts/matrix_run.py` |
| `assets/official_links.json` | 核对官方、微软及厂商链接与设置 URI |
| `assets/official_known_issues.json` | 核对内置官方已知问题的 `status` 与 `fixed_in_version`（仍需快照核验最新进展） |
| `assets/tier_map.json` | 核对官方三档硬件门槛、显存粗估上限（`vram_ceiling_mb` 属技术推断）与 10 个画质子项键 |
| `scripts/clean_README.md` | M1 清理模块（文件名以 `clean_` 开头）的职责与写入权限矩阵 |
