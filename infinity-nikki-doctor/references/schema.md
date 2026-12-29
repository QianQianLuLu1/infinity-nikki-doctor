# Nikki Doctor · 暖暖诊所｜诊断、缓存与复测数据格式

0.11.0 保留 `m2.v1` 与 `m1.clean.v1`。新摘要使用 `diagnosis_summary.v3`。读取 v1 时在内存中补上空历史和空性能指标，v1 和 v2 均补空 `repair`。旧报告、历史摘要及快照均不能授权。

## 一、诊断命令 `run_diagnosis.py --format json`

在 Skill 根目录运行 `python -X utf8 -B scripts/run_diagnosis.py --format json`，stdout 输出一个默认脱敏的 JSON 对象。脚本离线读取证据，不调用 `clean_cache.py`。`--no-redact` 仅用于本机 JSON 调试，不能与报告导出、摘要保存或比较、监测或独立画质咨询同用。

下表描述常规故障诊断（`m2.v1`，`mode=M2_READ_ONLY`）。`--quality-goal` 返回 `quality.v1`，`mode=quality`。宿主的缓存清单与对话复测分别使用 `mode=cache` 和 `mode=feedback`，详见下文“独立咨询、缓存和跨次对比”。读取结果时同时核对 `schema_version` 和 `mode`。

> 对话、报告与工单统一引用 `analysis` 及 `repair_plan`。旧字段 `top_reasons`、`triage.hypotheses`、`advice_summary`、`guide_cards` 与 `actions` 仅供专业模式追溯，不能视作执行队列。

### 1. 顶层字段
| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | string | 固定 `"m2.v1"`（保留历史字段，向后兼容） |
| `skill_version` | string | 固定 `"0.11.0"`（`schema_version` 仍为 `m2.v1` 以向后兼容） |
| `analysis` | object | 本次判断，字段见下文 |
| `repair_plan` | object | 默认提供两类清单，与是否传入 `--emit-actions` 无关 |
| `mode` | string | 固定 `"M2_READ_ONLY"` |
| `generated_at_utc` | string | ISO-8601 UTC 生成时间 |
| `redaction` | object | `{applied: bool, forced_on_markdown: true, policy: string}`；Markdown 与 HTML 始终强制脱敏 |
| `write_policy` | object | 记录默认零写、游戏目录是否修改（恒 `false`）、缓存是否清理（恒 `false`）、注册表/系统策略是否修改（恒 `false`）、是否请求 `--output`、`diagnostic_never_invokes_clean_cache: true` |
| `input` | object | `crash_days`、`incident_at`、`extra_log_path_supplied`、`symptom_hint_supplied`、`system_stop`、`deep_enabled`、`deep_seconds`、`lang` 和 `official_snapshot_supplied`。不写入症状原文，摘要导出意愿放在 `write_policy.summary_requested` |
| `monitoring[]` | array | 有监测请求时提供。按来源独立展示，文件名、原始行和截图不进入字段。系统异常时限时采样可跳过 |
| `performance_goal` | object | 可选 `resolution`（宽、高组成的数组）及 `target_fps`。未知项为 null |
| `reference_review` | object | `sources[]`、`topics[]`、`game_version`、`version_mismatch`、`baseline_review_due`。补充来源只保留厂商资料，忽略旧快照中的其他来源。详见 `references/official_verification.md` |
| `test_info` / `comparison` / `prior_rounds` | object / object / array | 本轮复测、与上次对比及有序历史。均为可选项 |
| `game_discovery` | object | `{found, source, install_dir, x6game_dir, steam_libraries[], notes[]}`；脱敏后路径显示为 `<GAME_ROOT>` 或 `<STEAM_LIB_n>` |
| `system` | object | `{os_caption, os_version, os_build, os_architecture, total_ram_gb, free_ram_gb, pagefile}` |
| `gpu` | object | `{adapters[], physical_adapter_count, virtual_adapter_count, has_discrete_gpu, has_integrated_gpu, only_integrated, has_basic_display_only, user_gpu_preference}` |
| `storage` | object | `{install_dir, path_analysis, drive, file_system, total_gb, free_gb, free_bytes, min_recommended_free_gb, meets_60gb_recommendation, media_type, unit_note, reason}` |
| `processes` | object | 覆盖层进程与窗口标题关键字只读匹配计数（`window_title` 匹配后立即丢弃标题原文，只保留 `window_hit_count` 与 `matched_by`） |
| `shader_caches` | array | 通用着色器缓存只读清单（厂商目录 + 每个 Steam 库 `steamapps\shadercache` 各一项），**仅 LIST 不清理** |
| `game_layout` | object | 记录游戏目录及 `PSOVersion.ini` 的存在性、大小与修改时间。配置探针另在 `game_config.psoversion.values` 返回可读的 `PreCompiledPSOVersion`，不修改文件或属性 |
| `top_reasons` | array | 按依据列出 0 至 3 项候选方向，不补位，结构见 §2.3 |
| `advice_summary` | object | `{immediate[], needs_confirmation[], official[]}` 三档建议文案列表 |
| `crash_classification` | object | 六维崩溃维度参考分类结果，结构见 §2.4 |
| `crash_evidence` | object | M2 跨源只读崩溃证据关联汇总，结构见 §2.5 |
| `guide_cards` | array | 官方/技术引导步骤卡列表，见 §2.6 |
| `official_known_issues` | array | 来自 `assets/official_known_issues.json` 的内置版本化官方已知问题目录，见 §2.7；**最新是否有新增已知问题以 `official_verification` 联网核验结果为准** |
| `probes` | array | 检查记录 `{name, status, elapsed_ms, note}`。状态包括 `ok`、`partial`、`not_found`、`unavailable`、`error`、`timeout`、`skipped`。区分未找到记录、无法取得读数和按分支跳过 |
| `scope_notice` | object | `{covered, not_covered}` 明确当前已实现范围与未覆盖项（含基础诊断离线、`_XYP_` 不解密、内核 ETW 未做、`.dmp` 仅结构解析、联网检索由执行 Agent 完成后经 `--official-snapshot` 传入等说明） |
| `runtime_libs` | object | `{available, status, vc_runtime, dotnet, system_dlls[], missing_critical[], note, ...}`。只读检查运行库和系统 DLL |
| `game_config` | object | `{available, read_only: true, psoversion, user_settings, user_engine_ini, warnings[], note, ...}`；详见下方 `.ini` 结构说明 |
| `deep_profile` | object | `{enabled, status, duration_sec, sample_count, counters[], findings[], note}`；CIM 计数器统计（无管理员、不加载内核驱动、不落盘 ETL） |
| `lang` / `i18n` | string / object | 报告语言 `zh-CN` 或 `en`。`i18n` 为 `{lang, supported[], catalog_dir, catalog_keys, missing[], extra[], evidence_text_policy}`，对应 `assets/i18n_zh-CN.json` 与 `assets/i18n_en.json` |
| `cpu` | object | `{available, name, cores, logical, max_clock_mhz, status}`：CPU 只读摘要，不采集序列号 |
| `quality_budget` | object | 官方基准建议档位 + 实测显存预算对照，见 §2.8 |
| `device_card` | object | 设备摘要、官方配置对照及基准档位，见第 2.9 节 |
| `official_verification` | object | 官方资料核验结果与来源索引，见第 2.12 节。未传快照时 `mode="builtin_baseline"` |
| `system_policy` | object | `{available, checks[], findings[], finding_count, registry_read_only: true, note}`；`findings[].code` 含 TDR、页面文件、独显首选项、`engine_ini_overridden` 等，只读无写入 |
| `gpu_usage` | object | 单次后台 GPU 引擎占用采样聚合（无管理员、不持续轮询、不结束进程） |
| `triage` | object | （仅未加 `--no-triage` 时存在）`{branch, branch_label, branch_source, matched_keywords[], planned_probes[], skipped_probes[], hypotheses[], questions[], evidence_flags{}, actions_planned[], notes[], ...}`，见 §2.10 |
| `actions` | object | （仅加 `--emit-actions` 时存在）**候选参考动作信封**，见 §2.11 |
| `restart_gate` | object | （仅加 `--emit-actions` 时存在）`{restart_required, auto_restart_allowed: false, gate_message, action_ids[], exit_code_hint, pending_reboot_payload}`；`pending_reboot_payload` 是可供参考记录的 `pending_reboot.json` 内容模板（`auto_restart: false`、`user_decision_required: true`），脚本不自动写入该文件 |
| `support_bundle` | object | （加 `--emit-actions` 时由 `scripts/report_support_bundle.py` 生成）客服工单草稿与附件清单，见 §2.13 |

#### `game_config.user_settings` 白名单与诊断字段
- 基本字段为 `exists`、`path_label`、`status` 和 `values`。视读取结果附加 `size_bytes`、`mtime_utc` 和 `diagnostics`。`user_settings` 白名单有 17 个键，其中 11 个以 `sg.` 开头，包含 `sg.ResolutionQuality` 和 10 个画质子项。
- `status` 可为 `ok`、`not_found`、`skipped_link`、`skipped_oversize`、`read_error` 或 `private_encoded`。最后一种表示文件以 `_XYP_` 开头，`values` 为空。
- `diagnostics` 包含 `format`、`encoding`、`scanned_key_count`、`whitelist_matched_count`、`sg_matched_count`、`sg_keys_observed` 和 `read_note`。`format` 可为 `plain_ini`、`xyp_private_encoded` 或 `unknown`。读取失败或未命中时结合 `status` 和 `read_note` 核对原因。

### 2. 关键嵌套结构

#### 本次判断与授权清单

- `analysis` 含 `cause`、`confidence`（high / medium / low）、`basis[]`、`factors[]`、`limitations[]`、`direction`、`incident_at`、`status`（likely / historical / insufficient / observed / reported）、`dimension`、`rule_ids[]` 和 `scope`。后两项限定能用于本次处理的实际报错、适配器和显存样本。`reported` 表示根据玩家反馈暂未复现，不能由此判定问题已修复。用户提供的时间存于 `input.incident_at`。
- `crash_evidence.incident_records[]` 保留各来源事件的时间与对应规则。专业模式全窗口分类和单次故障可能不同。直接签名优先于全局评分。
- `repair_plan.v3` 含 `purpose`（`diagnosis`、`cache_clean`、`cache_restore`、`cache_verify`、`quality`、`windows_repair`）、`plan_id`、`status`、`agent[]`、`manual[]`、`approval_prompt`、`approval_example`。条目包括 `code`、`id`、`title`、`kind`、`why`、`steps[]`、`impact`、`risk`、`verify[]`、`rollback[]`、`manual_reason`、`status`、`result`。无支持证据时可为空。A/U 编号仅在所示清单内有效。`context_id`、`state_id` 只能辅助校验本轮状态，不能从报告中恢复授权。旧版仅供查阅。真实改变缓存文件时在结果项标记 `files_changed=true`。
- 复核或结果版可附 `follow_up`（`summary`、`next_step`）。初始诊断的 `write_policy` 始终描述采集阶段。执行进度由当前对话管理，仅把实际结论写到相应 A 编号下。不能从导入文件恢复授权。

#### 2.1 `pagefile` 与 `adapters[]`
- `pagefile.policy`：`"auto"` / `"manual"` / `"disabled"` / `"unknown"`；附分配与峰值 MB 字段。
- `adapters[]`：`name`、`vendor`（`NVIDIA`/`AMD`/`Intel`/`unknown`）、`gpu_kind`（`discrete`/`integrated`/`basic_display`/`virtual_remote`/`unknown`）、`pnp_device_id`（序列段脱敏 `<ID>`）、`driver_version`（4 段版本原样保留不误脱敏）、`driver_date`（WMI 日期，非安装日期保证）、`driver_version`/`wmi_adapter_ram_bytes`（附 32 位截断说明）。

#### 2.2 `shader_caches[]`
- `vendor_group`（`DirectX`/`NVIDIA`/`AMD`/`Intel`/`Steam`）、脱敏 `path`、`exists`、`file_count`、`total_bytes`/`total_mb`/`total_gb`、`latest_mtime_utc`、`status`、`skipped_links`、`skipped_protected`、`errors_count`、`truncated`、`elapsed_ms`。

#### 2.3 `top_reasons[]`
- `rank`（1..3）、`rule_id`、`title`、`score`、`confidence`/`confidence_label`、`evidence_level` 与 `evidence_level_tag`（`【官方资料】`/`【本机证据】`/`【技术推断】`）。来源标签与判断把握程度分别说明。
- `evidence[]`、`advice_tier` 与 `advice_tier_label`、`actions[]`（候选处理方向文案）、`primary_category`。
- `is_fallback_assumption` 为兼容保留，新候选一律为 `false`。仅凭缓存非空、体积大或后台进程存在，不生成独立候选。

#### 2.4 `crash_classification`
- `dimensions`：固定 **6** 键字典：`gpu_crash`、`cache_corruption`、`resource_exhaustion`、`init_failure`、`scene_or_version_issue`、`system_policy`（M4 新增第六维，涵盖 TDR/页面文件/双显卡/`Engine.ini` 覆盖/WHEA 旁证）。每维含 `label`、`score`、`level`、`level_label`、`matched_signals[]`、`signature_rule_ids[]`、`corroborated_signal_count`。
- `dimension_order`、`leading_dimension`（不足阈值 `40` 时为 `null`）、`leading_dimension_label`、`classification_status`（`classified` 或 `insufficient_evidence`）、`threshold_score`（`40`）。
- `basis_note`：无典型签名时含 `static_env_only` 标记与静态/实证区分说明。`Kernel-Power 41` 单独出现不单独定因。

#### 2.5 `crash_evidence`
- `evidence_available`、`corroborated_signature_count`、`window_minutes`、`sources_summary`（含 `_XYP_` 观测 `obfuscated_log_observed`/`obfuscated_line_ratio`）。
- `signatures[]`：`{rule_id, category, title, evidence_level, weight, source_link_key, total_count, first_seen_utc, last_seen_utc, source_types[], source_labels[], sources_detail[], excerpts[], corroborated, source_link_url}`。
- `adapter_runtime_info`（UE `LogD3D12RHI` 真实显存/驱动/构建日期）、`memory_budget`（`local_used_mb`/`local_budget_mb` 等）与 `vram_over_subscription`。
- `driver_comparison` / `driver_changed_since_log`：`{driver_changed_since_log, comparison_basis, log_driver_version, log_driver_tail, current_wmi_driver_version, current_driver_tail, note}`，核对同一显卡的厂商编号及已核实的编号映射，tail 字段仅为兼容旧版保留；`true` 表示日志生成之后驱动版本已变化，不等于新驱动导致旧崩溃。
- `crash_context_insights.rhi_summary.multi_driver_recurrence`：跨多个不同显卡驱动版本仍复现的标记（为 `true` 时候选动作不再生成驱动重装项）。
- `timeline[]`、`clusters[]`、`official_issue_matches[]`（`fixed_in_version_notes` 与 `acknowledged_in_statement`，后者 `fixed_in_version` 恒 `null`，报告显示“无（原文未标修复版本）”）、`symptom_hints_matched[]`、`dumps_metadata`、`privacy_and_time_notes[]`。
- `dumps_metadata` 统计转储文件的数量、大小与时间。`dumps_metadata.structure` 单列有界结构解析的状态、结果及拒绝原因，不含转储内存和线程上下文。

#### 2.6 `guide_cards[]`
引导卡结构 `{card_id, title, category, emphasized, relevance, priority, tier, tier_label, evidence_level, evidence_level_tag, summary, steps[], links[], safety_note, triggered_by[]}`：
- `links[]` 为 `{label, url}`（`ms-settings:` 项另带 `scheme_type: "ms-settings"`），在 HTML/Markdown 中均以反引号纯文本展示，不生成可点击外链、不调用任何打开命令。
- 官方 `https://` URL 在脱敏器中受保护，路径中的 GUID/UUID 不会被误替换为 `<GUID>`。

#### 2.7 `official_known_issues` 与 `assets/official_links.json`
- `official_known_issues.json` 顶层为 `{schema_version, items[]}`，诊断顶层 `official_known_issues` 为该 `items` 数组。元素 `{issue_id, game_version, title, status, fixed_in_version, match_keywords[], match_tags[], source_link_key, notes}`；`status` 仅 `fixed_in_version_notes`（`fixed_in_version` 必填）或 `acknowledged_in_statement`（`fixed_in_version` 必为 `null`）。
- `assets/official_links.json` 含 `https://` 入口和 `ms-settings:` 文本 URI（`ms_graphics_settings_uri`、`ms_display_settings_uri`、`ms_about_settings_uri`）。含新增 `game_tier_spec_3_0`、`game_tier_spec_2_5`、`game_1_5_optimization`、`game_1_0_faq`、`game_customer_service_official`；`game_config_announcement` 指向 `news/67`，标签注明为 **1.0 初设历史基线**。

#### 2.8 `quality_budget`（`scripts/parse_quality_budget.py`）
| 字段 | 说明 |
|---|---|
| `status` | `ok` / `insufficient`（综合可读状态） |
| `vram_mb` / `vram_source` | 故障诊断优先取 UE 日志 `LogD3D12RHI` 的独立显存。独立画质可用玩家提供的容量或注明来源的型号估值。不采用 WMI 32 位截断的 `AdapterRAM` |
| `peak_used_mb` / `budget_mb` / `over_budget_ratio` / `budget_basis` | 崩溃窗口 `Local Used / Local Budget`；无预算行时 `over_budget_ratio=null`、`budget_basis="insufficient"` 并注明“不以外推替代实测” |
| `official_tier` / `official_tier_label` | **官方基准建议档位 key 与标签**（`balanced/平衡档`、`refined/精致档`、`ultra/极致档`；完全无硬件参考依据时可为 `null` 并说明原因） |
| `recommended_tier` / `recommended_tier_label` | 向后兼容字段，取值**恒与 `official_tier` / `official_tier_label` 一致**（绝不再输出 `"recommended"` key 或“推荐档”标签） |
| `gpu_tier_match` | 核对 `basis` 和 `evidence_level` 区分官方列名型号与技术外推。仅凭 `tier_basis=official_gpu_match` 不能断定该型号已列入公告 |
| `tier_basis` | `official_gpu_match`（显卡对照官方门槛）/ `settings_reference`（按可读子项参考）/ `vram_reference`（显存粗估参考）/ `unresolved`（证据不足） |
| `confirmation_label` | `官方配置对照结论` 或 `参考对照（需结合现场复核）` |
| `tier_source` | 档位依据来源 `{title, url, published_at, applicable_version, retrieved_at, origin, evidence_level}`，直接取自 `official_verification.tier_source`（联网核验时为 `origin="web_snapshot"`，否则 `"builtin_baseline"`） |
| `reason` | 中文说明：为何得出该官方基准档位、显卡依据与来源 URL |
| `current_tier` / `current_tier_label` / `current_levels` / `current_tier_distance` | 由白名单 `sg.*` 子项推得的当前参考（≥3 个可读子项才给 `current_tier`） |
| `current_reading` | `{available, summary, detail, check_steps[], preset_hint}`：当前游戏内设置读数说明；可读子项足够时给具体档位与子项一致性描述，否则（含 `_XYP_` 私有编码）给具体原因与游戏内核对步骤，绝不出现“当前档位未确认” |
| `tier_gaps[]` | 内存或系统低于对应档位门槛的如实差异说明（**不因此下调 `official_tier`**） |
| `suggested_downgrade[]` | `{key, label, from, to}` 4 键候选子项对照（`from`/`to` 为等级标签如 `极致`/`高`），仅在有可读当前子项时生成，不改写官方基准档位 |
| `candidate_stability_options[]` | 复核后与本次 `graphics_trial` 及画质 U 项相符的单项对照。每项含 `status="待验证假设"`、`verify`、`rollback` 等 |
| `expected_peak_mb` | 保留兼容键，值为 `null`。不预测画质调整后的峰值显存 |
| `recommended_anchor` / `recommended_settings` / `recommended_advisory` / `low_end_advice` | 参考锚点与低端边界建议字段（`low_end_advice` 门槛保持严苛门控） |
| `evidence_level` / `notes` | 证据分级说明与备注（显存粗估标 `技术推断`） |

#### 2.9 `device_card`（`scripts/report_device_card.py`）
- 顶层 `{available, summary_line, device_rows[], spec_rows[], verdict_level, verdict, tier{}, optional_advice, tier_map_note, note}`。
- `spec_rows[]` 固定 5 行（`item` 依次为 `显卡`、`内存`、`操作系统`、`预留空间`、`独显模式`），每行 `verdict` 仅取 `满足 / 部分满足 / 参考 / 未获取`（Windows 11 23H2 Build 22631 对精致/极致档的 Win11 24H2 要求判 `部分满足` 并写明差异；16GB 标称实测约 15.6GB 在容差内判 `满足`）。
- `card.verdict` 为中性门槛对照事实表述，**不含“问题更可能来自软件侧”预设归因**。
- `tier` 字段：`official_tier`、`official_tier_label`、`recommended`（=`official_tier`）、`recommended_label`（=`official_tier_label`）、`confirmation_label`、`current`、`current_label`（取 `current_reading.summary`）、`current_reading`、`anchor`、`reason`、`basis`、`source`（档位来源引用 dict）、`adjustments`、`stability_candidates`（待验证候选）、`tier_gaps`、`advisory`、`expected_peak_mb`、`over_budget_ratio`、`status`、`notes`、`evidence_level`。
- `optional_advice` 默认 `null`，仅在「显存 <6144MB + 实测超预算 + GPU/资源类实证签名计数 ≥2」同时成立时生成，且带固定前后缀，只出现在报告最末「可选建议（非必须）」。
- 文案禁区由 `assets/wording_rules.json` 约束，回复和报告均须复核。

#### 2.10 `triage`
- `branch`：`launch_fail` / `update_fail` / `crash_in_play` / `crash_rt` / `crash_scene` / `crash_on_exit` / `gpu_timeout` / `app_hang` / `loading_stall` / `performance` / `unknown`；`branch_source`：`explicit` / `hint` / `answer` / `default`。
- `planned_probes[]` 为计划执行的探针名列表，`skipped_probes[]` 每项为 `{probe, reason}`。
- `hypotheses[]`：`{id, label, score, confidence, confidence_label, rank, prior, cost, evidence_keys[], matched_evidence[], evidence_deferred[], basis_note, status: "pending_verification", status_label: "待验证假设", verification: string[]}`。只列有相应证据的待验证假设，无匹配时为空数组。`verification` 给出核对方法，供执行 Agent 复核。
- `questions[]` 最多提供两个候选问题，格式为 `{key, text, options[{value, label}]}`。同次命令通过 `--answer 键=值` 最多传入 4 组回答。
- `evidence_flags{}` 与 `actions_planned[]` 驱动候选参考动作筛选；`--no-triage` 时不存在 `triage` 键。

#### 2.11 `actions` / `restart_gate`
- `actions`：`{schema_version: "m4.actions.v1", generated_for, execution_owner: "executing_agent_decides", positioning: "candidate_reference_only", skill_never_executes: true, auto_restart_allowed: false, count, restart_required_actions[], items[], note?}`。
- `items[]`：`{id, kind, title, why, risk, requires_admin, restart_required, auto_restart(false), dry_run, argv, gui{url,uri,steps[],app_hint}, manual_reason, verify[], rollback[], evidence_links[], notes[], candidate_only: true, status: "pending_verification", positioning: "candidate_reference_only", user_confirmation_required: true}`。
- 当无证据支持任何预设候选时，`items` 为空数组 `[]`（`count=0`），附 `note` 说明不强行塞入默认动作。
- `driver_install`：`gui.url` 指向物理独显厂商官方支持页，steps 为交互安装/回退对照参考，不含静默安装参数；`multi_driver_recurrence=true` 时不生成该项。
- `restart_gate`：`restart_required` 为真时在 `pending_reboot_payload` 给出参考记录内容（`auto_restart: false`、`user_decision_required: true`），安装器退出码 `3010`/`1641` 同样触发；**任何情况下脚本都不自动重启，也不代写执行结果**。

#### 2.12 `official_verification`（`scripts/parse_official_snapshot.py` 生成）
| 字段 | 说明 |
|---|---|
| `mode` | `web_snapshot_verified` / `web_snapshot_partial` / `web_snapshot_offline` / `builtin_baseline`（触发条件详见 `references/official_verification.md` §4） |
| `verified` | 布尔值：仅 `web_snapshot_verified` 为 `true` |
| `status_label` | 面向报告读者的一句话核验结论（不含歧义“未确认当前档位”） |
| `checked_at` | 脚本生成该块的 UTC ISO 时间 |
| `retrieved_at` | 快照顶层检索时间（`builtin_baseline` 或非法时间为 `null`，绝不伪造） |
| `offline_reason` | 离线原因（`offline` 快照或补充说明时非空） |
| `uncertainty_reasons` | 不确定原因数组（合并脚本独立复核发现的问题与执行 Agent 声明的不确定点） |
| `sources` | 归一化来源列表，每项 `{category, category_label, title, url, published_at, retrieved_at, applicable_version, content_access, evidence_level, notes}`。仅保留来自允许的官方域名的 HTTPS 资料，区分全文与摘要。分类为 `tier_spec`/`known_issue`/`announcement`/`customer_service` |
| `effective_tiers` | 本次生效的官方三档门槛数组（每项 `{key, label, official_config_name, cpu, gpu, ram_gb, os, os_min, source_url}`） |
| `tier_source` | 档位结论来源 `{title, url, published_at, applicable_version, retrieved_at, origin, evidence_level}`（`origin` 为 `"web_snapshot"` 或 `"builtin_baseline"`） |
| `online_known_issues` | 通过版本化状态纪律复核的在线已知问题（剔除原因写入 `notes`） |
| `customer_service_notes` | 客服口径列表 `{summary, channel, retrieved_at, source_url, applicability_note}`，固定标注客服沟通非正式公告条文 |
| `user_confirmation_steps` | 本地预设的核对步骤（始终非空），不采用外部快照提供的步骤 |
| `notes` | 复核过程备注（剔除原因、部分核验说明、未覆盖资料类别提醒等） |

#### 2.13 `support_bundle`（`scripts/report_support_bundle.py`）
- `{available, ticket_title, ticket_body, attachments[{label, path_hint, redaction_applied, why, size_budget_mb}], packaging_owner: "agent_draft_user_confirm", skill_performs_no_write: true, packaging_steps[], privacy_notes[]}`。
- 标题/正文/打包步骤均为**候选草稿**，须用户核对真实症状并决定是否提交；脚本绝不打包、不写入临时目录、不上传。

### 3. 诊断 CLI 参数与退出码
- 参数：`--official-snapshot`（执行 Agent 联网核验快照 JSON 路径，`.json`、1 B~512 KB、非链接普通文件、非反作弊受保护段；JSON 顶层须为 dict 且 `schema_version="official_snapshot.v1"`）、`--game-path`、`--output`（HTML 用 `.html`，Markdown 和兼容 JSON 导出用 `.md`。文件内容取决于格式。读取 JSON 优先使用 stdout，覆盖已存在文件需 `--force`）、`--format`（`markdown` 默认 / `json` / `html`）、`--lang`（`zh-CN` / `en`）、`--deep` / `--deep-seconds`、`--no-redact`（仅 JSON 且禁与 `--output` 同用）、`--crash-days`、`--incident-at`（含时区的 ISO 时间） 、`--log-path`、`--symptom-hint`、`--symptom`、`--answer`、`--no-triage`、`--emit-actions`。
- **快照文件校验在探针执行前完成**（`run_diagnosis.py` 在启动任何 PowerShell/磁盘扫描探针前调用 `validate_official_snapshot_path` 与 `load_official_snapshot`）：路径非法、非 `.json`、超限、0 字节、非法 JSON、顶层非对象或 `schema_version` 不符，均直接退出码 `2`、stdout 为空、stderr 输出 `参数校验失败：...`。
- 注意区分两层校验：
  - **结构性/路径/Schema 硬错误**（如 JSON 语法坏、`schema_version` 不对）→ 退出码 `2`。
  - **内容核验瑕疵**（如域名非官方、仅搜索摘要、缺日期/检索时间/适用版本、三档不全、`verification_status` 非法值）→ **不退出**，降级为 `web_snapshot_partial` 并在 `uncertainty_reasons` 列明原因。

| 退出码 | 含义 | stdout | stderr |
|---:|---|---|---|
| `0` | 成功生成报告（含探针降级与快照降级核验） | 完整 Markdown / JSON / HTML（若指定 `--output` 同时写出） | 简短提示 |
| `2` | 参数、路径安全或快照文件结构校验失败（导出路径需用已发现的游戏目录复核） | 空 | `参数校验失败：...` |
| `3` | 未预期的致命内部错误或文件写入异常 | 空（不输出半截内容） | 经脱敏的错误摘要 |

### 0.11.0 场景、网络读数、画质方案与复测

| 字段或入口 | 契约 |
|---|---|
| `triage.interactions[]` / `denied_interactions[]` | 仅含 [场景规则](../scripts/scene_guidance.py) 中的标准交互标识，原始地点和提示不写入。版本资料需核对版本、症状及指定的场景和触发条件。待确认的交互用 `pending_trigger=true` 标注 |
| `knowledge.versions[].status` | `fixed_in_version_notes` 为该版列出的修复，`guidance` 为功能说明，`maintenance` 为同区服的计划时段。旧关键词参考单列，同一问题去重。见 [官方事实](official_facts.md) |
| `metrics.game_ping_ms` | 含 `peak_s` 和 `last_s`。有效间隔不超过 5 秒时可含 `step_count`、`mean_step_ms` 和 `max_step_ms`，差值取绝对值 |
| `metrics.packet_loss_pct` | 只来自玩家提供的 0–100 百分数。含 `peak_s`、`last_s`、`positive_samples`、`span_count` 和最多 6 组 `positive_spans_s`。计时从记录起点算起。缺少读数不填 0 |
| `analysis.scope.game_timing` | 有足够配对样本且延迟来源同一时刻有丢包读数时，可附 `loss_count` 和 `loss_max_pct`。窗口和匹配规则见 [性能诊断](performance.md)。`analysis.scope.network_readings` 为按记录分列的核对说明 |
| `diagnosis_summary.v3.performance` | 增加可选 `packet_loss_pct`（读数均值）、`ping_step_ms`（相邻平均绝对差）。保留 v1、v2 及缺少这些字段的 v3 读取能力 |
| `scripts/quality_profiles.py` | `quality_profile.v1` 只含 `schema/name/saved_at/goal/scenario/resolution/target_fps/hardware/settings/ray_tracing`。对比返回 `quality_comparison.v1`，`mode=quality_comparison`，`comparison.versions` 含 `kind=profiles`、`names`、`rows`、`summary` 和 `limitations`。无授权清单。见 [本机方案](quality_profiles.md) |
| `retest_from_summary` | 用指定旧摘要及实际 `test` 生成 `m2.v1`、`mode=feedback`。不读取硬件和日志，不继承权限。反馈文字不能直接作为 JSON、命令或确认执行 |

### 0.10.0 玩家报错与单项修复

| 入口或字段 | 约束 |
|---|---|
| `--error-code`、`--frequency`、`--tried` | 每个码单独传入，最多 3 个不同的已知标签。频率为 `once/sometimes/often/always`，已尝试项目可重复指定。仅限已脱敏分诊。见 [报错录入](player_guidance.md) |
| `observations.case` | `source` 为 `screenshot` 或 `text`，有 `codes[]` 时必填。可选 `frequency`、`region` 和 `tried[]`。枚举见 `scripts/error_guidance.py`，不含图片、原文和命令。只用于解释与去除重复建议 |
| `knowledge.case_outcomes[]` | 点选个人摘要时才有，每条仅含 `change`、`samples`、`runs`、`minutes`、`recurred` 和 `no_recurrence`。过滤和去重规则见 [个人记录](network_and_cases.md) |
| `mode=windows_repair` | 由本轮 `m2.v1` 或独立 `repair_request.v1` 生成。`repair_plan.v3` 的 `purpose=windows_repair` 仅有一个单独确认的 `A1`，`kind=repair`。增加 `target_summary`、`binding`、`individual`、`requires_admin`、`may_connect`、`undo`、`change`。预览只包含脱敏目标，不能从文件恢复授权 |
| `repair_outcome` | 仅结果版含 `action`、`state`、`retest=not_tested`、`recovery_available`。动作项 `repair_state` 与 `state` 相同。`verified`、`restored`、`reboot_pending`、`blocked`、`cancelled`、`failed`、`unverified` 有独立含义。`succeeded` 仅表示流程操作成功，待重启仍需确认生效 |
| `diagnosis_summary.v3` | 仅真实诊断及其修复结果可转摘要。每轮 `repair` 为空对象或仅含 `action`、`state`、`undo`。不携带恢复编号、路径、原值、授权或安装包信息。复测结果要单独记录 |
| `nikki.recovery.v1` | 为可恢复动作在本机专用目录保存，包含本机目标及原值。严禁当作可分享摘要、命令或授权。详见 [单项修复](windows_repairs.md) |

### 0.9.0 交互与对照

| 字段或入口 | 读取规则 |
|---|---|
| `scripts/check_environment.ps1` | 默认返回 `mode`、`powershell`、`cim_ok`、`python_ok`、`issues`、`choices`、`version`、`executable`。路径仅限本机调用，`-Player` 输出无路径的说明 |
| `input.choose_incident` | `--choose-incident` 按时间列出 `analysis.incident_choices[]`，每项含 `number`、`at`、`local_time`、`label`。待选时 `status=pending_incident`，无操作项。原快照通过 `prepare_delivery(..., incident_choice=n)` 选择，0 表示未匹配 |
| `system.portable` | 非便携设备为空。供电 `supply` 取 `ac`、`battery`、`limited`、`unknown`，节能 `saving` 为布尔值或空。仅作检查时的状态，解读见 `analysis.scope.laptop` |
| `analysis.scope.game_timing` | 对照 `game_ping_ms` 与帧率。含 `pattern`（`network`、`performance`、`both`、`stable`、`insufficient`）、`count`、`used`、`offset`、`cross_file`、`displayed`、`points`（秒、毫秒、FPS）。[对齐和读数条件](performance.md) |
| `comparison.versions` | 选两份摘要时返回独立的 `summary_comparison.v1`，`mode=summary_comparison`，无采集和操作。常规复测版本不同时也可出现此表，含 `changed`、`summary`、`rows`、`comparable`、`limitations` |
| `diagnosis_summary.v2` | `performance` 可含 `game_ping_ms` 和 `vram_mb` 的均值。兼容旧字段。求助文本由本轮白名单另行生成，见[玩家指引](player_guidance.md) |

`--compare-summaries OLD NEW` 只接受按先后顺序选定的两份脱敏 JSON，允许指定语言、格式和新文件输出。不会覆盖已有文件、自动保存、扫描或沿用授权。

### 0.8.0 附加诊断字段

| 字段 | 读取规则 |
|---|---|
| `network` | 仅网络分支。`region` 为 `cn`、`global` 或空。`near` 为同期 `wifi`、`dns_cn` 或 `dns_global` 计数，另见 `events_available`、`incomplete`。仅单项获批后产生 `check`，含 `region`、`dns`、`tcp`、`elapsed_ms`，无 IP、网络名称或原文 |
| `stability_history` | `whea.corrected` 和 `whea.severe` 为所读事件中的计数。`memory` 为 90 天内最近一次 Windows 内存诊断摘要，跟本轮 `observations.stability` 分开 |
| `knowledge` | 分诊开启的故障报告按需显示 `drivers`、`versions`、`personal`、`refresh`。来源、时间与适用条件见[版本与个人记录](network_and_cases.md)。系统异常时隐藏。历史导出及客服草稿不包含导入的个人记录 |
| `monitoring` | 新增 `lhm`、`ohm` 和 `lhm_csv` 来源，`metrics.gpu_busy_ms` 为 PresentMon 指标。多份记录存在绝对时间时，`analysis.scope.trace_overlap_s` 为共同覆盖区间秒数，各来源保持独立 |

`--case-summary` 每次最多选择 8 份不同的脱敏摘要。`--region` 只用于网络三分支。`--stability` 只填玩家已确认的枚举值。`--monitor-source windows|lhm|ohm` 与 `--monitor-seconds` 同用，CLI 主动指定即开始读取，宿主代操作需另获批准。主动网络检查没有诊断 CLI 开关。主接口和双重确认示例见[动作契约](m4_actions.md)。

## 二、缓存清理命令 `scripts/clean_cache.py`（M1 独立 CLI）

清理与诊断**物理分离**：`clean_cache.py` 有独立子命令 `plan`、`apply`、`verify`、`rollback`，输出 `schema_version: "m1.clean.v1"`、`skill_version: "0.11.0"`。

### 1. 子命令与参数契约
- `plan` 与 `apply` 可使用 `--targets` 精确选择允许的目录编号，不能同时使用 `--groups`。恢复范围来自清单，不接受上述参数。
- `verify` 只接受 `--manifest` 和可选 `--format markdown|json`。只读，不发令牌，不导出，不查询游戏进程。返回 `status=verified|unavailable`、`total_files`、`would_restore`、`already_ok`、`conflict_count`、`unavailable_count`、`per_target`。结构无效退出 2，有不可用项退出 4。已有冲突文件保留，完整性通过不代表可以覆盖它。
- `plan`：`--groups`（`DirectX,NVIDIA,AMD,Intel` 逗号子集，默认全部）。`plan`、`apply`、`rollback` 均支持 `--format`（默认 `markdown` 或 `json`），可用 `--output` 导出脱敏 Markdown、`--force` 确认覆盖。仅本机调试 JSON 且不导出才可用 `--no-redact`。预览只读扫描，输出 `CLEAN-` 确认令牌。
- `apply`：必填 `--backup-dir`（已存在的普通非链接安全父目录）与 `--confirm-token`（匹配实时重算的 `CLEAN-` 令牌）。另支持 `--groups`、`--format`、`--output`、`--force`。
- `rollback`：必填 `--manifest`。**不传 `--confirm-token` 时为只读预览**（输出 `restore_token`，`RESTORE-...`）；带匹配 `--confirm-token` 时执行纯增量恢复。

### 2. 清理与回滚 JSON 关键字段
`plan`、`apply`、`rollback` 的 JSON 结果都包含 `schema_version`、`skill_version`、`action`、`generated_at_utc`、`game_process_check`、`exit_code` 和 `redaction`。其余字段按阶段读取。

| 阶段 | 可用字段与含义 |
|---|---|
| `plan` | `dry_run=true`、`write_performed=false`。包含 `local_appdata`、`groups`、`targets[]`、`total_files`、`total_bytes`、`required_backup_space_bytes`、`scan_degraded` 和 `confirm_token`。默认对本机路径脱敏 |
| `apply` 早期结束 | `status=noop` 表示当前无文件可清，`clean_result=null`。`status=backup_failed` 时检查 `error` 和 `backup_created`，未进入删除阶段 |
| `apply` 备份通过后 | `backup_summary` 记录 `backed_up_files`、`backed_up_bytes` 和 `status=verified`。`clean_result` 记录实际删除、保留与回滚结果。状态可为 `ok`、`partial`、`process_recheck_failed`、`aborted_rolled_back` 或 `aborted_rollback_incomplete`。进程复查失败时保留备份和全部源文件，退出 4。已回滚时 `freed_bytes` 为 0，回滚不完整时为 null |
| `rollback` 预览 | `mode=preview`、`dry_run=true`、`write_performed=false`。查看 `restore_token`、`would_restore`、`already_ok`、`conflict_count`、`unavailable_count`、`can_execute` 和 `per_target[]`。预览不返回执行状态 `status` |
| `rollback` 执行 | `mode=execute`、`dry_run=false`，`status` 为 `ok` 或 `partial`。`restored_count` 大于 0 时 `write_performed=true`。`already_ok` 统计相同文件，`conflict_count` 统计保留的冲突，`failed_count` 统计失败项 |

`manifest.json` 是本机恢复清单，包含真实路径，勿随报告分享。其 `schema_version` 为 `m1.manifest.v1`，`status` 为 `verified`。清单含 `local_appdata`、`backup_root`、`groups`、`targets[]`、`total_files` 和 `total_bytes`。每个目标记录 `target_key`、`target_rel_posix`、`target_root`、`files[]`（`relpath`、`size_bytes`、`sha256`）和 `subdirs[]`。

### 3. 清理 CLI 退出码与流约定

| 退出码 | 含义 | stdout | stderr |
|---:|---|---|---|
| `0` | 预览成功、清理成功或 `noop`、恢复成功（保留冲突项） | 默认脱敏的 Markdown 或 JSON | 实际备份位置等本机提示，勿外发 |
| `2` | 参数、路径、空间、令牌、进程或清单校验失败。游戏运行状态仅阻止写入，不阻止只读预览 | 空 | 校验原因 |
| `3` | 未预期内部异常。删除中止时尝试回滚 | 视异常发生点而定 | 错误提示 |
| `4` | 备份失败未删源、删除中止并尝试回滚、保留已改动项或恢复不完整 | 以实际状态和计数为准 | 本机备份位置等提示 |

## 三、单位与脱敏口径
- 报告中的 `GB` 与 `free_gb` / `total_gb` / `min_recommended_free_gb` 统一按 `1 GB = 1024³` 字节（GiB）计算；MB 按 `1024²` 字节计算。
- 脱敏器使用占位符替换可识别的用户名、用户路径、计算机名、邮箱、账号标识、SID、GUID、IP、MAC 和设备实例序列，保留四段驱动版本号和官方 HTTPS 链接。分享前仍需检查摘录、相对路径和缓存确认令牌。

## 性能与监测记录

- `triage.branch=performance` 代表掉帧或卡顿。`triage.scenario` 独立记录场景。`triage.performance_pattern` 可为 `steady`、`spikes`、`later`、`first`、`unspecified`。不能从历史闪退签名推断本次帧率下降。
- 每个 `monitoring` 元素含 `source`、`start_utc`、`duration_s`（相对时钟末值）、`sample_count`、`skipped`、`warnings[]`、`metrics` 和 `frames`。有效记录附 `first_s`、`aligned_pairs`。来源可为 `windows`、`table`、`hwinfo`、`presentmon`、`gamepp`、`heybox`、`other`。Windows 还给出 `requested_s`。无可用计数器时返回零样本，不能将缺失读数补为零。
- `metrics` 按指标存 `count/min/max/avg`，样本充分时有 `delta`。`frames` 分列 `display/application/present/cpu/generated`，包含 `count/avg_fps/low_1/p95_ms/p99_ms/max_ms/long_count/long_limit_ms`。无法计算时指标为 null。`points` 为最多 96 个 `[相对秒数, 数值]`，只用于绘图。统计按完整有效样本计算。
- 可对齐的导入记录另有 `window`，含 `at_utc`、`seconds`、`before`、`after`，后两者含对应时段的指标和显示帧统计。`analysis.scope.trace_offsets` 给出每份记录的故障标记相对秒数，无法匹配时为 null。`scene_check` 为场景提示，`performance_step` 为下一步方向。算法和单位见 `references/performance.md`。

## 独立咨询、缓存和跨次对比

| 入口 | 数据与边界 |
|---|---|
| `scripts.quality_advice.quality_delivery` | `quality.v1`，`mode=quality`。`input` 含目标、场景、分辨率、帧率、显存，`quality_advice` 含 `goal`、`settings` 和 `ray_tracing`。只有手动项。默认对话回复，按需导出 HTML |
| `scripts.report_decision.cache_delivery` | `cache_task.v1`，`mode=cache`。只生成清理、校验或恢复清单，不探测设备或访问缓存。实际预览、清理、校验与恢复使用 `m1.clean.v1` |
| `prepare_delivery` | `observations` 可含 `monitor`、`stability`、`software`、`case`。`monitor_samples` 接受同一来源 1–300 组带时区读数。`test` 转成规范化 `test_info`。`previous` 只接收脱敏摘要，用于对比和筛选新的建议 |
| `network_delivery` | 单独批准 `network_check` 后，按原区服执行一次官网检查。返回 `network.check`，含 `region`、`dns`、`tcp`、`elapsed_ms`。连接未成功时本项标为 `failed`，不重试 |
| `monitor_delivery` | 本轮唯一的 `monitor_check` 经批准并进入运行状态后才可调用，直接返回原编号的监测结果 |
| `retest_delivery` | `mode=feedback`，同一对话中只有新反馈时使用，传入上轮报告和实际 `test`，其中 `test_at` 须晚于上次诊断且不晚于当前时间，`outcome` 须为实际复测结果。不重新采集或继承上轮操作 |
| `result_delivery` | 同一方案原编号下的结果，清除之前的复测结论，可重新传入 `test` 和 `previous`。`comparison` 含 `summary`、`details[]`、`limitations[]`、`rounds[]` 和 `comparable` |
| `export_summary` / `load_summary` | `diagnosis_summary.v3` 使用 `diagnosed_at`、`incident_at`、`branch`、`device`、`signals`、`budget`、`monitor`、`performance`、`checks`、`test`、`system_stop`、`repair`。`history[]` 最多 9 个严格递增的更早轮次，不嵌套。合计保留首次和最近 9 轮。只接受已知枚举、数值及规范化时间和型号。无自由文本、路径、日志、凭据或授权。每份最多 32 KB，逐次选择保存，禁止覆盖 |

常用参数和示例见 `references/player_guidance.md`。只有当前对话新展示的 `repair_plan.v3` 清单可以接受独立的“执行 A1”“执行 A1、A3”或“执行全部 A 项”。按当前有效编号核对。缓存实际写入需另行核实目标和备份，再按 `confirmation_prompt` 确认。操作规则见 `references/m4_actions.md`。

## 诊断命令行参数

| 参数 | 说明与约束（校验失败退出码 `2`） |
|---|---|
| `--quality-goal` | `visuals` / `smooth` / `balanced` / `stable`。可配合 `--scenario` 指定画质场景。分辨率、目标帧率与独立显存容量可省略，禁止与故障排查参数混用 |
| `--summary-out` / `--compare-with` | 前者仅在本次明确要求保存时写入新 JSON，后者为重新诊断后对比指定摘要。复测参数见 `references/player_guidance.md` |
| `--feedback-for FILE` | 仅对比指定旧摘要和本次实际反馈。必填带时区的开始时间、分钟数、次数和已复测的结果。可附场景、版本、实际改动、是否同场景、语言、格式及全新输出文件。不得采集、导入其他记录、覆盖或取消脱敏 |
| `--scenario` / `--game-version` | 场景枚举与玩家确认的游戏版本。详见 `references/player_guidance.md` |
| `--test-at` / `--test-minutes` / `--test-runs` | 复测开始时间（含时区）、时长 1–10080 分钟、次数 1–500 |
| `--test-result` / `--changes` / `--same-scene` / `--different-scene` | 玩家反馈、逗号分隔的实际改动。最后两项互斥，不确定是否同场景时都不填 |
| `--resolution` / `--target-fps` / `--vram-mb` | 前两项用于性能诊断或独立画质咨询，显存参数仅用于独立咨询 |
| `--monitor-seconds [秒]` | 主动限时采样 2–600 秒，指定开关但无数值时为 120。与 `--deep` 互斥 |
| `--monitor-file` | 单次 1–3 份指定的 CSV 或 JSON，每份使用一次开关。监测需分诊和脱敏，不能用于独立咨询 |
| `--monitor-start` / `--monitor-offset` / `--monitor-gpu-index` | 分别用于相对时钟起点、本地时间 UTC 偏移、同名显卡列序号（从 1 开始）。仅搭配导入 |
| `--official-snapshot <路径>` | 传入上文快照，避开受保护目录 |
| `--game-path <目录>` | 可选已知安装根；须已存在、非链接、不含反作弊段 |
| `--format <格式>` / `--lang <语言>` | `markdown`（默认）/`json`/`html`；`zh-CN`（默认）或 `en`（日志原文不翻译） |
| `--symptom <分支>` / `--answer <键=值>` | 症状分支名；回答分诊问题（最多 4 组） |
| `--no-triage` / `--emit-actions` | 关闭自适应分诊，按固定流水线取证。仅需原始候选、重启说明与客服草稿时加 `--emit-actions`，两类方案默认提供 |
| `--deep` / `--deep-seconds <秒>` | 短时只读 CIM 性能采样（1–15 秒） |
| `--output <文件>` / `--force` | 另存脱敏报告。HTML 用 `.html`，Markdown 和兼容 JSON 报告用 `.md`。使用游戏、缓存、Windows 和反作弊目录之外的现有目录。`--force` 仅允许覆盖报告，摘要必须使用新文件 |
| `--incident-at <时间>` | 异常时间，ISO 8601 带时区。未提供时，闪退诊断定位可关联的最近游戏异常，性能诊断不借用旧闪退时刻 |
| `--crash-days <天数>` / `--log-path <目录>` | 事件窗口 1–90 天（默认 7）；可选额外只读日志目录 |
| `--symptom-hint <简述>` / `--no-redact` | 单行提示（1–200 字，原文不入报告）；`--no-redact` 默认禁用（仅限本机调试 JSON 且不落盘） |
