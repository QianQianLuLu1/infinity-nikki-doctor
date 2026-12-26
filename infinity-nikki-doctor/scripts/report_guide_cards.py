"""M1 pure-function official action & M1 guide cards builder.

Zero filesystem/network/subprocess I/O. All URLs/URIs are looked up from the
caller-supplied `links` dict (loaded from assets/official_links.json). All
`ms-settings:` URIs are emitted strictly as display-only text; the renderer never
emits automation commands to open URIs.
"""

from __future__ import annotations

from typing import Any

from scripts.triage_evidence import driver_target, missing_vc_arches


def _link(links: dict[str, Any], key: str) -> dict[str, Any] | None:
    item = links.get(key)
    if not isinstance(item, dict) or not item.get("url"):
        return None
    out = {"label": str(item.get("label") or key), "url": str(item["url"])}
    if item.get("scheme_type"):
        out["scheme_type"] = item["scheme_type"]
    return out


def _collect_links(links: dict[str, Any], keys: list[str]) -> list[dict[str, Any]]:
    out = []
    for k in keys:
        lk = _link(links, k)
        if lk is not None:
            out.append(lk)
    return out


def _sig_ids(ce: dict[str, Any]) -> set[str]:
    return {
        str(s.get("rule_id"))
        for s in (ce.get("signatures") or [])
        if isinstance(s, dict) and s.get("rule_id")
    }


def _hint_tags(ce: dict[str, Any]) -> set[str]:
    tags = set()
    for h in ce.get("symptom_hints_matched") or []:
        if isinstance(h, dict) and h.get("tag"):
            tags.add(str(h["tag"]))
    return tags


def _card(
    card_id: str,
    title: str,
    category: str,
    emphasized: bool,
    priority: int,
    tier: str,
    evidence_level: str,
    summary: str,
    steps: list[str],
    link_list: list[dict[str, Any]],
    safety_note: str,
    triggered_by: list[str],
) -> dict[str, Any]:
    return {
        "card_id": card_id,
        "title": title,
        "category": category,
        "emphasized": bool(emphasized),
        "relevance": "high" if emphasized else "baseline",
        "priority": priority,
        "tier": tier,
        "tier_label": {
            "immediate": "低风险手动对照参考",
            "needs_confirmation": "需确认（手动执行，可回滚）",
            "official": "官方工具 / 官方入口",
        }.get(tier, tier),
        "evidence_level": evidence_level,
        "evidence_level_tag": f"【{evidence_level}】",
        "summary": summary,
        "steps": list(steps),
        "links": list(link_list),
        "safety_note": safety_note,
        "triggered_by": list(triggered_by),
    }


def build_guide_cards(snapshot: dict | None, links: dict | None = None) -> list[dict[str, Any]]:
    """Build M1/M2 action guide cards ordered by evidence relevance then priority.

    Pure function: never mutates `snapshot` or `links`.
    """
    snap = snapshot or {}
    lnk = links or {}
    ce = snap.get("crash_evidence") if isinstance(snap.get("crash_evidence"), dict) else {}
    cls = snap.get("crash_classification") if isinstance(snap.get("crash_classification"), dict) else {}
    top_reasons = snap.get("top_reasons") or []

    rule_ids = _sig_ids(ce)
    hint_tags = _hint_tags(ce)
    top_rule_ids = {r.get("rule_id") for r in top_reasons if isinstance(r, dict) and not r.get("is_fallback_assumption")}
    off_matches = ce.get("official_issue_matches") or []
    toggle = ((snap.get("triage") or {}).get("answers") or {}).get("rt_toggle")

    context_insights = ce.get("crash_context_insights") or {}
    rhi_summary = context_insights.get("rhi_summary") or {}
    fl_levels = [str(x) for x in (rhi_summary.get("feature_levels_seen") or [])]
    aggregates = context_insights.get("aggregates") or {}
    multi_driver_recurrence = aggregates.get("multi_driver_recurrence") is True or rhi_summary.get("multi_driver_recurrence") is True

    # 1. Official repair / integrity verification card.
    pak_hit = bool(rule_ids & {"pak_iostore_corruption", "shader_compile_failure", "pso_creation_failure"}) or bool(
        top_rule_ids & {"pak_io_corruption", "shader_pso_compile_failure"}
    )
    cards: list[dict[str, Any]] = []
    cards.append(_card(
        "official_repair_integrity",
        "用官方启动器或 Steam 验证游戏文件",
        "cache_corruption",
        pak_hit,
        20,
        "needs_confirmation",
        "官方确认",
        "游戏读取资源时出错，可以通过安装渠道检查文件。" if pak_hit else "如果更新后提示文件缺失，可以按安装渠道选择一种检查方式。",
        [
            "官方启动器用户请打开开始游戏旁的菜单，选择「修复」或「资源检测」，按提示完成检查。",
            "Steam 用户请在库中右键点击《无限暖暖》，选择「属性 → 已安装文件 → 验证游戏文件的完整性」。",
        ],
        _collect_links(lnk, ["game_help_official", "steam_verify_integrity"]),
        "客户端可能会下载或替换文件，开始前请留出足够空间。",
        sorted(rule_ids & {"pak_iostore_corruption"}) + (["top_rule:pak_io_corruption"] if "pak_io_corruption" in top_rule_ids else []),
    ))

    # 2. Raytracing toggle A/B card (with honest SM5 context note).
    rt_hit = (
        "raytracing_error_signature" in rule_ids
        or "raytracing" in hint_tags
        or any(m.get("issue_id") == "official_1_0_raytracing_crash" for m in off_matches if isinstance(m, dict))
    )
    rt_steps = [
        "在「设置 → 图像」确认光线追踪是开启还是关闭。",
        "仅在这次的操作清单提到光线追踪时，再按清单调整。",
    ]
    rt_summary = "官方 1.0 版本说明曾将“部分 PC 端开启光线追踪后闪退”列为已修复项。"
    rt_triggered_by = sorted(rule_ids & {"raytracing_error_signature"}) + (["hint:raytracing"] if "raytracing" in hint_tags else [])
    if fl_levels and "SM5" in fl_levels and not rt_hit:
        rt_summary += f"最近的崩溃记录显示图形特性级别为 {', '.join(fl_levels)}。仅凭这个值不能确认是否开启了光追。"
        rt_triggered_by.append(f"context_feature_levels:{','.join(fl_levels[:3])}")
    if toggle in ("fixed", "still"):
        rt_triggered_by.append("answer:rt_toggle=" + toggle)
        rt_summary = ("你反馈关闭光线追踪后暂未复现，仍需确认条件是否相同。"
                      if toggle == "fixed" else "你反馈关闭光线追踪后仍闪退，单改这一项未解决问题。")
        rt_steps = (["保持目前设置，按原路线游玩相近时长，记下测试次数和结果。"]
                    if toggle == "fixed" else ["不用重复切换。记录关闭后的闪退时间，核对新增记录，再选择其他线索。"])
        rt_hit = toggle == "fixed"
    else:
        rt_steps.append("核对当前版本是否适用历史公告。不修改 PSOVersion.ini。测试无效可恢复原开关。")
    cards.append(_card(
        "raytracing_toggle_check",
        "光线追踪与复测记录",
        "scene_or_version_issue",
        rt_hit,
        30,
        "immediate",
        "技术推断" if toggle in ("fixed", "still") else "官方确认",
        rt_summary,
        rt_steps,
        _collect_links(lnk, ["game_1_0_patch_notes"]),
        "调整画质请使用游戏内的选项。",
        rt_triggered_by,
    ))

    # 3. Dedicated GPU settings card (ms-settings text URIs).
    gpu_pref_missing = bool(
        (snap.get("gpu") or {}).get("has_discrete_gpu")
        and (snap.get("gpu") or {}).get("has_integrated_gpu")
        and ((snap.get("gpu") or {}).get("user_gpu_preference") or {}).get("explicit_high_performance_found") is False
    )
    target = driver_target(snap)
    vendor = target[1] if target else None
    gpu_class_high = cls.get("leading_dimension") == "gpu_crash"
    cards.append(_card(
        "dedicated_gpu_settings",
        "检查游戏使用的显卡",
        "gpu_crash",
        gpu_pref_missing,
        40,
        "immediate",
        "官方确认",
        "仅适用于双显卡。未指定偏好不代表正在使用核显。先核对实际渲染设备，若要对照先记下原设置，无效时恢复。",
        [
            "打开 Windows「设置 → 系统 → 屏幕 → 图形」，找到游戏并查看「选项」。",
            "如果游戏确实在用集成显卡，记下原选项后再选择高性能独显。找不到对应程序时请跳过。",
        ] + {
            "nvidia": ["部分 NVIDIA 控制面板还可在“管理 3D 设置 → 程序设置”核对游戏的首选图形处理器。"],
            "amd": ["AMD Software → 游戏 → 游戏图形，查看对应游戏的显卡配置。"],
        }.get(vendor, []),
        _collect_links(lnk, ["ms_graphics_settings_uri", "ms_display_settings_uri", "ms_learn_launch_settings_doc"]),
        "如果没有改善，请在原界面恢复设置。",
        ["gpu_preference_not_explicit"] if gpu_pref_missing else [],
    ))

    # 4. Pagefile auto management card (ms-settings:about text URI).
    pf = (snap.get("system") or {}).get("pagefile") or {}
    pf_policy = pf.get("policy")
    pf_issue = pf_policy in ("disabled",) or bool(
        pf_policy == "manual" and pf.get("configured_max_total_mb") is not None and 0 < pf["configured_max_total_mb"] < 4096
    )
    cards.append(_card(
        "pagefile_auto_manage",
        "检查 Windows 虚拟内存设置",
        "resource_exhaustion",
        pf_issue,
        15,
        "immediate",
        "技术推断",
        "页面文件为 Windows 提供额外的虚拟内存。关闭页面文件或限制过低，可能使程序申请内存失败。",
        [
            "打开「高级系统设置 → 性能设置 → 高级 → 虚拟内存」，查看当前选项和磁盘剩余空间。",
            "如果本次建议调整，请先记录原值。选择「自动管理所有驱动器的分页文件大小」，按提示决定是否重启。需要撤销时恢复原值。",
        ],
        _collect_links(lnk, ["ms_about_settings_uri", "ms_learn_launch_settings_doc"]),
        "这项设置会影响整台电脑，需要管理员权限。",
        (["pagefile_policy:" + str(pf_policy)] if pf_issue else []),
    ))

    # 5. Driver tiered guidance card (no blind upgrade).
    drv_cmp = ce.get("driver_comparison") or {}
    drv_changed = drv_cmp.get("driver_changed_since_log")
    age = target[0].get("driver_age_days") if target else None
    stale = isinstance(age, (int, float)) and age > 730

    if multi_driver_recurrence:
        drv_tier_desc = "更换过驱动仍复现，单一版本引起问题的可能性降低。请优先核对其他线索，不建议反复重装。"
    elif drv_changed is True:
        drv_tier_desc = "日志生成后已经更换过驱动。先核对更换后是否仍有新的崩溃记录。"
    elif stale:
        drv_tier_desc = "驱动日期超过约 24 个月，可核对对应型号的官方发布说明。仅凭日期无法判断原因。"
    else:
        drv_tier_desc = "只有型号与异常都匹配厂商公告时，再考虑对照驱动版本。"
    driver_steps = [
        "先确认物理显卡型号和驱动版本，核对日志与当前版本，按崩溃时间区分新旧记录。",
    ]
    if vendor and not multi_driver_recurrence and not drv_changed:
        driver_steps.append("在对应厂商官网按型号、系统核对发布说明。只有明确适用并决定更换时，先备好原版安装包，按厂商指引手动操作。若情况变差，恢复原版。")
    cards.append(_card(
        "driver_tiered_guidance",
        "对照显卡驱动与闪退时间",
        "gpu_crash",
        drv_changed is True or stale or multi_driver_recurrence or (gpu_class_high and bool(vendor)),
        25,
        "official",
        "技术推断",
        drv_tier_desc,
        driver_steps,
        _collect_links(lnk, [vendor + "_drivers_official"] if vendor else []),
        "仅使用对应厂商的正式发布页。本工具不下载、不安装、不更改频率或显卡设置。",
        (["driver_changed_since_log"] if drv_changed is True else []) + (["multi_driver_recurrence"] if multi_driver_recurrence else []) + (["driver_age_days>730"] if stale else []),
    ))

    # 6. VC++ v14 Redist card (emphasized ONLY when runtime/DLL signature found).
    missing = missing_vc_arches(snap)
    dll_ids = sorted(rule_ids & {"status_invalid_image_format_c000007b", "dll_not_found_or_missing_runtime", "image_hash_or_checksum_error"})
    cards.append(_card(
        "vc_redist_repair",
        "核对 DLL 名称与运行库位数",
        "init_failure",
        bool(missing or dll_ids),
        10,
        "immediate",
        "官方确认",
        ("检测到未安装的 VC++ 运行库架构为 " + "、".join(missing) + "。先核实出错程序是否需要该架构。")
        if missing else "仅凭加载错误无法确定缺少 VC++。系统组件、游戏文件和 VC++ 运行库需要分开核对。",
        [
            "查错误记录中的模块名和程序位数。只有确认缺少适用的 VC++ 组件，才从微软官方页面选择对应的 x64 或 x86 安装包。",
            "已安装且确认组件受损时，可按微软指引选择“修复”，根据提示决定是否重启。随后按原路径启动复测。",
            "不要从第三方下载单个 DLL 放入游戏或系统目录。",
        ],
        _collect_links(lnk, ["ms_vc_redist_official_doc", "ms_ntstatus_erref_doc", "ms_c000007b_diag_blog"]),
        "安装前请检查微软数字签名。",
        dll_ids + ["vc_missing:" + arch for arch in missing],
    ))

    # 7. M1 general shader-cache safe clean preview/rollback guide card.
    m1_emphasized = bool(rule_ids & {"shader_compile_failure", "pso_creation_failure"})
    cards.append(_card(
        "m1_safe_cache_clean_guide",
        "清理或恢复着色器缓存",
        "cache_corruption",
        m1_emphasized,
        35,
        "needs_confirmation",
        "社区高频",
        "编译着色器时出错，可能与缓存有关。只在本次清单包含缓存操作时按以下步骤处理。",
        [
            "保存进度，退出游戏和启动器。在对话中确认对应的 A 项，AI 会先列出文件夹、文件数量和大小。",
            "核对清单、备份位置和可用空间。再次确认后，AI 才会备份文件并核对 SHA-256 校验值。校验通过后才会删除原文件。",
            "清理后首次进入游戏可能短暂卡顿。需要恢复时，请保留备份清单 manifest.json，在对话中提出恢复请求。确认文件清单后只补回缺失的文件。",
        ],
        _collect_links(lnk, ["game_help_official"]),
        "只处理 Windows 和显卡驱动的通用缓存。游戏目录、Steam 文件和反作弊程序保持原样。",
        (["top_rule:shader_pso_compile_failure"] if "shader_pso_compile_failure" in top_rule_ids else [])
        + sorted(rule_ids & {"shader_compile_failure", "pso_creation_failure"}),
    ))

    # Order: emphasized cards first, then by priority; baseline cards follow in stable priority order.
    cards.sort(key=lambda c: (0 if c["emphasized"] else 1, c["priority"], c["card_id"]))
    return cards


def render_guide_cards_markdown(cards: list[dict[str, Any]]) -> list[str]:
    """Pure Markdown renderer for guide card dictionaries."""
    lines: list[str] = []
    lines.append("| 引导卡 | 类别 | 是否当前重点 | 档位 | 证据等级 |")
    lines.append("|---|---|---|---|---|")
    for c in cards:
        emph = "是（命中证据/环境信号）" if c.get("emphasized") else "否（常规基线/备用参考）"
        lines.append(
            f"| {c.get('title', '')} | `{c.get('category', '')}` | {emph} | {c.get('tier_label', c.get('tier', ''))} | {c.get('evidence_level_tag', '')} |"
        )
    lines.append("")

    if cards:
        lines.extend(["备用卡仅供查阅，不代表需要逐项操作。请先根据实际证据选择一项。", ""])
    for idx, c in enumerate(cards, start=1):
        emph_badge = "⭐ 当前重点推荐" if c.get("emphasized") else "📘 基线参考"
        lines.append(f"#### 步骤卡 {idx}：{c.get('title', '')}（{emph_badge}）")
        lines.append("")
        lines.append(f"- **分类 / 档位 / 证据等级**：`{c.get('category', '')}` · {c.get('tier_label', '')} · {c.get('evidence_level_tag', '')}")
        lines.append(f"- **适用说明**：{c.get('summary', '')}")
        lines.append("")
        lines.append("**操作步骤（均由你手动执行）**")
        for s_idx, step in enumerate(c.get("steps") or [], start=1):
            lines.append(f"{s_idx}. {step}")
        lines.append("")
        card_links = c.get("links") or []
        if card_links:
            ref_items = []
            for lk in card_links:
                url = str(lk.get("url") or "")
                label = str(lk.get("label") or "")
                if url.lower().startswith("ms-settings:"):
                    ref_items.append(f"{label}：URI 文本 `{url}`（请复制到 Win+R 手动运行）")
                else:
                    ref_items.append(f"[{label}]({url})")
            lines.append("- **参考官方入口**：" + " ； ".join(ref_items))
        lines.append(f"- **安全红线**：{c.get('safety_note', '')}")
        lines.append("")
    return lines
