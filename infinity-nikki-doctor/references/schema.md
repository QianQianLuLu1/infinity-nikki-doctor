# Nikki Doctor · 暖暖诊所｜诊断、缓存与复测数据格式

0.7.0 保留 `m2.v1` 与 `m1.clean.v1`。对比文件升级为 `diagnosis_summary.v2`，读取 v1 时在内存中补上空历史和空性能指标。旧报告、历史摘要及快照均不能授权。

## 一、诊断命令 `run_diagnosis.py --format json`

使用 `python -B scripts/run_diagnosis.py --format json` 时，stdout 输出单个 UTF-8 JSON 对象（默认已脱敏）。未脱敏 JSON 仅限本机临时调试，必须显式传 `--format json --no-redact`（**不能与 `--output` 同用**）。`run_diagnosis.py` **永远只读诊断、脚本自身零联网、绝不调用 `clean_cache.py`**（因此 `mode` 恒为 `"M2_READ_ONLY"`）。

> 对话、报告与工单统一引用 `analysis` 及 `repair_plan`。旧字段 `top_reasons`、`triage.hypotheses`、`advice_summary`、`guide_cards` 与 `actions` 仅供专业模式追溯，不能视作执行队列。

### 1. 顶层字段
| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | string | 固定 `"m2.v1"`（保留历史字段，向后兼容） |
| `skill_version` | string | 固定 `"0.7.0"`（`schema_version` 仍为 `m2.v1` 以向后兼容） |
| `analysis` | object | 本次判断，字段见下文 |
| `repair_plan` | object | 默认提供两类清单，与是否传入 `--emit-actions` 无关 |
| `mode` | string | 固定 `"M2_READ_ONLY"` |
| `generated_at_utc` | string | ISO-8601 UTC 生成时间 |
| `redaction` | object | `{applied: bool, forced_on_markdown: true, policy: string}`；Markdown 与 HTML 始终强制脱敏 |
| `write_policy` | object | 记录默认零写、游戏目录是否修改（恒 `false`）、缓存是否清理（恒 `false`）、注册表/系统策略是否修改（恒 `false`）、是否请求 `--output`、`diagnostic_never_invokes_clean_cache: true` |
| `input` | object | `crash_days`、`incident_at`、`extra_log_path_supplied`、`symptom_hint_supplied`、`system_stop`、`deep_enabled`、`deep_seconds`、`lang` 和 `official_snapshot_supplied`。不写入症状原文，摘要导出意愿放在 `write_policy.summary_requested` |
| `monitoring[]` | array | 有监测请求时提供。按来源独立展示，文件名、原始行和截图不进入字段。系统异常时限时采样可跳过 |
| `performance_goal` | object | 可选 `resolution`（宽、高组成的数组）及 `target_fps`。未知项为 null |
| `reference_review` | object | `sources[]`、`topics[]`、`game_version`、`version_mismatch`、`baseline_review_due`。厂商资料与社区线索仅供复核，详见 `references/official_verification.md` |
| `test_info` / `comparison` / `prior_rounds` | object / object / array | 本轮复测、与上次对比及有序历史。均为可选项 |
| `game_discovery` | object | `{found, source, install_dir, x6game_dir, steam_libraries[], notes[]}`；脱敏后路径显示为 `<GAME_ROOT>` 或 `<STEAM_LIB_n>` |
| `system` | object | `{os_caption, os_version, os_build, os_architecture, total_ram_gb, free_ram_gb, pagefile}` |
| `gpu` | object | `{adapters[], physical_adapter_count, virtual_adapter_count, has_discrete_gpu, has_integrated_gpu, only_integrated, has_basic_display_only, user_gpu_preference}` |
| `storage` | object | `{install_dir, path_analysis, drive, file_system, total_gb, free_gb, free_bytes, min_recommended_free_gb, meets_60gb_recommendation, media_type, unit_note, reason}` |
| `processes` | object | 覆盖层进程与窗口标题关键字只读匹配计数（`window_title` 匹配后立即丢弃标题原文，只保留 `window_hit_count` 与 `matched_by`） |
| `shader_caches` | array | 通用着色器缓存只读清单（厂商目录 + 每个 Steam 库 `steamapps\shadercache` 各一项），**仅 LIST 不清理** |
| `game_layout` | object | 游戏目录结构元数据只读展示；`PSOVersion.ini` 仅元数据字段（文件系统元数据存在性/大小/修改时间，**从不读取其内容或改属性**） |
| `top_reasons` | array | Top-3 候选方向参考（通常 3 项，含 `is_fallback_assumption`），结构见 §2.3 |
| `advice_summary` | object | `{immediate[], needs_confirmation[], official[]}` 三档建议文案列表 |
| `crash_classification` | object | 六维崩溃维度参考分类结果，结构见 §2.4 |
| `crash_evidence` | object | M2 跨源只读崩溃证据关联汇总，结构见 §2.5 |
| `guide_cards` | array | 官方/技术引导步骤卡列表，见 §2.6 |
| `official_known_issues` | array | 来自 `assets/official_known_issues.json` 的内置版本化官方已知问题目录，见 §2.7；**最新是否有新增已知问题以 `official_verification` 联网核验结果为准** |
| `probes` | array | 探针审计记录 `{name, status, elapsed_ms, note}`，`status` 取值 `ok` / `partial` / `error` / `timeout` / `skipped`（分诊按分支跳过项记 `skipped` 并写理由） |
| `scope_notice` | object | `{covered, not_covered}` 明确当前已实现范围与未覆盖项（含脚本自身不联网、`_XYP_` 不解密、内核 ETW 未做、`.dmp` 仅结构解析、联网检索由执行 Agent 完成后经 `--official-snapshot` 传入等说明） |
| `runtime_libs` | object | `{vc_runtime: {x64, x86}, dotnet, dlls[], missing_critical[], note, ...}`：只读在位检测，不安装不下载 |
| `game_config` | object | `{available, read_only: true, psoversion, user_settings, user_engine_ini, warnings[], note, ...}`；详见下方 `.ini` 结构说明 |
| `deep_profile` | object | `{enabled, status, duration_sec, sample_count, counters[], findings[], note}`；CIM 计数器统计（无管理员、不加载内核驱动、不落盘 ETL） |
| `lang` / `i18n` | string / object | 报告语言 `zh-CN` 或 `en`；`i18n` 为 `{lang, supported[], catalog_keys, missing[], extra[], note}`（目录位于 `assets/i18n_zh-CN.json` 与 `assets/i18n_en.json`） |
| `cpu` | object | `{available, name, cores, logical, max_clock_mhz, status}`：CPU 只读摘要，不采集序列号 |
| `quality_budget` | object | 官方基准建议档位 + 实测显存预算对照，见 §2.8 |
| `device_card` | object | 报告第一屏「设备摘要 → 官方配置对照 → 官方基准建议档位」结构化数据，见 §2.9 |
| `official_verification` | object | **v0.4.1 核心新增**：官方资料联网核验结果与来源索引，见 §2.12（恒存在，未传快照时 `mode="builtin_baseline"`） |
| `system_policy` | object | `{available, checks[], findings[], finding_count, registry_read_only: true, note}`；`findings[].code` 含 TDR、页面文件、独显首选项、`engine_ini_overridden` 等，只读无写入 |
| `gpu_usage` | object | 单次后台 GPU 引擎占用采样聚合（无管理员、不持续轮询、不结束进程） |
| `triage` | object | （仅未加 `--no-triage` 时存在）`{branch, branch_label, branch_source, matched_keywords[], planned_probes[], skipped_probes[], hypotheses[], questions[], evidence_flags{}, actions_planned[], notes[], ...}`，见 §2.10 |
| `actions` | object | （仅加 `--emit-actions` 时存在）**候选参考动作信封**，见 §2.11 |
| `restart_gate` | object | （仅加 `--emit-actions` 时存在）`{restart_required, auto_restart_allowed: false, gate_message, action_ids[], exit_code_hint, pending_reboot_payload}`；`pending_reboot_payload` 是可供参考记录的 `pending_reboot.json` 内容模板（`auto_restart: false`、`user_decision_required: true`），脚本不自动写入该文件 |
| `support_bundle` | object | （加 `--emit-actions` 时由 `scripts/report_support_bundle.py` 生成）客服工单草稿与附件清单，见 §2.13 |

#### `game_config.user_settings` 白名单与诊断字段
- 每项公共字段：`{exists, path_label, status, values{}, size_bytes, mtime_utc, diagnostics{}, note?}`。`values` 只含白名单键（`user_settings` 为 17 键，含 `sg.ShadowQuality` 等 10 个 `sg.*` 子项与 `sg.PostProcessQuality`），白名单外内容不解析不回显。
- `status`：`ok` / `not_found` / `skipped_link` / `skipped_oversize` / `read_error` / **`private_encoded`**（文件以 `_XYP_` 私有编码开头，本机实测存在）。
- `diagnostics`：`{format, encoding, scanned_key_count, whitelist_matched_count, sg_matched_count, sg_keys_observed, read_note}`。`format` 为 `plain_ini` 或 `xyp_private_encoded`；`read_note` 始终给出透明中文说明（如 `_XYP_` 不逆向解密的原因与“游戏内 设置 → 图像”核对建议、0 命中时的实际编码与扫描键数说明）。

### 2. 关键嵌套结构

#### 本次判断与授权清单

- `analysis` 含 `cause`、`confidence`（high / medium / low）、`basis[]`、`factors[]`、`limitations[]`、`direction`、`incident_at`、`status`（likely / historical / insufficient / observed / reported）、`dimension`、`rule_ids[]` 和 `scope`。后两项限定能用于本次处理的实际报错、适配器和显存样本。`reported` 表示根据玩家反馈暂未复现，不能由此判定问题已修复。用户提供的时间存于 `input.incident_at`。
- `crash_evidence.incident_records[]` 保留各来源事件的时间与对应规则。专业模式全窗口分类和单次故障可能不同。直接签名优先于全局评分。
- `repair_plan.v2` 含 `purpose`（`diagnosis`、`cache_clean`、`cache_restore`、`quality`）、`plan_id`、`status`、`agent[]`、`manual[]`、`approval_prompt`、`approval_example`。条目包括 `code`、`id`、`title`、`kind`、`why`、`steps[]`、`impact`、`risk`、`verify[]`、`rollback[]`、`manual_reason`、`status`、`result`。无支持证据时可为空。A/U 编号仅在所示清单内有效。`context_id`、`state_id` 只能辅助校验本轮状态，不能从报告中恢复授权。旧版仅供查阅。真实改变缓存文件时在结果项标记 `files_changed=true`。
- 复核或结果版可附 `follow_up`（`summary`、`next_step`）。初始诊断的 `write_policy` 始终描述采集阶段。执行进度由当前对话管理，仅把实际结论写到相应 A 编号下。不能从导入文件恢复授权。

#### 2.1 `pagefile` 与 `adapters[]`
- `pagefile.policy`：`"auto"` / `"manual"` / `"disabled"` / `"unknown"`；附分配与峰值 MB 字段。
- `adapters[]`：`name`、`vendor`（`NVIDIA`/`AMD`/`Intel`/`unknown`）、`gpu_kind`（`discrete`/`integrated`/`basic_display`/`virtual_remote`/`unknown`）、`pnp_device_id`（序列段脱敏 `<ID>`）、`driver_version`（4 段版本原样保留不误脱敏）、`driver_date`（WMI 日期，非安装日期保证）、`driver_version`/`wmi_adapter_ram_bytes`（附 32 位截断说明）。

#### 2.2 `shader_caches[]`
- `vendor_group`（`DirectX`/`NVIDIA`/`AMD`/`Intel`/`Steam`）、脱敏 `path`、`exists`、`file_count`、`total_bytes`/`total_mb`/`total_gb`、`latest_mtime_utc`、`status`、`skipped_links`、`skipped_protected`、`errors_count`、`truncated`、`elapsed_ms`。

#### 2.3 `top_reasons[]`
- `rank`（1..3）、`rule_id`、`title`、`score`、`confidence`/`confidence_label`、`evidence_level` 与 `evidence_level_tag`（`【官方确认】`/`【社区高频】`/`【技术推断】`）。
- `evidence[]`、`advice_tier` 与 `advice_tier_label`、`actions[]`（候选处理方向文案）、`primary_category`。
- `is_fallback_assumption`：布尔值，`true` 表示纯泛化兜底假设（非实证定因），报告中显著提示“候选参考/待验证”。

#### 2.4 `crash_classification`
- `dimensions`：固定 **6** 键字典：`gpu_crash`、`cache_corruption`、`resource_exhaustion`、`init_failure`、`scene_or_version_issue`、`system_policy`（M4 新增第六维，涵盖 TDR/页面文件/双显卡/`Engine.ini` 覆盖/WHEA 旁证）。每维含 `label`、`score`、`level`、`level_label`、`matched_signals[]`、`signature_rule_ids[]`、`corroborated_signal_count`。
- `dimension_order`、`leading_dimension`（不足阈值 `40` 时为 `null`）、`leading_dimension_label`、`classification_status`（`classified` 或 `insufficient_evidence`）、`threshold_score`（`40`）。
- `basis_note`：无典型签名时含 `static_env_only` 标记与静态/实证区分说明。`Kernel-Power 41` 单独出现不单独定因。

#### 2.5 `crash_evidence`
- `evidence_available`、`corroborated_signature_count`、`window_minutes`、`sources_summary`（含 `_XYP_` 观测 `obfuscated_log_observed`/`obfuscated_line_ratio`）。
- `signatures[]`：`{rule_id, category, title, evidence_level, weight, source_link_key, total_count, first_seen_utc, last_seen_utc, source_types[], source_labels[], sources_detail[], excerpts[], corroborated, source_link_url}`。
- `adapter_runtime_info`（UE `LogD3D12RHI` 真实显存/驱动/构建日期）、`memory_budget`（`local_used_mb`/`local_budget_mb` 等）与 `vram_over_subscription`。
- `driver_comparison` / `driver_changed_since_log`：`{driver_changed_since_log, comparison_basis, log_driver_version, log_driver_tail, current_wmi_driver_version, current_driver_tail, note}`，按末两段版本号比对；`true` 表示日志生成之后驱动版本已变化，不等于新驱动导致旧崩溃。
- `crash_context_insights.rhi_summary.multi_driver_recurrence`：跨多个不同显卡驱动版本仍复现的标记（为 `true` 时候选动作不再生成驱动重装项）。
- `timeline[]`、`clusters[]`、`official_issue_matches[]`（`fixed_in_version_notes` 与 `acknowledged_in_statement`，后者 `fixed_in_version` 恒 `null`，报告显示“无（原文未标修复版本）”）、`symptom_hints_matched[]`、`dumps_metadata`、`privacy_and_time_notes[]`。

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
| `gpu_tier_match` | 显卡与官方参考档匹配详情（命中型号、匹配方式、参考 GPU 字符串） |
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
- `branch`：`launch_fail` / `update_fail` / `crash_in_play` / `crash_rt` / `crash_scene` / `crash_on_exit` / `gpu_timeout` / `app_hang` / `loading_stall` / `unknown`；`branch_source`：`explicit` / `hint` / `answer` / `default`。
- `planned_probes[]` 与 `skipped_probes[]`（`{probe, reason}`）：跳过项在报告中写明理由。
- `hypotheses[]`：`{id, label, score, confidence, confidence_label, rank, prior, cost, evidence_keys[], matched_evidence[], evidence_deferred[], basis_note, status: "pending_verification", status_label: "待验证假设", verification: string[]}`。全部为待验证候选排序，`verification` 给出可操作的验证/证伪建议，供执行 Agent 复核、调整或否定。
- `questions[]`：`{key, text, options[{value, label}]}`；`--answer 键=值` 回填（最多 4 组）。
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
| `user_confirmation_steps` | 需用户协助确认的步骤（始终非空） |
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

## 二、缓存清理命令 `scripts/clean_cache.py`（M1 独立 CLI）

清理与诊断**物理分离**：`clean_cache.py` 有独立子命令 `plan`、`apply`、`rollback`，输出 `schema_version: "m1.clean.v1"`、`skill_version: "0.7.0"`。

### 1. 子命令与参数契约
- `plan`：`--groups`（`DirectX,NVIDIA,AMD,Intel` 逗号子集，默认全部）。三个子命令均支持 `--format`（默认 `markdown` 或 `json`），可用 `--output` 导出脱敏 Markdown、`--force` 确认覆盖。仅本机调试 JSON 且不导出才可用 `--no-redact`。预览只读扫描，输出 `CLEAN-` 确认令牌。
- `apply`：必填 `--backup-dir`（已存在的普通非链接安全父目录）与 `--confirm-token`（匹配实时重算的 `CLEAN-` 令牌）。另支持 `--groups`、`--format`、`--output`、`--force`。
- `rollback`：必填 `--manifest`。**不传 `--confirm-token` 时为只读预览**（输出 `restore_token`，`RESTORE-...`）；带匹配 `--confirm-token` 时执行纯增量恢复。

### 2. 清理与回滚 JSON 关键字段
- 通用字段：`schema_version, skill_version, action, generated_at_utc, local_appdata`（stdout 中替换为 `%LOCALAPPDATA%`）, `groups`。
- `apply` 结果：`status`（`ok` / `noop` / `partial` / `backup_failed` / `aborted_rolled_back` / `aborted_rollback_incomplete` 等）、`backup_result`、`clean_result`。**stdout 与导出 Markdown 绝不包含真实 `backup_root` 或 `manifest.json` 路径**（真实路径只在本机 stderr 提示中给出）。
- `manifest.json`（`schema_version: "m1.manifest.v1"`，`status: "verified"`）：含 `local_appdata`、`groups`、`targets[]`（`target_key`、`target_rel_posix`、`target_root`、`files[]`（`relpath, size_bytes, sha256`）、`subdirs[]`）与 `total_files, total_bytes`。
- `rollback` 结果：`status`（`preview` / `ok` / `partial`）、`preview`、`restored_count`、`already_ok_count`、`conflict_count`（不覆盖冲突文件）、`failed_count`。

### 3. 清理 CLI 退出码与流约定

| 退出码 | 含义 | stdout | stderr |
|---:|---|---|---|
| `0` | `plan` 成功；`apply` 完整成功或 `noop`；`rollback` 预览成功或执行成功 | 脱敏 Markdown 或 JSON | 本机终端提示（含真实备份/manifest 本地路径提示，勿外发） |
| `2` | 参数、令牌不匹配、备份目录越界、空间不足、游戏运行中、进程预检 fail-closed、manifest 防篡改校验失败 | 空（零写入） | 中文原因与处理指引 |
| `3` | 未预期内部异常（删除中非预期异常会先自动回滚） | 视异常发生点 | 脱敏错误摘要 |
| `4` | 执行期安全中止/未完成：备份或哈希校验失败未删源、删除中止已回滚、保留备份后被改动项、回滚有失败项 >0 | 已生成的脱敏审计结果（若有） | 中止原因与本机备份位置提示 |

## 三、单位与脱敏口径
- 报告中的 `GB` 与 `free_gb` / `total_gb` / `min_recommended_free_gb` 统一按 `1 GB = 1024³` 字节（GiB）计算；MB 按 `1024²` 字节计算。
- 脱敏器保护：用户名、`C:\Users\<name>` 非 ASCII 段、计算机名、邮箱、32 位 hex ID、SteamID64、SID、正文独立 GUID、IP/MAC、PNP 实例序列替换为 `<...>` 占位；**4 段驱动版本号与 `https://` 官方 URL 完整保留**。验收报告不含本机真实用户名。

## 性能与监测记录

- `triage.branch=performance` 代表掉帧或卡顿。`triage.scenario` 独立记录场景。`triage.performance_pattern` 可为 `steady`、`spikes`、`later`、`first`、`unspecified`。不能从历史闪退签名推断本次帧率下降。
- 每个 `monitoring` 元素含 `source`、`start_utc`、`duration_s`（相对时钟末值）、`sample_count`、`skipped`、`warnings[]`、`metrics` 和 `frames`。有效记录附 `first_s`、`aligned_pairs`。来源可为 `windows`、`table`、`hwinfo`、`presentmon`、`gamepp`、`heybox`、`other`。Windows 还给出 `requested_s`。无可用计数器时返回零样本，不能将缺失读数补为零。
- `metrics` 按指标存 `count/min/max/avg`，样本充分时有 `delta`。`frames` 分列 `display/application/present/cpu/generated`，包含 `count/avg_fps/low_1/p95_ms/p99_ms/max_ms/long_count/long_limit_ms`。无法计算时指标为 null。`points` 为最多 96 个 `[相对秒数, 数值]`，只用于绘图。统计按完整有效样本计算。
- 可对齐的导入记录另有 `window`，含 `at_utc`、`seconds`、`before`、`after`，后两者含对应时段的指标和显示帧统计。`analysis.scope.trace_offsets` 给出每份记录的故障标记相对秒数，无法匹配时为 null。`scene_check` 为场景提示，`performance_step` 为下一步方向。算法和单位见 `references/performance.md`。

## 独立咨询、缓存和跨次对比

| 入口 | 数据与边界 |
|---|---|
| `scripts.quality_advice.quality_delivery` | `quality.v1`，`mode=quality`。`input` 含目标、分辨率、帧率、显存，`quality_advice` 含 `goal`、`settings` 和 `ray_tracing`。只有手动项。默认对话回复，按需导出 HTML |
| `scripts.report_decision.cache_delivery` | `cache_task.v1`，`mode=cache`。只生成清理或恢复清单，不探测设备或访问缓存。实际预览、清理与恢复使用 `m1.clean.v1` |
| `prepare_delivery` | `observations` 可含 `monitor`、`stability`、`software`。`monitor_samples` 接受同一来源 1–300 组带时区读数。`test` 转成规范化 `test_info`。`previous` 只接收脱敏摘要，用于对比和筛选新的建议 |
| `monitor_delivery` | 本轮唯一的 `monitor_check` 经批准并进入运行状态后才可调用，直接返回原编号的监测结果 |
| `retest_delivery` | `mode=feedback`，同一对话中只有新反馈时使用，传入上轮报告和实际 `test`，其中 `test_at` 须晚于上次诊断且不晚于当前时间，`outcome` 须为实际复测结果。不重新采集或继承上轮操作 |
| `result_delivery` | 同一方案原编号下的结果，清除之前的复测结论，可重新传入 `test` 和 `previous`。`comparison` 含 `summary`、`details[]`、`limitations[]`、`rounds[]` 和 `comparable` |
| `export_summary` / `load_summary` | `diagnosis_summary.v2` 使用 `diagnosed_at`、`incident_at`、`branch`、`device`、`signals`、`budget`、`monitor`、`performance`、`checks`、`test`、`system_stop`。`history[]` 最多 9 个严格递增的更早轮次，不嵌套。合计保留首次和最近 9 轮。只接受已知枚举、数值及规范化时间和型号。无自由文本、路径、日志、凭据或授权。每份最多 32 KB，逐次选择保存，禁止覆盖 |

常用参数和示例见 `references/player_guidance.md`。只有当前对话新展示的 v2 清单可以接受独立的“执行 A1”“执行 A1、A3”或“执行全部 A 项”。按当前有效编号核对。缓存实际写入需另行核实目标和备份，再按 `confirmation_prompt` 确认。操作规则见 `references/m4_actions.md`。

## 诊断命令行参数

| 参数 | 说明与约束（校验失败退出码 `2`） |
|---|---|
| `--quality-goal` | `visuals` / `smooth` / `balanced`。分辨率、目标帧率与独立显存容量可省略，禁止与故障排查参数混用 |
| `--summary-out` / `--compare-with` | 前者仅在本次明确要求保存时写入新 JSON，后者仅读指定摘要。复测参数见 `references/player_guidance.md` |
| `--scenario` / `--game-version` | 场景枚举与玩家确认的游戏版本。详见 `references/player_guidance.md` |
| `--test-at` / `--test-minutes` / `--test-runs` | 复测开始时间（含时区）、时长 1–10080 分钟、次数 1–500 |
| `--test-result` / `--changes` / `--same-scene` | 玩家反馈、逗号分隔的实际改动、明确同一场景 |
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
| `--output <文件>` / `--force` | 导出须父目录已存在且不在游戏/缓存/Windows/反作弊路径内；覆盖已有文件需用户同意才加 `--force` |
| `--incident-at <时间>` | 异常时间，ISO 8601 带时区。未提供时，闪退诊断定位可关联的最近游戏异常，性能诊断不借用旧闪退时刻 |
| `--crash-days <天数>` / `--log-path <目录>` | 事件窗口 1–90 天（默认 7）；可选额外只读日志目录 |
| `--symptom-hint <简述>` / `--no-redact` | 单行提示（1–200 字，原文不入报告）；`--no-redact` 默认禁用（仅限本机调试 JSON 且不落盘） |
