"""Pure-function Markdown report renderer for the M1+M2 diagnostic.

Reads only the caller-supplied (already redacted) `report` dict and `links` mapping.
All M2-only fields are accessed via `.get()` so legacy M0-shaped dicts also render cleanly.
"""

from __future__ import annotations

from scripts.actions_approval import PLAN_SCHEMA

import json
from typing import Any

from scripts.report_decision import ensure_decision
from scripts.repair_preparation import preparation_text
from scripts.report_guide_cards import render_guide_cards_markdown
from scripts.report_i18n import DEFAULT_LANG, normalize_lang, runtime_status, tr

# One narrative for both report formats: conclusion -> evidence chain -> device -> hypotheses ->
# actions -> appendices. Section numbers are derived from this order at render time, so they can
# never drift from the body order again.
MD_SECTIONS: tuple[tuple[str, str], ...] = (
    ("top3", "md.s1"),
    ("evidence", "md.s6"),
    ("official_stance", "md.s7"),
    ("device", "card.title"),
    ("official", "ov.title"),
    ("triage", "triage.title"),
    ("actions", "actions.title"),
    ("advice", "md.s2"),
    ("env", "md.s3"),
    ("shader_cache", "md.s4"),
    ("config", "md.s5"),
    ("audit", "md.s8"),
)
_CN_NUMERALS = "一二三四五六七八九十"


def _present_sections(report: dict) -> list[str]:
    """Narrative keys this report actually contains; the present ones are numbered 1..n."""
    optional = {
        "triage": bool(report.get("triage")),
        "actions": bool(isinstance(report.get("actions"), dict) and report["actions"].get("items")),
    }
    return [key for key, _ in MD_SECTIONS if optional.get(key, True)]


def _h2(key: str, report: dict, lang: str) -> str:
    """Numbered top-level heading of one narrative section."""
    number = _present_sections(report).index(key) + 1
    title = tr(lang, dict(MD_SECTIONS)[key])
    if str(lang or DEFAULT_LANG).lower().startswith("zh"):
        numeral = _CN_NUMERALS[number - 1] if number <= 10 else "十" + _CN_NUMERALS[number - 11]
        return f"## {numeral}、{title}"
    return f"## {number}. {title}"


def _h3(key: str, report: dict, index: int, title: str) -> str:
    """Numbered sub-heading: `<section>.<index> <title>`."""
    return f"### {_present_sections(report).index(key) + 1}.{index} {title}"


_LEVEL_DISPLAY = {
    "官方资料": "【官方资料】",
    "本机证据": "【本机证据】",
    "技术推断": "【技术推断】",
}

_POLICY_DISPLAY = {
    "auto": "系统自动管理（auto）",
    "manual": "手动固定/自定义大小（manual）",
    "disabled": "已关闭（disabled）",
}

_MEDIA_DISPLAY = {
    "SSD": "固态硬盘 SSD（推荐）",
    "HDD": "机械硬盘 HDD",
    "mixed": "混合介质",
    "unknown": "未能确认介质类型",
}

_KIND_DISPLAY = {
    "discrete": "独立显卡",
    "integrated": "集成显卡（核显）",
    "basic_display": "基本显示适配器（驱动未就绪）",
    "virtual_remote": "虚拟/远程显示适配器（非物理显卡）",
    "unknown": "未分类适配器",
}

_SOURCE_DISPLAY = {
    "explicit": "--game-path 显式指定",
    "steam": "Steam 库自动定位",
    "candidate": "本地固定候选目录定位",
}

_TIER_NAMES = {
    "immediate": "低风险参考",
    "needs_confirmation": "需确认",
    "official": "需官方处理",
}

_SOURCE_TYPE_NAMES = {
    "ue_log": "UE 运行日志",
    "crash_context": "CrashContext XML",
    "wer": "WER 报告",
    "event_log": "Windows 事件日志",
}


def _cell(value: Any) -> str:
    """Escape a value for safe inclusion in a Markdown table cell."""
    if value is None:
        return "—"
    s = str(value)
    s = s.replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()
    return s if s else "—"


def _yes_no(val: bool | None, yes: str = "是", no: str = "否") -> str:
    if val is True:
        return yes
    if val is False:
        return no
    return "未知"


def _fmt_gb(v: Any) -> str:
    return f"{v:.2f} GB" if isinstance(v, (int, float)) else "—"


def _fmt_mb(v: Any) -> str:
    return f"{v} MB" if isinstance(v, (int, float)) else "—"


def _short_json(value: Any, limit: int = 200) -> str:
    try:
        s = json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        s = str(value)
    return s if len(s) <= limit else s[: limit - 3] + "..."


def _render_url_text(url: str, scheme_type: str | None = None) -> str:
    if url.lower().startswith("ms-settings:") or scheme_type == "ms-settings":
        return f"`{_cell(url)}`（URI 文本，仅展示；请复制到 Win+R 运行框或按界面路径手动进入，本工具不自动打开）"
    return url


def _md_runtime_libs(report: dict, lang: str) -> list[str]:
    rt = report.get("runtime_libs") if isinstance(report.get("runtime_libs"), dict) else {}
    if not rt:
        return []
    vc = rt.get("vc_runtime") if isinstance(rt.get("vc_runtime"), dict) else {}
    dotnet = rt.get("dotnet") if isinstance(rt.get("dotnet"), dict) else {}
    out = [f"### {tr(lang, 'md.runtime_section')}", ""]
    out.append("| 组件 | 状态 | 版本 |")
    out.append("|---|---|---|")
    for arch in ("x64", "x86"):
        item = vc.get(arch) if isinstance(vc.get(arch), dict) else {}
        out.append(f"| VC++ 2015-2022 ({arch}) | {runtime_status(lang, item)} | {_cell(item.get('version') or '—')} |")
    out.append(f"| .NET Framework | {runtime_status(lang, dotnet)} | {_cell(dotnet.get('label') or '—')} |")
    missing = rt.get("missing_critical") if isinstance(rt.get("missing_critical"), list) else []
    missing_txt = "、".join(f"{m.get('name')}({m.get('arch')})" for m in missing if isinstance(m, dict)) or tr(lang, "common.none" if rt.get("system_dlls") else "common.unknown")
    out.append("")
    out.append(f"- **缺失组件**：{missing_txt}")
    out.append(f"- **说明**：{rt.get('note') or ''}")
    return out


def _md_overlay_windows(report: dict, lang: str) -> list[str]:
    procs = report.get("processes") if isinstance(report.get("processes"), dict) else {}
    scan = procs.get("window_scan") if isinstance(procs.get("window_scan"), dict) else {}
    items = procs.get("items") if isinstance(procs.get("items"), list) else []
    if not scan and not items:
        return []
    out = [f"### {tr(lang, 'md.overlay_section')}", ""]
    out.append(f"- 窗口级检测状态：`{scan.get('status') or 'unavailable'}`，扫描窗口 {scan.get('scanned_window_count') or 0} 个，命中 {scan.get('matched_window_count') or 0} 个")
    out.append("- 命中方式：`process_name`（进程名）/ `window_title`（窗口标题关键字）；标题仅在内存内比对后丢弃，不写入报告，也不枚举窗口句柄或窗口类名")
    out.append("")
    if not items:
        out.append(f"- {tr(lang, 'common.none')}")
        return out
    out.append("| 覆盖层 | 权重 | 进程数 | 窗口数 | 命中方式 | 建议 |")
    out.append("|---|---|---|---|---|---|")
    for item in items:
        if not isinstance(item, dict):
            continue
        out.append(
            f"| {_cell(item.get('category'))} | {_cell(item.get('weight_tier'))} | {item.get('instance_count', 0)} | "
            f"{item.get('window_hit_count', 0)} | {_cell('、'.join(item.get('matched_by') or []))} | {_cell(item.get('advice'))} |"
        )
    return out


def _md_game_config(report: dict, lang: str) -> list[str]:
    cfg = report.get("game_config") if isinstance(report.get("game_config"), dict) else {}
    if not cfg:
        return []
    out = [f"### {tr(lang, 'md.config_section')}", ""]
    out.append(f"- 只读解析：`read_only=true`；{cfg.get('note') or ''}")
    for key, label in (("psoversion", "PSOVersion.ini"), ("user_settings", "GameUserSettings.ini"), ("user_engine_ini", "Engine.ini（玩家可编辑）")):
        item = cfg.get(key) if isinstance(cfg.get(key), dict) else {}
        values = item.get("values") if isinstance(item.get("values"), dict) else {}
        out.append("")
        out.append(f"**{label}**（状态 `{item.get('status') or '—'}`，路径 `{_cell(item.get('path_label') or '')}`）")
        if key == "user_engine_ini" and item.get("exists"):
            overridden = item.get("overridden_keys") or []
            out.append(f"- 白名单键被覆盖：{len(overridden)} 个" + (f"（{'、'.join(_cell(k) for k in overridden)}）" if overridden else ""))
        if not values:
            note = ((item.get("diagnostics") or {}).get("read_note") or "").strip()
            out.append(f"- 读取说明：{_cell(note)}" if note else f"- {tr(lang, 'common.none')}")
            continue
        out.append("")
        out.append("| 键（白名单） | 值 |")
        out.append("|---|---|")
        for k, v in values.items():
            out.append(f"| {_cell(k)} | {_cell(v)} |")
    warnings = cfg.get("warnings") if isinstance(cfg.get("warnings"), list) else []
    if warnings:
        out.append("")
        out.append("**风险提示**：")
        for w in warnings:
            if isinstance(w, dict):
                out.append(f"- 【{w.get('evidence_level') or '技术推断'}】{w.get('message')}")
    return out


def _md_dump_structure(report: dict, lang: str) -> list[str]:
    ce = report.get("crash_evidence") if isinstance(report.get("crash_evidence"), dict) else {}
    meta = ce.get("dumps_metadata") if isinstance(ce.get("dumps_metadata"), dict) else {}
    structure = meta.get("structure") if isinstance(meta.get("structure"), dict) else {}
    items = structure.get("items") if isinstance(structure.get("items"), list) else []
    if not structure:
        return []
    out = [f"### {tr(lang, 'md.dump_section')}", ""]
    out.append(f"- 解析成功 {structure.get('parsed_count', 0)} 个 / 拒绝 {structure.get('rejected_count', 0)} 个；{structure.get('note') or ''}")
    if items:
        out.append("")
        out.append("| 文件 | 架构 | 异常码 | 含义 | 模块数 | Top 模块 |")
        out.append("|---|---|---|---|---|---|")
        for item in items:
            if not isinstance(item, dict):
                continue
            mods = "、".join(str(m) for m in (item.get("top_modules") or [])[:4]) or "—"
            out.append(
                f"| {_cell(item.get('file_hint'))} | {_cell(item.get('arch') or '—')} | {_cell(item.get('exception_code') or '—')} | "
                f"{_cell(item.get('exception_name') or '—')} | {item.get('module_count', 0)} | {_cell(mods)} |"
            )
    return out


def _md_deep(report: dict, lang: str) -> list[str]:
    dp = report.get("deep_profile") if isinstance(report.get("deep_profile"), dict) else {}
    if not dp:
        return []
    out = [f"### {tr(lang, 'md.deep_section')}", ""]
    if not dp.get("enabled"):
        out.append(f"- {tr(lang, 'html.label.no_deep')}")
        return out
    out.append(f"- 状态：`{dp.get('status')}`，样本 {dp.get('sample_count', 0)} 个 / {dp.get('duration_sec', 0)} 秒")
    counters = dp.get("counters") if isinstance(dp.get("counters"), list) else []
    if counters:
        out.append("")
        out.append(f"| {tr(lang, 'table.counter')} | {tr(lang, 'table.min')} | {tr(lang, 'table.max')} | {tr(lang, 'table.avg')} |")
        out.append("|---|---|---|---|")
        for c in counters:
            if isinstance(c, dict):
                out.append(f"| {_cell(c.get('counter'))} | {_cell(c.get('min'))} | {_cell(c.get('max'))} | {_cell(c.get('avg'))} |")
    findings = dp.get("findings") if isinstance(dp.get("findings"), list) else []
    if findings:
        out.append("")
        out.append("**压力信号（技术推断）**：")
        for f in findings:
            if isinstance(f, dict):
                out.append(f"- [{f.get('severity')}] {f.get('message')}")
    out.append("")
    out.append(f"- 边界：{dp.get('note') or ''}")
    return out


def _source_ref_lines_md(source: dict, lang: str) -> list[str]:
    """Render a tier-source citation as human-readable bullet lines (never bare repr)."""
    out: list[str] = []
    origin = str(source.get("origin") or "")
    origin_txt = (
        tr(lang, "ov.source_origin_web")
        if origin in ("web_snapshot", "web_snapshot_verified")
        else tr(lang, "ov.source_origin_builtin")
    )
    out.append(f"- **{tr(lang, 'ov.source_title')}**：{_cell(source.get('title') or '《无限暖暖》机型配置说明')}")
    out.append(f"- **{tr(lang, 'ov.source_url')}**：`{_cell(source.get('url') or '')}`")
    out.append(f"- **{tr(lang, 'ov.published_at')}**：{_cell(source.get('published_at') or '以链接页面为准')}")
    out.append(f"- **{tr(lang, 'ov.retrieved_at')}**：{_cell(source.get('retrieved_at') or '本次未联网检索（内置基线不伪造检索时间）')}")
    out.append(f"- **{tr(lang, 'ov.applicable_version')}**：{_cell(source.get('applicable_version') or '请核对链接页面标注版本')}")
    out.append(f"- **{tr(lang, 'ov.origin')}**：{_cell(origin_txt)}")
    out.append(f"- **{tr(lang, 'ov.evidence_level')}**：{_cell(source.get('evidence_level') or '官方资料')}")
    return out


def _md_device_card(report: dict, lang: str) -> list[str]:
    """Device facts -> official tier spec comparison -> tier/source reading (its own narrative section)."""
    card = report.get("device_card") if isinstance(report.get("device_card"), dict) else {}
    lines: list[str] = [_h2("device", report, lang), ""]

    if not card or not card.get("available"):
        lines.append(str(tr(lang, "card.unavailable")))
        lines.append("")
        return lines

    lines.append(f"**{tr(lang, 'card.summary')}**：{_cell(card.get('summary_line'))}")
    lines.append("")

    device_rows = card.get("device_rows") or []
    if device_rows:
        lines.append(f"### {tr(lang, 'card.device')}")
        lines.append("")
        lines.append(f"| {tr(lang, 'table.item')} | {tr(lang, 'table.value')} |")
        lines.append("|---|---|")
        for row in device_rows:
            lines.append(f"| {_cell(row.get('item'))} | {_cell(row.get('value'))} |")
        lines.append("")

    spec_rows = card.get("spec_rows") or []
    if spec_rows:
        lines.append(f"### {tr(lang, 'card.spec')}")
        lines.append("")
        lines.append(f"| {tr(lang, 'table.item')} | {tr(lang, 'card.official_recommended')} | {tr(lang, 'card.your_device')} | {tr(lang, 'card.verdict')} |")
        lines.append("|---|---|---|---|")
        for row in spec_rows:
            lines.append(
                f"| {_cell(row.get('item'))} | {_cell(row.get('official'))} | "
                f"{_cell(row.get('actual'))} | {_cell(row.get('verdict'))} |"
            )
        lines.append("")
        lines.append(f"- **{tr(lang, 'card.verdict_label')}**：{_cell(card.get('verdict'))}")
        lines.append("")

    tier = card.get("tier") if isinstance(card.get("tier"), dict) else {}
    lines.append(f"### {tr(lang, 'card.tier')}")
    lines.append("")
    official_label = tier.get("official_tier_label") or tier.get("recommended_label")
    if official_label:
        lines.append(f"- **{tr(lang, 'card.tier_recommended')}（{_cell(tier.get('confirmation_label') or '官方配置对照结论')}）**：**{_cell(official_label)}**" + (
            f"（{_cell(tier.get('anchor'))}）" if tier.get("anchor") else ""
        ))
    else:
        lines.append(f"- **{tr(lang, 'card.tier_recommended')}**：{_cell(tier.get('reason') or '请补充显卡型号后对照官方三档来源索引核对')}")
    source = tier.get("source") if isinstance(tier.get("source"), dict) else {}
    if not source and isinstance(report.get("official_verification"), dict):
        source = report["official_verification"].get("tier_source") or {}
    if source:
        lines.append(f"- **{tr(lang, 'ov.tier_source')}**：")
        lines.extend("  " + ln for ln in _source_ref_lines_md(source, lang))

    current_reading = tier.get("current_reading") if isinstance(tier.get("current_reading"), dict) else {}
    current_txt = tier.get("current_label") or current_reading.get("summary") or tr(lang, "common.not_available")
    lines.append(f"- **{tr(lang, 'card.tier_current')}**：{_cell(current_txt)}")
    if current_reading.get("detail"):
        lines.append(f"  - {tr(lang, 'ov.current_detail')}：{_cell(current_reading.get('detail'))}")
    for step in current_reading.get("check_steps") or []:
        lines.append(f"  - 核对步骤：{_cell(step)}")
    if tier.get("reason"):
        lines.append(f"- **{tr(lang, 'card.tier_reason')}**：{_cell(tier.get('reason'))}")

    adjustments = tier.get("adjustments") or []
    if adjustments:
        lines.append(f"- **{tr(lang, 'card.tier_adjust')}**：")
        for item in adjustments:
            lines.append(f"  - {_cell(item.get('label'))}：{_cell(item.get('from'))} → {_cell(item.get('to'))}（候选对照，非官方档位变更）")
    stability = tier.get("stability_candidates") or []
    if stability:
        lines.append("- **候选稳定性对照思路（均为待验证假设，执行 Agent 可采纳、调整、否定或补充）**：")
        for opt in stability:
            if not isinstance(opt, dict):
                continue
            lines.append(f"  - **{_cell(opt.get('title'))}**（{tr(lang, 'evidence.技术推断')} / 待验证假设）：{_cell(opt.get('detail'))}")
            if opt.get("verify"):
                lines.append(f"    - 验证方法：{_cell(opt.get('verify'))}")
            if opt.get("rollback"):
                lines.append(f"    - 回滚方式：{_cell(opt.get('rollback'))}")

    gaps = tier.get("tier_gaps") or []
    if gaps:
        lines.append(f"- **{tr(lang, 'ov.tier_gaps')}**：")
        for g in gaps:
            lines.append(f"  - {_cell(g)}")

    advisory = tier.get("advisory") or []
    if advisory:
        lines.append(f"- **{tr(lang, 'card.tier_advisory')}**：" + "；".join(str(a) for a in advisory))

    expected = tier.get("expected_peak_mb")
    if isinstance(expected, (int, float)) and expected > 0:
        lines.append(f"- **{tr(lang, 'card.tier_expected')}**：约 {round(expected / 1024, 1):g} GB")
    lines.append("")

    notes = tier.get("notes") or []
    if notes:
        lines.append("> " + str(tr(lang, "card.tier_note")))
        for note in notes:
            lines.append(f"> - {_cell(note)}")
        lines.append("")

    lines.append(f"> {_cell(card.get('note'))}")
    lines.append("")
    return lines


def _md_official_verification(report: dict, lang: str) -> list[str]:
    """Dedicated official-verification section: mode, citation metadata, sources, uncertainty & CS notes."""
    zh = str(lang or "zh-CN").lower().startswith("zh")
    ov = report.get("official_verification") if isinstance(report.get("official_verification"), dict) else {}
    card_tier = (report.get("device_card") or {}).get("tier") if isinstance(report.get("device_card"), dict) else {}
    source = ov.get("tier_source") if isinstance(ov.get("tier_source"), dict) else ((card_tier or {}).get("source") or {})
    lines: list[str] = [_h2("official", report, lang), ""]
    lines.append(f"> {tr(lang, 'ov.candidate_note')}")
    lines.append("")
    if ov:
        lines.append(f"- **{tr(lang, 'ov.status_label')}**：{_cell(ov.get('status_label') or ('已生成核验记录' if zh else 'Verification record generated'))}")
        lines.append(f"- **{tr(lang, 'ov.mode')}**：`{_cell(ov.get('mode') or 'builtin_baseline')}`")
        if ov.get("checked_at"):
            lines.append(f"- **{tr(lang, 'ov.checked_at')}**：{_cell(ov.get('checked_at'))}")
        if ov.get("retrieved_at"):
            lines.append(f"- **{tr(lang, 'ov.retrieved_at')}**：{_cell(ov.get('retrieved_at'))}")
    lines.append("")
    lines.append(f"### {tr(lang, 'ov.tier_source')}")
    lines.extend(_source_ref_lines_md(source, lang))
    lines.append("")

    uncertainty = [str(x) for x in (ov.get("uncertainty_reasons") or []) if str(x).strip()]
    if uncertainty:
        lines.append(f"### {tr(lang, 'ov.uncertainty_reasons')}")
        for u in uncertainty:
            lines.append(f"- {_cell(u)}")
        lines.append("")

    steps = [str(s) for s in (ov.get("user_confirmation_steps") or []) if str(s).strip()]
    if steps:
        lines.append(f"### {tr(lang, 'ov.user_confirmation_steps')}")
        for idx, s in enumerate(steps, start=1):
            lines.append(f"{idx}. {_cell(s)}")
        lines.append("")

    issues = [i for i in (ov.get("online_known_issues") or []) if isinstance(i, dict)]
    if issues:
        lines.append(f"### {tr(lang, 'ov.online_issues')}")
        lines.append("")
        lines.append(f"| {tr(lang, 'ov.issue_title')} | {tr(lang, 'ov.issue_status')} | {tr(lang, 'ov.issue_fixed_ver')} | {tr(lang, 'ov.issue_url')} |")
        lines.append("|---|---|---|---|")
        for it in issues:
            st = it.get("status")
            st_txt = "`fixed_in_version_notes`（官方版本说明列为已修复）" if st == "fixed_in_version_notes" else "`acknowledged_in_statement`（官方声明提及，未标修复版本）"
            fv = it.get("fixed_in_version") if st == "fixed_in_version_notes" else "无（原文未标修复版本）"
            lines.append(f"| {_cell(it.get('title'))} | {st_txt} | {_cell(fv)} | `{_cell(it.get('source_url'))}` |")
        lines.append("")

    cs_notes = [c for c in (ov.get("customer_service_notes") or []) if isinstance(c, dict)]
    if cs_notes:
        lines.append(f"### {tr(lang, 'ov.cs_notes')}")
        for c in cs_notes:
            lines.append(f"- **{_cell(c.get('channel'))}**：{_cell(c.get('summary'))}")
            lines.append(f"  - 适用性说明：{_cell(c.get('applicability_note'))}；检索时间：{_cell(c.get('retrieved_at') or ov.get('retrieved_at') or '未记录')}")
            if c.get("source_url"):
                lines.append(f"  - 来源链接：`{_cell(c.get('source_url'))}`")
        lines.append("")

    sources = [s for s in (ov.get("sources") or []) if isinstance(s, dict) and s.get("url")]
    if sources:
        lines.append("### 来源链接索引表（公告 / 已知问题 / 客服口径）" if zh else "### Source link index (announcements / known issues / CS)")
        lines.append("")
        lines.append("| 类型 | 标题 | 来源链接（纯文本） | 发布日期 | 检索时间 | 适用版本 | 依据来源 | 获取方式 |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for s in sources:
            access = "全文" if s.get("content_access") == "full_text" else "摘要片段（仅作线索）"
            lines.append(
                f"| {_cell(s.get('category_label') or s.get('category'))} | {_cell(s.get('title'))} | `{_cell(s.get('url'))}` | "
                f"{_cell(s.get('published_at') or '—')} | {_cell(s.get('retrieved_at') or ov.get('retrieved_at') or '—')} | "
                f"{_cell(s.get('applicable_version') or '—')} | {_cell(s.get('evidence_level'))} | {access} |"
            )
        lines.append("")
    return lines


def _md_triage(report: dict, lang: str) -> list[str]:
    """Triage summary: branch reasoning, ranked hypotheses, open questions (M4/T1)."""
    triage = report.get("triage") if isinstance(report.get("triage"), dict) else None
    if not triage:
        return []

    lines: list[str] = [_h2("triage", report, lang), ""]
    branch_label = _cell(triage.get("branch_label") or triage.get("branch"))
    branch_key = _cell(triage.get("branch"))
    source_map = {
        "explicit": "按你指定的症状分支",
        "hint": "按症状描述自动匹配",
        "answer": "按你的回答确定",
        "default": "症状信息不足，按默认分支",
    }
    source = source_map.get(str(triage.get("branch_source")), _cell(triage.get("branch_source")))
    lines.append(f"- **本次方向**：{branch_label}（`{branch_key}`）——{source}")
    if triage.get("matched_keywords"):
        lines.append("- **匹配到的关键词**：" + "、".join(_cell(k) for k in triage.get("matched_keywords") or []))

    planned = triage.get("planned_probes") or []
    skipped = triage.get("skipped_probes") or []
    lines.append(f"- **取证范围**：先跑 {len(planned)} 项针对性检查" + (f"，按方向跳过 {len(skipped)} 项无关检查" if skipped else ""))
    lines.append("")

    hypotheses = triage.get("hypotheses") or []
    if hypotheses:
        lines.append("### 候选假设参考排序（均为待验证假设，供执行 Agent 复核）")
        lines.append("")
        lines.append("> 以下排序仅按当前已采集只读证据与先验参考规则汇总，属于**待验证假设（pending_verification）**，不是最终根因结论；执行 Agent 可结合实机、日志、用户反馈与最新官方资料调整、否定或补充。")
        lines.append("")
        lines.append("| 排名 | 候选假设（待验证） | 参考强度 | 命中线索说明 | 建议验证方向 |")
        lines.append("|---:|---|---|---|---|")
        for h in hypotheses[:4]:
            ver = h.get("verification")
            ver_txt = ("；".join(str(x) for x in ver) if isinstance(ver, list) else str(ver)) if ver else "在实机上做单项 A/B 对照并复跑只读诊断验证"
            lines.append(
                f"| {h.get('rank', '')} | {_cell(h.get('label'))} | "
                f"{_cell(h.get('confidence_label') or h.get('confidence'))}（{h.get('score', 0)}分） | {_cell(h.get('basis_note'))} | {_cell(ver_txt)} |"
            )
        lines.append("")

    questions = triage.get("questions") or []
    if questions:
        lines.append("### 建议向用户核实/补充的信息（供执行 Agent 参考）")
        lines.append("")
        for q in questions:
            opts = "；".join(f"{o.get('label')}" for o in q.get("options") or [])
            lines.append(f"- **{_cell(q.get('text'))}**：{opts}")
        lines.append("")
        lines.append("> 回填方式：把答案按 `--answer 键=值` 的形式带上下次运行，即可让取证范围与结论一起收窄。")
        lines.append("")

    notes = triage.get("notes") or []
    if notes:
        for note in notes:
            lines.append(f"> {_cell(note)}")
        lines.append("")

    if skipped:
        lines.append("<details><summary>本次按方向跳过的检查项</summary>")
        lines.append("")
        for item in skipped:
            lines.append(f"- `{_cell(item.get('probe'))}`：{_cell(item.get('reason'))}")
        lines.append("")
        lines.append("</details>")
        lines.append("")
    return lines


def _md_actions(report: dict, lang: str) -> list[str]:
    """Candidate operation references (never first-person 'I execute for you' promises)."""
    actions = report.get("actions")
    if not isinstance(actions, dict) or not actions.get("items"):
        return []
    zh = str(lang or "zh-CN").lower().startswith("zh")
    lines: list[str] = [_h2("actions", report, lang), ""]
    intro = (
        "以下内容是脚本依据候选假设整理的操作与修复方向参考（positioning=candidate_reference_only，均属待验证假设）。"
        "本诊断脚本不会代你执行这些命令、界面操作或重启；负责本次任务的执行 AI Agent 应结合实机环境、日志、用户反馈与最新官方资料，自主决定采纳、调整、否定或补充，并在采取任何写操作前征得用户明确同意。"
        if zh else
        "Items below are candidate references derived from hypotheses (candidate_reference_only, all pending verification). "
        "The diagnostic script never executes them on your behalf; the executing AI Agent decides whether to adopt, adapt, reject or supplement each item after reviewing local evidence, user feedback and latest official sources, and obtains explicit user consent before any write action."
    )
    lines.append(intro)
    lines.append("")
    command_items = [a for a in actions["items"] if a.get("kind") == "command"]
    gui_items = [a for a in actions["items"] if a.get("kind") == "gui"]
    manual_items = [a for a in actions["items"] if a.get("kind") == "manual"]

    def _block(heading: str, items: list[dict]) -> None:
        if not items:
            return
        lines.append(f"### {heading}")
        lines.append("")
        for a in items:
            flags = []
            if a.get("requires_admin"):
                flags.append("需管理员权限（若执行）")
            if a.get("restart_required"):
                flags.append("可能需重启生效")
            flags.append("候选参考")
            suffix = ("（" + "、".join(flags) + "）") if flags else ""
            lines.append(f"- **{_cell(a.get('title'))}**{suffix}")
            if a.get("why"):
                lines.append(f"  - 候选依据：{_cell(a.get('why'))}")
            if a.get("argv"):
                lines.append(f"  - 参考命令（未自动执行，仅供核对）：`{' '.join(str(x) for x in a['argv'])}`")
            gui = a.get("gui") or {}
            if gui.get("url"):
                lines.append(f"  - 官方链接（纯文本参考）：{_cell(gui.get('url'))}")
            if gui.get("uri"):
                lines.append(f"  - 系统设置入口（URI 文本）：`{_cell(gui.get('uri'))}`")
            for step in gui.get("steps") or []:
                lines.append(f"  - 参考步骤：{_cell(step)}")
            for note in a.get("notes") or []:
                lines.append(f"  - 说明：{_cell(note)}")
            for v in a.get("verify") or []:
                lines.append(f"  - 验证方法：{_cell(v)}")
            for r in a.get("rollback") or []:
                lines.append(f"  - 回滚/撤销方式：{_cell(r)}")
            if a.get("manual_reason"):
                lines.append(f"  - 为何需用户现场确认：{_cell(a.get('manual_reason'))}")
        lines.append("")

    _block("命令参考（候选方向，执行前需用户确认）" if zh else "Command references (candidates; user confirmation required)", command_items)
    _block("界面操作参考（供执行 Agent 引导或由用户手动操作）" if zh else "UI operation references (for Agent guidance or manual user action)", gui_items)
    _block("需用户决策或现场确认的事项" if zh else "Items requiring user decision or on-site confirmation", manual_items)

    gate = report.get("restart_gate") or {}
    if gate.get("restart_required"):
        lines.append("### 关于重启的影响与时机" if zh else "### About reboot impact and timing")
        lines.append("")
        lines.append(f"- {_cell(gate.get('gate_message'))}")
        if gate.get("action_ids"):
            lines.append(f"- 关联的候选动作 ID：{_cell('、'.join(gate['action_ids']))}")
        lines.append("- 重启是否执行、何时执行完全由用户决定；记录文件 `pending_reboot.json` 仅用于记录待生效项，不代表脚本会自动重启。" if zh
                     else "- Whether and when to reboot is entirely the user's decision; `pending_reboot.json` only records pending items and never triggers a reboot by itself.")
        lines.append("")

    lines.extend(_md_support(report, lang))
    return lines


def _md_support(report: dict, lang: str) -> list[str]:
    lines: list[str] = []
    zh = str(lang or "zh-CN").lower().startswith("zh")
    bundle = report.get("support_bundle") or {}
    if bundle.get("available"):
        lines.append("### 客服工单材料草案（候选草稿，经用户确认后再提交）" if zh else "### Customer support ticket draft (confirm before submitting)")
        lines.append("")
        lines.append(f"- 工单标题草案：{_cell(bundle.get('ticket_title'))}")
        lines.append("- 工单正文草案（可由执行 Agent 协助润色、用户核对后粘贴提交）：" if zh else "- Draft ticket body (agent may polish, user verifies and submits):")
        lines.append("")
        lines.append("```text")
        lines.append(str(bundle.get("ticket_body") or "").strip())
        lines.append("```")
        lines.append("")
        for att in bundle.get("attachments") or []:
            redaction = "已脱敏" if att.get("redaction_applied") else "未脱敏，外发前请确认"
            lines.append(f"- 参考附件：{_cell(att.get('label'))}（{redaction}）→ {_cell(att.get('path_hint'))}")
        for note in bundle.get("privacy_notes") or []:
            lines.append(f"- 注意：{_cell(note)}")
        lines.append("")
    return lines


def _md_decision(report: dict, lang: str) -> list[str]:
    from scripts.report_telemetry import monitor_markdown
    from scripts.report_context import reference_lines, knowledge_sections, version_markdown
    assessment, plan = report["analysis"], report["repair_plan"]
    english = lang == "en"
    def label(zh, en):
        return en if english else zh

    repair = plan.get("purpose") == "windows_repair"
    task = repair or assessment.get("status") in ("task", "quality")
    preview = plan.get("schema_version") == PLAN_SCHEMA and plan.get("status") not in ("completed", "stopped")
    confidence = assessment.get("confidence", "low")
    if not english:
        confidence = {"high": "高", "medium": "中", "low": "低"}.get(confidence, "低")
    lines = [f"## {label('分析结论', 'Assessment')}", "",
             f"**{_cell(assessment['cause'])}** · {label('把握程度', 'Confidence')} {confidence}", ""]
    if task:
        lines = [f"**{_cell(assessment['cause'])}**", ""]
        if preview and plan.get("purpose") != "diagnosis" and plan["agent"]:
            if preparation := preparation_text(plan["agent"][0], lang):
                lines.extend([_cell(preparation), ""])
    if "incident_choices" in assessment:
        for row in assessment["incident_choices"]:
            lines.append(f"{row['number']}. {_cell(row['local_time'])} · {_cell(row['label'])}")
        return [*lines, "", _cell(assessment["direction"])]
    for name, title in (("basis", label("依据", "Evidence")), ("factors", label("可能诱因", "Contributors")),
                        ("limitations", label("局限", "Limitations"))):
        lines.extend(f"- **{title}**　{_cell(note)}" for note in assessment.get(name) or [])
    if assessment.get("direction") and not (repair and report.get("follow_up")):
        lines.extend(["", _cell(assessment["direction"])])
    from scripts.repair_actions import choices, CARDS
    options = choices(report)
    if options:
        lines.extend(["", "### " + label("可在对话中预览的修复", "Repairs you can preview in chat")])
        lines.extend("- " + CARDS[k][0][int(english)] + " · " + CARDS[k][1][int(english)] for k in options)
    from scripts.report_extras import extra_markdown
    lines.extend(extra_markdown(report, lang))
    lines.extend(monitor_markdown(report, lang))
    for title, note, items in knowledge_sections(report, lang):
        lines.extend(["", "### " + title, "", note, ""])
        lines.extend("- " + _cell(x).replace("`", "") for x in items)
    citations = list(reference_lines(report, lang))
    if citations:
        lines.extend(["", "### " + label("资料时效与适用范围", "Source dates and applicability"), ""])
        lines.extend("- `" + _cell(x).replace("`", "") + "`" for x in citations)
    comparison = report.get("comparison") or {}
    if comparison:
        if comparison.get("versions"):
            lines.extend(version_markdown(comparison["versions"], lang))
        lines.extend(["", "### " + tr(lang, "history.title"), "", _cell(comparison["summary"])])
        lines.extend("- " + _cell(x) for x in comparison["details"] + comparison["limitations"])
    if report.get("follow_up"):
        lines.extend(["", _cell(report["follow_up"]["summary"]), _cell(report["follow_up"]["next_step"])])
    for group, title in (("agent", label("AI 可以帮你做的", "What AI can do for you")),
                         ("manual", label("需要你操作的", "What you need to do"))):
        lines.extend(["", f"## {title}", ""])
        if repair and group == "manual":
            from scripts.repair_actions import player_step
            lines.append(player_step(report, lang))
        elif not plan[group]:
            lines.append(tr(lang, "quality.agent" if group == "agent" and plan.get("purpose") == "quality" else f"player.empty.{group}"))
        for item in plan[group]:
            risk = item["risk"]
            status = item["status"]
            if not english:
                risk = {"low": "低", "medium": "中", "high": "高"}.get(risk, risk)
                status = {"pending": "等待确认" if group == "agent" else "由用户操作",
                          "succeeded": "操作成功", "failed": "执行失败", "blocked": "条件不满足",
                          "skipped": "已跳过", "cancelled": "已取消"}.get(status, status)
            if status in ("approved", "running", "waiting_confirmation"):
                status = tr(lang, "player.status." + status)
            if repair and item.get("repair_state"):
                from scripts.diagnosis_summary import REPAIR_STATES
                status = REPAIR_STATES[item["repair_state"]][int(english)]
            lines.extend([f"### {item['code']}　{_cell(item['title'])} · {status}", "", _cell(item["why"])])
            if preview and group == "agent" and plan.get("purpose") == "diagnosis":
                if preparation := preparation_text(item, lang):
                    lines.append("- " + _cell(preparation))
            if item.get("manual_reason"):
                lines.append(_cell(item["manual_reason"]))
            pending_reboot = item.get("repair_state") == "reboot_pending"
            steps = [item.get("target_summary")] if pending_reboot else item["steps"]
            lines.extend(f"{n}. {_cell(step)}" for n, step in enumerate(steps, 1))
            if item.get("url"):
                lines.append(f"- {label('官方入口', 'Official page')}　`{_cell(item['url'])}`")
            impact = "" if pending_reboot else f" · {_cell(item['impact'])}"
            lines.append(f"- {label('风险', 'Risk')} {risk}{impact}")
            for k, hint in (("verify", label("验证", "Verify")), ("rollback", label("恢复", "Undo"))):
                lines.extend(f"- {hint}　{_cell(v)}" for v in item.get(k) or [])
            if item.get("result"):
                lines.append(f"- **{label('结果', 'Result')}**　{_cell(item['result'])}")
            if (preview and group == "agent" and plan.get("status") == "active"
                    and item["status"] == "waiting_confirmation" and item.get("confirmation_prompt")):
                lines.extend(["", tr(lang, "player.reconfirm") + f" `{_cell(item['confirmation_prompt'])}`"])
            lines.append("")
        if group == "agent" and plan[group] and plan.get("status") == "pending" and plan.get("schema_version") == PLAN_SCHEMA:
            lines.append(label("尚未执行。请回到本轮对话发送", "Nothing has run. Confirm in this chat with")
                         + f" `{plan['approval_prompt']}`")
            if plan.get("approval_example"):
                lines.append(label("也可仅批准指定编号，例如", "To approve only listed IDs, use")
                             + f" `{plan['approval_example']}`")
    if task:
        return lines
    lines.extend(["", "---", "", label("以下是专业参考资料。授权范围以本轮 A 编号为准。",
                                       "Technical details follow. Only the current A items can be approved."), ""])
    return lines


def render_markdown_report(report: dict, links: dict | None = None, lang: str | None = None) -> str:
    """Render the redacted diagnostic report dictionary into Markdown, sectioned in narrative order."""
    links = links or {}
    lines: list[str] = []
    try:
        code = normalize_lang(lang or report.get("lang"))
    except ValueError:
        code = DEFAULT_LANG

    from scripts.report_extras import STANDALONE, TITLES, extra_markdown
    if report.get("mode") in STANDALONE:
        return "\n".join(["# " + TITLES[report["mode"]][code == "en"], *extra_markdown(report, code)]) + "\n"
    if report.get("mode") in ("summary_comparison", "quality_comparison"):
        from scripts.report_context import version_markdown
        return "\n".join(version_markdown(report["comparison"]["versions"], code)) + "\n"
    report = ensure_decision(report, code)
    ce = report.get("crash_evidence") if isinstance(report.get("crash_evidence"), dict) else {}
    cls = report.get("crash_classification") if isinstance(report.get("crash_classification"), dict) else {}
    credit = tr(code, "report.attribution", brand=tr(code, "report.brand"))
    if "incident_choices" in report["analysis"]:
        return "\n".join(["# Nikki Doctor", "", credit, "", *_md_decision(report, code)]) + "\n"
    if report.get("repair_plan", {}).get("purpose") == "windows_repair":
        title = "Windows repair" if code == "en" else "Windows 修复"
        return "\n".join(["# " + title, "", credit, "", *_md_decision(report, code)]) + "\n"
    if report.get("mode") == "feedback":
        return "\n".join(["# " + tr(code, "html.title.feedback"), "", credit, "", *_md_decision(report, code)]) + "\n"
    if report["analysis"].get("status") in ("task", "quality"):
        purpose = report["repair_plan"]["purpose"]
        return "\n".join(["# " + tr(code, "html.title." + purpose), "", credit, "", *_md_decision(report, code)]) + "\n"
    if report["analysis"].get("scope", {}).get("network"):
        return "\n".join(["# " + ("Network diagnosis" if code == "en" else "网络连接排查"), "", credit, "",
                          *_md_decision(report, code), *_md_official_verification(report, code)]) + "\n"
    if report["analysis"].get("scope", {}).get("performance"):
        device = (report.get("device_card") or {}).get("summary_line") or ""
        return "\n".join(["# " + tr(code, "html.title.performance"), "", credit, "", _cell(device), "",
                         *_md_decision(report, code), *_md_official_verification(report, code)]) + "\n"
    lines.append("# Infinity Nikki · Crash assessment and repair plan" if code == "en" else "# 《无限暖暖》PC 闪退诊断与修复方案")
    lines.extend(["", credit, ""])
    lines.append(f"- **生成时间（UTC）**：{_cell(report.get('generated_at_utc'))}")
    lines.append(f"- **Skill 版本 / 运行模式**：{_cell(report.get('skill_version'))} / `{_cell(report.get('mode'))}`")
    lines.append("- **只读诊断**　未修改游戏安装目录内任何文件，未修改系统/页面文件/注册表设置，未清理任何缓存，未加载内核监控驱动，未探测或触碰反作弊。M1 缓存清理能力位于独立脚本 `scripts/clean_cache.py`，本诊断脚本绝不自动调用它。已开启的健康档案单独保存本机脱敏摘要，本次可选择跳过。")
    red_info = report.get("redaction") or {}
    red_state = "已脱敏（分享前请复核）" if red_info.get("applied", True) else "未脱敏（仅限本机调试，请勿外传）"
    lines.append(f"- **隐私脱敏**：{red_state}（Windows 用户名/私人路径、SteamID、邮箱、32 位十六进制账号标识、IP、MAC、GUID、SID、设备序列实例段均已掩码处理）")
    device_card = report.get("device_card") if isinstance(report.get("device_card"), dict) else {}
    if device_card.get("available") and device_card.get("summary_line"):
        # Device facts stay at the top although the device section now follows the conclusion and the
        # evidence chain: anyone pasting the head of the report still carries them along.
        lines.append(f"- **{tr(code, 'card.summary')}**：{_cell(device_card.get('summary_line'))}")
    lines.append("")

    # Sections below are still written in their historical code order; the output order comes
    # from MD_SECTIONS at the bottom of this function.
    parts: dict[str, list[str]] = {}
    parts["header"], lines = lines + _md_decision(report, code), []
    parts["device"] = _md_device_card(report, code)
    parts["official"] = _md_official_verification(report, code)
    parts["triage"] = _md_triage(report, code)

    # =====================================================================
    # top3: Ranked reasons and six-dimension crash classification
    # =====================================================================
    lines.append(_h2("top3", report, code))
    lines.append("")
    lines.append("> 这里汇总所选时间范围内的记录。分数只用于安排核查顺序。请对照本次故障的时间和现场证据。")
    lines.append("")
    lines.append(_h3("top3", report, 1, "六维度崩溃特征分类（基于可提取的崩溃证据评分）"))
    lines.append("")
    dimensions = cls.get("dimensions") or {}
    dim_order = cls.get("dimension_order") or ["gpu_crash", "cache_corruption", "resource_exhaustion", "init_failure", "scene_or_version_issue", "system_policy"]
    if dimensions:
        lines.append("| 崩溃维度 | 英文键 | 得分（0-100） | 信号等级 | 关键匹配信号摘要 |")
        lines.append("|---|---|---:|---|---|")
        for k in dim_order:
            d = dimensions.get(k) or {}
            if not isinstance(d, dict):
                continue
            sigs_brief = "；".join(str(x) for x in (d.get("matched_signals") or [])[:2]) or "—"
            lines.append(
                f"| {_cell(d.get('label'))} | `{_cell(k)}` | {d.get('score', 0)} | {_cell(d.get('level_label') or d.get('level'))} | {_cell(sigs_brief)} |"
            )
        lines.append("")
    leading_label = cls.get("leading_dimension_label") or "无（证据不足不定主维度）"
    lines.append(f"- **全窗口统计的首要维度**：{leading_label}；分类状态：`{_cell(cls.get('classification_status') or 'insufficient_evidence')}`（定维阈值：{_cell(cls.get('threshold_score', 40))} 分）")
    lines.append(f"- **判定说明**：{_cell(cls.get('basis_note') or '未提供分类说明（证据不足时仅参考静态环境，不作主因定案）')}")
    lines.append("")

    top_reasons = [row for row in report.get("top_reasons") or [] if not row.get("is_fallback_assumption")]
    lines.append(_h3("top3", report, 2, "有依据的排查方向（最多三项，待验证）"))
    lines.append("")
    if top_reasons:
        lines.append("| 排名 | 候选方向 | 主维度归属 | 参考置信度 | 依据来源 | 行动分组参考 |")
        lines.append("|---:|---|---|---|---|---|")
        for r in top_reasons:
            level_tag = _LEVEL_DISPLAY.get(r.get("evidence_level"), f"【{_cell(r.get('evidence_level'))}】")
            tier_name = _TIER_NAMES.get(r.get("advice_tier"), _cell(r.get("advice_tier")))
            conf = f"{_cell(r.get('confidence_label') or r.get('confidence'))}（{_cell(r.get('score'))}分）"
            cat_label = (dimensions.get(r.get("primary_category")) or {}).get("label") if isinstance(dimensions.get(r.get("primary_category")), dict) else None
            cat_disp = f"{cat_label} (`{_cell(r.get('primary_category'))}`)" if cat_label else f"`{_cell(r.get('primary_category') or 'environment')}`"
            lines.append(f"| {r.get('rank', '')} | {_cell(r.get('title'))} | {cat_disp} | {conf} | {level_tag} | {tier_name} |")
        lines.append("")
        for r in top_reasons:
            level_tag = _LEVEL_DISPLAY.get(r.get("evidence_level"), "")
            lines.append(f"#### {r.get('rank', '')}. {_cell(r.get('title'))} {level_tag}")
            lines.append("")
            lines.append("**依据摘录**")
            for ev in r.get("evidence") or []:
                lines.append(f"- {ev}")
            lines.append("")
            if not r.get("actions"):
                continue
            lines.append("**历史窗口的参考方向，执行以本轮清单为准**")
            for idx, act in enumerate(r.get("actions") or [], start=1):
                lines.append(f"{idx}. {act}")
            lines.append("")
    else:
        lines.append(tr(code, "html.top3.empty"))
        lines.append("")

    parts["top3"], lines = lines, []

    # =====================================================================
    # advice: Three-tier advice + M1 guide cards + official link index
    # =====================================================================
    lines.append(_h2("advice", report, code))
    lines.append("")
    advice = report.get("advice_summary") or {}

    lines.append(_h3("advice", report, 1, "历史与环境线索的补充参考"))
    lines.append("")
    lines.append("**1) 低风险手动对照参考（以本轮 U 编号为准）**")
    immediate = advice.get("immediate") or []
    if immediate:
        for a in immediate:
            lines.append(f"- {a}")
    else:
        lines.append("- 暂无优先操作。请核对最近一次闪退时间与报错。")
    lines.append("")

    lines.append("**2) 需确认（涉及缓存清理或文件校验，诊断脚本不自动执行）**")
    for a in advice.get("needs_confirmation") or ["暂无相关建议。"]:
        lines.append(f"- {a}")
    lines.append("")

    lines.append("**3) 需官方处理与官方入口指引**")
    for a in advice.get("official") or []:
        lines.append(f"- {a}")
    lines.append("")

    lines.append(_h3("advice", report, 2, "M1 官方路径与缓存安全引导步骤卡（按当前证据相关度排序）"))
    lines.append("")
    guide_cards = report.get("guide_cards") or []
    if guide_cards:
        lines.extend(render_guide_cards_markdown(guide_cards))
    else:
        lines.append("- 引导步骤卡未生成或探针降级，请直接参考下方官方资源索引与 Steam 验证完整性路径。")
        lines.append("")

    lines.append(_h3("advice", report, 3, "官方资源与 URI 索引（全部来自已核实白名单）"))
    lines.append("")
    lines.append("| 官方资源 | 链接 / URI 文本 |")
    lines.append("|---|---|")
    for _k, item in links.items():
        if isinstance(item, dict) and item.get("url"):
            label = item.get("label", _k)
            url = str(item["url"])
            url_cell = _render_url_text(url, item.get("scheme_type"))
            lines.append(f"| {_cell(label)} | {url_cell} |")
    lines.append("")
    lines.append("> **游戏私有缓存**  手动修改 `PSOVersion.ini`、设置只读属性或删除 `PaperBin` 可能引起重复编译或文件校验异常。本节列出目录和文件元数据。配置检查可另行读取 `PreCompiledPSOVersion`，不会更改文件或属性。")
    lines.append("")

    parts["advice"], lines = lines, []

    # =====================================================================
    # env: Environment details (M0 compatible)
    # =====================================================================
    lines.append(_h2("env", report, code))
    lines.append("")
    lines.extend(_md_runtime_libs(report, code))
    lines.append("")
    lines.extend(_md_overlay_windows(report, code))
    lines.append("")
    lines.extend(_md_deep(report, code))
    lines.append("")
    lines.append("")

    gd = report.get("game_discovery") or {}
    storage = report.get("storage") or {}
    pa = storage.get("path_analysis") or {}
    lines.append(_h3("env", report, 1, "游戏路径与 ASCII 检查"))
    lines.append("")
    lines.append("| 检查项 | 结果 |")
    lines.append("|---|---|")
    lines.append(f"| 是否定位到游戏 | {_yes_no(gd.get('found'), '已定位', '未自动定位到')} |")
    lines.append(f"| 定位来源 | {_SOURCE_DISPLAY.get(gd.get('source'), _cell(gd.get('source')))} |")
    lines.append(f"| 游戏安装路径（脱敏） | `{_cell(gd.get('install_dir') or storage.get('install_dir'))}` |")
    if pa:
        ascii_ok = pa.get("is_ascii")
        ascii_desc = "通过（纯 ASCII 字符）" if ascii_ok else f"未通过（含 {_cell(pa.get('non_ascii_count'))} 个非 ASCII 字符，其中中文字符 {_cell(pa.get('cjk_char_count'))} 个）"
        lines.append(f"| 路径是否为 ASCII | {ascii_desc} |")
        if pa.get("special_chars_found"):
            lines.append(f"| 特殊字符提示 | 检测到需留意的非标准字符：`{_cell(' '.join(str(x) for x in pa.get('special_chars_found')[:10]))}` |")
    lines.append(f"| 识别到的 Steam 库数量 | {_cell(len(gd.get('steam_libraries') or []))} 个 |")
    for note in gd.get("notes") or []:
        lines.append(f"| 路径说明 | {_cell(note)} |")
    lines.append("")

    lines.append(_h3("env", report, 2, "磁盘空间与介质检查（官方建议预留 ≥60 GB，推荐 SSD）"))
    lines.append("")
    lines.append("| 检查项 | 结果 |")
    lines.append("|---|---|")
    lines.append(f"| 游戏盘盘符 | `{_cell(storage.get('drive'))}`（文件系统：{_cell(storage.get('file_system'))}） |")
    lines.append(f"| 可用空间 / 总空间 | {_fmt_gb(storage.get('free_gb'))} / {_fmt_gb(storage.get('total_gb'))} |")
    lines.append(f"| 60 GB 预留核对 | {_yes_no(storage.get('meets_60gb_recommendation'), '达标（≥60 GB）', '不足（低于官方建议）')} |")
    lines.append(f"| 硬盘介质类型 | {_MEDIA_DISPLAY.get(storage.get('media_type'), _cell(storage.get('media_type')))} |")
    if storage.get("reason"):
        lines.append(f"| 备注 | {_cell(storage.get('reason'))} |")
    lines.append("")

    gpu = report.get("gpu") or {}
    lines.append(_h3("env", report, 3, "显卡与驱动信息（只读 WMI）"))
    lines.append("")
    lines.append(f"- 是否检测到独立显卡：**{_yes_no(gpu.get('has_discrete_gpu'))}**；物理适配器数量：{_cell(gpu.get('physical_adapter_count'))}；虚拟/远程显示适配器数量：{_cell(gpu.get('virtual_adapter_count'))}（已单独归类，不误判为独显）。")
    prefs = gpu.get("user_gpu_preference") or {}
    lines.append(f"- Windows 按应用图形偏好是否显式设为‘高性能’：{_yes_no(prefs.get('explicit_high_performance_found'))}（{_cell(prefs.get('note'))}）")
    lines.append("")
    adapters = gpu.get("adapters") or []
    if adapters:
        lines.append("| 显卡名称 | 分类 | 厂商 | 驱动版本 | 驱动日期（距今） |")
        lines.append("|---|---|---|---|---|")
        for a in adapters:
            kind_disp = _KIND_DISPLAY.get(a.get("gpu_kind"), _cell(a.get("gpu_kind")))
            date_disp = a.get("driver_date") or "—"
            if a.get("driver_age_days") is not None:
                date_disp = f"{date_disp}（约 {a['driver_age_days']} 天前）"
            lines.append(f"| {_cell(a.get('name'))} | {kind_disp} | {_cell(a.get('vendor'))} | `{_cell(a.get('driver_version'))}` | {_cell(date_disp)} |")
        lines.append("")
    notes_gpu = [a.get("wmi_adapter_ram_capped_note") for a in adapters if a.get("wmi_adapter_ram_capped_note")]
    if notes_gpu:
        lines.append(f"- 显存字段说明：{_cell(notes_gpu[0])}（驱动新旧请结合厂商官网核对，不依赖 Windows 更新判断）")
        lines.append("")

    system = report.get("system") or {}
    pf = system.get("pagefile") or {}
    lines.append(_h3("env", report, 4, "系统内存与页面文件状态"))
    lines.append("")
    lines.append("| 检查项 | 结果 |")
    lines.append("|---|---|")
    lines.append(f"| 操作系统 | {_cell(system.get('os_caption'))}（Build {_cell(system.get('os_build'))}，{_cell(system.get('os_architecture'))}） |")
    lines.append(f"| 物理内存（总量 / 当前可用） | {_fmt_gb(system.get('total_ram_gb'))} / {_fmt_gb(system.get('free_ram_gb'))}（门槛见设备对照表） |")
    lines.append(f"| 页面文件策略 | {_POLICY_DISPLAY.get(pf.get('policy'), _cell(pf.get('policy')))} |")
    lines.append(f"| 当前分页文件已分配总量 | {_fmt_mb(pf.get('allocated_total_mb'))} |")
    lines.append(f"| 分页文件当前使用 / 峰值使用 | {_fmt_mb(pf.get('current_usage_mb'))} / {_fmt_mb(pf.get('peak_usage_mb'))} |")
    lines.append(f"| 手动配置最大上限合计 | {_fmt_mb(pf.get('configured_max_total_mb'))} |")
    lines.append("")
    lines.append("> 提示：页面文件仅做状态展示与建议。调整请由你自行在 Windows 系统设置中完成，本工具不代写注册表或系统策略。")
    lines.append("")

    procs = report.get("processes") or {}
    usage = report.get("gpu_usage") if isinstance(report.get("gpu_usage"), dict) else {}
    if usage:
        lines.append(_h3("env", report, 5, "当前 GPU 占用（单次只读采样）"))
        lines.append("")
        if not usage.get("available"):
            lines.append(f"- 本次未取得 GPU 占用数据：{_cell(usage.get('reason') or '未执行')}")
            lines.append(f"- {_cell(usage.get('note') or '')}")
        else:
            lines.append(f"- **采样说明**：{_cell(usage.get('sample_window') or '单次瞬时采样')}；后台争用判定阈值 {_cell(usage.get('contention_threshold'))}%")
            top = usage.get("top") or []
            if top:
                lines.append("")
                lines.append("| 进程 | 占用（单次采样） | 引擎数 | 是否游戏本体 |")
                lines.append("|---|---:|---:|---|")
                for item in top:
                    if not isinstance(item, dict):
                        continue
                    lines.append(
                        f"| {_cell(item.get('process'))} | {_cell(item.get('utilization'))}% | "
                        f"{_cell(item.get('engine_count'))} | {_yes_no(item.get('is_game'))} |"
                    )
            if usage.get("contention_detected"):
                names = "、".join(_cell(i.get("process")) for i in usage.get("background_consumers") or [] if isinstance(i, dict))
                lines.append("")
                lines.append(f"- **检测到后台 3D 占用**：{names}（仅需在崩溃时对照退出，不必永久卸载）")
            else:
                lines.append("")
                lines.append("- 采样时未见明显的后台显卡争用。")
            lines.append(f"- {_cell(usage.get('note') or '')}")
        lines.append("")

    policy = report.get("system_policy") if isinstance(report.get("system_policy"), dict) else {}
    if policy.get("checks"):
        lines.append(_h3("env", report, 6, "系统与驱动策略（只读检查，未修改任何设置）"))
        lines.append("")
        lines.append("| 检查项 | 读取状态 | 当前值 | 说明 |")
        lines.append("|---|---|---|---|")
        for chk in policy.get("checks") or []:
            if not isinstance(chk, dict):
                continue
            value = chk.get("value")
            value_txt = "—" if value in (None, {}, "") else str(value)
            lines.append(
                f"| {_cell(chk.get('name'))} | {_cell(chk.get('status'))} | {_cell(value_txt)} | {_cell(chk.get('note'))} |"
            )
        lines.append("")
        findings = policy.get("findings") or []
        if findings:
            lines.append("**配置层面的风险项（不等于根因，按严重程度排序）**")
            lines.append("")
            for f in findings:
                if not isinstance(f, dict):
                    continue
                lines.append(f"- 【{_cell(f.get('severity'))}／{_cell(f.get('evidence_level'))}】{_cell(f.get('label'))}：{_cell(f.get('detail'))}")
        else:
            lines.append("- 未发现 TDR / 页面文件 / 显卡首选项层面的异常配置。")
        lines.append("")
        lines.append(f"> {_cell(policy.get('note'))}")
        lines.append("")

    lines.append(_h3("env", report, 7, "覆盖层与后台监控进程（只读进程名匹配）"))
    lines.append("")
    proc_items = procs.get("items") or []
    if proc_items:
        lines.append("| 匹配进程名（白名单前端） | 类别 | 运行实例数 | 依据来源 | 建议 |")
        lines.append("|---|---|---:|---|---|")
        for p in proc_items:
            pnames = "、".join(f"`{_cell(n)}`" for n in (p.get("process_names") or []))
            lines.append(f"| {pnames} | {_cell(p.get('category'))} | {_cell(p.get('instance_count'))} | 【{_cell(p.get('evidence_level'))}】 | {_cell(p.get('advice'))} |")
        lines.append("")
    else:
        lines.append(f"未在 {_cell(procs.get('scanned_process_count'))} 个运行进程中命中白名单内的覆盖层/监控叠加前端。")
        lines.append("")
    if procs.get("note"):
        lines.append(f"- {_cell(procs.get('note'))}")
        lines.append("")

    parts["env"], lines = lines, []

    # =====================================================================
    # shader_cache: General shader caches LIST + M1 Dry-Run entry
    # =====================================================================
    lines.append(_h2("shader_cache", report, code))
    lines.append("")
    caches = report.get("shader_caches") or []
    lines.append("| 厂商/分组 | 缓存项 | 脱敏路径 | 是否存在 | 文件数 | 总体积 | 最近修改时间(UTC) | 扫描状态 |")
    lines.append("|---|---|---|---|---:|---:|---|---|")
    for c in caches:
        status_txt = c.get("status") or "unknown"
        if c.get("skipped_links"):
            status_txt += f"（跳过链接 {c['skipped_links']}）"
        lines.append(
            f"| {_cell(c.get('vendor_group'))} | {_cell(c.get('name'))} | `{_cell(c.get('path'))}` | "
            f"{_yes_no(c.get('exists'), '存在', '不存在')} | {c.get('file_count', 0)} | {_cell(c.get('total_mb'))} MB | "
            f"{_cell(c.get('latest_mtime_utc'))} | {_cell(status_txt)} |"
        )
    existing_bytes = sum(int(c.get("total_bytes") or 0) for c in caches if c.get("exists"))
    total_gb = round(existing_bytes / (1024 ** 3), 3)
    lines.append("")
    lines.append(f"- **通用缓存合计占用（仅已存在项）**：约 {total_gb} GB（本诊断报告仅做只读 LIST，未做任何清理）。")
    lines.append("- 扫描安全约束：遇到符号链接、Junction/Reparse Point 一律跳过不跟随；遇到权限不足目录记录后继续；单目录超过条目或时间预算时截断并标记 `truncated`。")
    lines.append("")
    lines.append(_h3("shader_cache", report, 1, "M1 安全清理入口（Dry-Run 零写预览，需你显式确认后才可执行）"))
    lines.append("")
    lines.append("- **M1 已实现（独立于诊断脚本）**：`scripts/clean_cache.py` 提供 `plan`（Dry-Run 预览）、`apply`（先备份双向哈希校验再清理）、`verify`（只读校验备份）、`rollback`（纯增量恢复）四个子命令。上方诊断报告本身不会调用它。")
    cache = next((row for row in report["repair_plan"]["agent"] if row["id"] == "cache_clean"), {})
    if cache.get("targets"):
        lines.append(f"- **预览范围**　`python -B scripts/clean_cache.py plan --targets {','.join(cache['targets'])}`。仅在确认本次范围后查看。")
    else:
        lines.append("- `clean_cache.py plan` 仅用于独立预览，须先明确目录。当前诊断未列出缓存清理项。")
    lines.append("- **M1 白名单边界**：仅包含 `%LOCALAPPDATA%` 下 7 个通用着色器缓存目录（`D3DSCache`、`NVIDIA/DXCache`、`NVIDIA/VkCache`、`NVIDIA/GLCache`、`AMD/DXCache`、`AMD/GLCache`、`Intel/ShaderCache`）。**绝不包含** Steam `steamapps` 下的任何目录（Steam 着色器缓存列表仅展示，清理交由 Steam 自身管理）、游戏目录任何文件、`PSOVersion.ini`、`PaperBin`、`*.upipelinecache` 或反作弊目录。`ProgramData` 下的 `NV_Cache`、UE 的 `DerivedDataCache`、各 Steam 库的 `shadercache` 只做只读列出，不在清理范围。")
    lines.append("- **二次确认与安全闭环**：`apply` 必须同时提供你审阅计划后取得的 `--confirm-token`（`CLEAN-` 令牌）与位于游戏目录外的已存在 `--backup-dir`；备份未通过源/副本 SHA-256 双向校验绝不删除任何源文件；删除中途异常会自动触发备份回滚；回滚同样需先无令牌预览再凭 `RESTORE-` 令牌执行，且回滚只补缺失、绝不覆盖不同内容文件。")
    lines.append("")

    parts["shader_cache"], lines = lines, []

    # =====================================================================
    # config: Game private cache metadata
    # =====================================================================
    lines.append(_h2("config", report, code))
    lines.append("")
    lines.extend(_md_game_config(report, code))
    lines.append("")
    lines.append("")
    lines.append("> M3 起本节在上方元数据之外，另以**只读方式**解析 `PSOVersion.ini` / `GameUserSettings.ini` 的白名单键（如上文所示）；**仍不修改任何文件、不修改只读属性、不回显白名单外内容，不清理 `PaperBin` 或 `*.upipelinecache`**。")
    lines.append("")
    layout = report.get("game_layout") or {}
    if layout.get("available") and layout.get("saved_dirs"):
        lines.append(f"- {_cell(layout.get('note'))}")
        for sd in layout.get("saved_dirs") or []:
            lines.append("")
            lines.append(f"**{_cell(sd.get('location_label'))}**（路径：`{_cell(sd.get('path'))}`）")
            lines.append("")
            lines.append("| 私有项 | 是否存在 | 体积/统计 | 最近修改时间(UTC) | 说明 |")
            lines.append("|---|---|---|---|---|")
            pso = sd.get("PSOVersion_ini") or {}
            lines.append(f"| `PSOVersion.ini` | {_yes_no(pso.get('exists'), '存在', '不存在')} | {_cell(pso.get('size_bytes'))} 字节 | {_cell(pso.get('mtime_utc'))} | 未读取文件内容，未改属性 |")
            pb = sd.get("PaperBin") or {}
            lines.append(f"| `PaperBin` | {_yes_no(pb.get('exists'), '存在', '不存在')} | {_cell(pb.get('file_count'))} 个文件，约 {_cell(pb.get('total_mb'))} MB | {_cell(pb.get('latest_mtime_utc'))} | 仅统计，不清理、不改写 |")
            lines.append(f"| `*.upipelinecache`（顶层） | {_yes_no((sd.get('upipelinecache_count') or 0) > 0, '存在', '未检出')} | {sd.get('upipelinecache_count', 0)} 个文件，共 {sd.get('upipelinecache_total_bytes', 0)} 字节 | — | 仅统计顶层匹配文件元数据 |")
        lines.append("")
    else:
        lines.append(f"- 未展示私有缓存明细：{_cell(layout.get('reason') or '未发现已存在的 Saved 目录')}。")
        if layout.get("note"):
            lines.append(f"- {_cell(layout.get('note'))}")
        lines.append("")

    parts["config"], lines = lines, []

    # =====================================================================
    # evidence: M2 crash evidence correlation
    # =====================================================================
    lines.append(_h2("evidence", report, code))
    lines.append("")
    ss = ce.get("sources_summary") or {}
    ue_s = ss.get("ue_logs") or {}
    crc_s = ss.get("crash_contexts") or {}
    wer_s = ss.get("wer") or {}
    ev_s = ss.get("event_log") or {}
    input_info = report.get("input") or {}

    lines.append(_h3("evidence", report, 1, "四类证据来源扫描摘要"))
    lines.append("")
    lines.append("| 证据来源 | 扫描规模 | 有效/保留量 | 无关过滤 / 拒绝计数 | 关键状态说明 |")
    lines.append("|---|---|---|---|---|")
    ue_note = f"状态 {ue_s.get('status') or '—'}；脱敏路径仅保留来源标签"
    if ue_s.get("obfuscated_log_observed"):
        ue_note = f"检测到 _XYP_ 私有编码日志（编码行占比约 {ue_s.get('obfuscated_line_ratio', 0)}）。工具不解密，仅分析可读行和其他来源的记录。"
    lines.append(
        f"| UE 运行日志（Saved/Logs 首 64KiB+尾 512KiB 有界窗口{'+ --log-path' if input_info.get('extra_log_path_supplied') else ''}） | "
        f"扫描 {_cell(ue_s.get('files_scanned', 0))} 个文件 | 含崩溃特征文件 {_cell(ue_s.get('files_with_crash', 0))} 个 | — | {_cell(ue_note)} |"
    )
    lines.append(
        f"| CrashContext.runtime-xml | 解析白名单上下文 {_cell(crc_s.get('context_count', 0))} 份 | 可用：{_yes_no(crc_s.get('available'), '是', '否')} | 拒绝不安全/超限/畸形 XML {_cell(crc_s.get('rejected_unsafe_xml', 0))} 份 | "
        f"记录了 {_cell(crc_s.get('dumps_metadata_count', 0))} 个 `.dmp` 文件的元数据。结构检查另列，不读取转储内存 |"
    )
    lines.append(
        f"| WER Report.wer | 读取报告 {_cell(wer_s.get('reports_scanned', 0))} 份（状态 {_cell(wer_s.get('status') or '—')}） | 相关报告 {_cell(wer_s.get('relevant_reports', 0))} 份（AppCrash {_cell(wer_s.get('appcrash_count', 0))}、LiveKernel {_cell(wer_s.get('livekernel_count', 0))}） | "
        f"过滤无关软件报告 {_cell(wer_s.get('filtered_unrelated_count', 0))} 份；权限拒绝目录 {_cell(wer_s.get('permission_denied_count', 0))} 个 | 仅保留 AppCrash 与 LiveKernel 0x141/0x117 相关项，无关软件名称不输出 |"
    )
    lines.append(
        f"| Windows 事件日志 | 查询窗口 {_cell(ev_s.get('window_days', input_info.get('crash_days', 7)))} 天，原始候选 {_cell(ev_s.get('events_scanned_raw', 0))} 条（查询成功：{_yes_no(ev_s.get('query_ok'), '是', '否')}） | 相关事件 {_cell(ev_s.get('relevant_events', 0))} 条 | 过滤无关项 {_cell(ev_s.get('filtered_unrelated_count', 0))} 条 | "
        f"Kernel-Power 41 上下文事件 {_cell(ev_s.get('kernel_power_41_count', 0))} 条（仅作断电/硬重启背景，**不单独定因**） |"
    )
    lines.append("")

    # Runtime adapter & driver comparison + memory budget
    lines.append(_h3("evidence", report, 2, "崩溃时运行时显卡/驱动与显存预算对照"))
    lines.append("")
    ad_rt = ce.get("adapter_runtime_info") or {}
    drv_cmp = ce.get("driver_comparison") or {}
    mb = ce.get("memory_budget")
    lines.append("| 对照项 | 值 |")
    lines.append("|---|---|")
    lines.append(f"| 日志/上下文中的显卡型号 | {_cell(ad_rt.get('name') or '未获取')} |")
    lines.append(f"| 日志/上下文中的驱动版本（内部 / 对外统一版本） | `{_cell(ad_rt.get('driver_version_internal'))}` / `{_cell(ad_rt.get('driver_version_unified'))}` |")
    lines.append(f"| 当前 WMI 显卡驱动版本 | `{_cell(drv_cmp.get('current_wmi_driver_version'))}` |")
    lines.append(f"| 自日志记录以来驱动版本是否变更 | {_yes_no(ce.get('driver_changed_since_log', drv_cmp.get('driver_changed_since_log')), '是（版本不符）', '否（版本相符）')} |")
    lines.append(f"| 比对口径说明 | {_cell(drv_cmp.get('note') or '版本号比对仅反映版本变化，不代表驱动安装日期')} |")
    if isinstance(mb, dict) and mb:
        lines.append(f"| 显存预算快照（来自 UE 日志） | `{_cell(_short_json(mb, 260))}` |")
    lines.append(f"| 是否触发显存压力规则（vram_over_subscription，不代表发生了换页） | {_yes_no(ce.get('vram_over_subscription'), '是', '否') if ce.get('vram_over_subscription') is not None else '未观测到足够样本'} |")
    lines.append("")

    # CrashContext structured insights (aggregates, RHI, memory)
    cci = ce.get("crash_context_insights") or {}
    if cci:
        lines.append(_h3("evidence", report, 3, "CrashContext 聚合洞察（严格白名单字段）"))
        lines.append("")
        rrange = cci.get("occurred_range") or {}
        if isinstance(rrange, dict):
            range_txt = f"{rrange.get('start_utc') or rrange.get('first_utc') or '—'} 至 {rrange.get('end_utc') or rrange.get('last_utc') or '—'}"
        else:
            range_txt = str(rrange or "—")
        lines.append(f"- **有效 CrashContext 数量**：{_cell(cci.get('context_count', 0))}；时间跨度（UTC）：{_cell(range_txt)}；引擎版本：`{_cell(cci.get('engine_version'))}`；构建版本：`{_cell(cci.get('build_version'))}`")
        rhi_sum = cci.get("rhi_summary") or {}
        if isinstance(rhi_sum, dict) and rhi_sum:
            fl_seen = rhi_sum.get("feature_levels_seen") or []
            drv_list = rhi_sum.get("distinct_user_driver_versions_chronological") or []
            lines.append(f"- **崩溃时图形特性级别（FeatureLevel）**：{_cell('、'.join(str(x) for x in fl_seen) or '未记录')}")
            lines.append(f"- **崩溃时记录的用户态驱动版本序列（按时间）**：{_cell('、'.join(str(x) for x in drv_list) or '未记录')}")
            if rhi_sum.get("multi_driver_recurrence"):
                lines.append("- **跨驱动复现信号**：多次崩溃横跨多个不同驱动版本仍出现（`multi_driver_recurrence=True`），提示不宜将根因简单归结为单一驱动版本，建议同步排查内存压力、叠加软件或游戏版本因素。")
            if fl_seen and not any("SM6" in str(x) or "Ray" in str(x) for x in fl_seen):
                lines.append("- **光追关联诚实提示**：CrashContext 中记录的 FeatureLevel 未包含光追/SM6 典型特征（例如仅见 `SM5`），因此在缺乏光追报错或用户开启光追线索时，不将“开启光追”直接推为第一主因。")
        agg = cci.get("aggregates") or {}
        if isinstance(agg, dict) and agg:
            lines.append("")
            lines.append("| 聚合指标 | 统计值 |")
            lines.append("|---|---|")
            for ak, av in agg.items():
                if isinstance(av, (dict, list)):
                    av_txt = _short_json(av, 200)
                else:
                    av_txt = str(av)
                lines.append(f"| `{_cell(ak)}` | {_cell(av_txt)} |")
        if cci.get("obfuscation_note"):
            lines.append("")
            lines.append(f"> 日志封装说明：{_cell(cci.get('obfuscation_note'))}")
        lines.append("")

    # Matched signature clusters & excerpts
    lines.append(_h3("evidence", report, 4, "归并崩溃签名簇与脱敏摘录"))
    lines.append("")
    sigs = ce.get("signatures") or []
    lines.append(f"- 是否捕获到可用于归因的典型崩溃签名：`{_yes_no(ce.get('evidence_available'), '是', '否')}`（跨源/多次印证签名组数：{_cell(ce.get('corroborated_signature_count', 0))}；关联时间窗：±{_cell(ce.get('window_minutes', 10))} 分钟）")
    hint_tags = ce.get("symptom_hints_matched") or []
    if hint_tags:
        tag_labels = "、".join(f"`{_cell(h.get('tag'))}`（{_cell(h.get('label'))}）" for h in hint_tags if isinstance(h, dict))
        lines.append(f"- 症状提示映射标签（**仅输出预置标签，不回显你的原始输入文本**）：{tag_labels}")
    lines.append("")
    if sigs:
        lines.append("| 分类 | 签名规则 ID / 标题 | 依据来源 | 总命中次数 | 来源类型 | 跨源/多次印证 | 首次 / 最近时间(UTC) |")
        lines.append("|---|---|---|---:|---|---|---|")
        for s in sigs:
            level_tag = _LEVEL_DISPLAY.get(s.get("evidence_level"), f"【{_cell(s.get('evidence_level'))}】")
            stypes = "、".join(_SOURCE_TYPE_NAMES.get(st, str(st)) for st in (s.get("source_types") or []))
            lines.append(
                f"| `{_cell(s.get('category'))}` | `{_cell(s.get('rule_id'))}` {_cell(s.get('title'))} | {level_tag} | {s.get('total_count', 0)} | "
                f"{_cell(stypes)} | {_yes_no(s.get('corroborated'))} | {_cell(s.get('first_seen_utc'))} ~ {_cell(s.get('last_seen_utc'))} |"
            )
        lines.append("")
        for s in sigs[:12]:
            lines.append(f"- **签名摘录（`{_cell(s.get('rule_id'))}`，已经过脱敏，最多展示 3 条）**：")
            for ex in (s.get("excerpts") or [])[:3]:
                ex_clean = str(ex).replace("\r", " ").replace("\n", " ").strip()
                lines.append(f"  - `{ex_clean[:320]}`")
        lines.append("")
    else:
        lines.append("- 未从可解析来源中归并出典型崩溃签名簇。可能原因：崩溃未生成日志/转储记录、日志已被轮转覆盖、游戏日志正文为私有编码封装，或仅存在上下文级事件（如 Kernel-Power 41）。")
        lines.append("")

    # Context summaries (top_modules, memory_stats)
    ctx_summ = ce.get("context_excerpts_summary") or []
    if ctx_summ:
        lines.append(_h3("evidence", report, 5, "CrashContext 逐份白名单摘要（仅错误摘要、模块偏移与内存统计）"))
        lines.append("")
        for idx, c in enumerate(ctx_summ, start=1):
            if not isinstance(c, dict):
                continue
            lines.append(f"- **上下文 {idx}**（`{_cell(c.get('crash_type'))}`，UTC `{_cell(c.get('occurred_at_utc'))}`，启动后 {_cell(c.get('seconds_since_start'))} 秒）：")
            if c.get("error_summary"):
                lines.append(f"  - 错误摘要：`{str(c['error_summary']).replace(chr(10), ' ')[:240]}`")
            tm = c.get("top_modules") or []
            if tm:
                lines.append(f"  - 栈顶模块/偏移：`{_cell('、'.join(str(x) for x in tm[:6]))}`")
            if c.get("memory_stats"):
                lines.append(f"  - 崩溃时内存统计：`{_cell(_short_json(c.get('memory_stats'), 220))}`")
            if c.get("rhi"):
                lines.append(f"  - RHI 信息：`{_cell(_short_json(c.get('rhi'), 220))}`")
        lines.append("")

    # Dump structure is the tail of the crash-evidence section.
    lines.extend(_md_dump_structure(report, code))
    lines.append("")
    parts["evidence"], lines = lines, []

    # =====================================================================
    # official_stance: Versioned official stance + timeline/clusters
    # =====================================================================
    lines.append(_h2("official_stance", report, code))
    lines.append("")
    lines.append(_h3("official_stance", report, 1, "版本与场景适用范围"))
    lines.append("")
    matches = (report.get("knowledge") or {}).get("versions") or []
    if matches:
        lines.append("- " + ("See the matching release notes above. Check the exact trigger and date." if code == "en" else
                            "请在上方相关版本公告中核对具体操作和日期。公告不能单独确定故障原因。"))
    else:
        lines.append("- " + ("No applicable release notes found. Other issues may exist." if code == "en" else
                            "当前资料未匹配到适用的版本公告，仍可能存在未收录问题。"))
    lines.append("")
    # The bilingual decision section already groups matching release notes
    # and historical keyword hits. Keep only the reference index below.
    lines.append(_h3("official_stance", report, 2, "其他内置历史资料（仅供查阅）"))
    lines.append("")
    listed = {x["id"] for x in (report.get("knowledge") or {}).get("versions", [])}
    listed.update(x.get("issue_id") for x in ce.get("official_issue_matches") or [] if x.get("title"))
    kb = [x for x in report.get("official_known_issues") or [] if x.get("issue_id") not in listed]
    if kb:
        lines.append("| 编号 | 游戏版本 | 官方条目 | 口径状态（status） | 官方标注修复版本 | 参考链接键 |")
        lines.append("|---|---|---|---|---|---|")
        for it in kb:
            st = it.get("status")
            st_desc = "`fixed_in_version_notes`（官方版本说明已列修复）" if st == "fixed_in_version_notes" else "`acknowledged_in_statement`（官方说明提及，**不代表已给出修复版本**）"
            fv = it.get("fixed_in_version")
            lines.append(
                f"| `{_cell(it.get('issue_id'))}` | {_cell(it.get('game_version'))} | {_cell(it.get('title'))} | {st_desc} | {_cell(fv if fv is not None else '无（原文未标修复版本）')} | `{_cell(it.get('source_link_key'))}` |"
            )
        lines.append("")

    lines.append(_h3("official_stance", report, 3, "崩溃时间线聚合簇与统一时间线（UTC）"))
    lines.append("")
    clusters = ce.get("clusters") or []
    lines.append("**时间窗聚合簇（相邻事件间隔 ≤ 窗口分钟数即归为同一簇）**")
    lines.append("")
    if clusters:
        lines.append("| 簇起始 (UTC) | 簇结束 (UTC) | 事件条数 | 来源类型 | 是否跨源 |")
        lines.append("|---|---|---:|---|---|")
        for c in clusters:
            sk = "、".join(str(x) for x in (c.get("source_kinds") or []))
            lines.append(f"| {_cell(c.get('start_utc'))} | {_cell(c.get('end_utc'))} | {c.get('event_count', 0)} | {_cell(sk)} | {_yes_no(c.get('cross_source'))} |")
        lines.append("")
    else:
        lines.append("- 暂无可聚合的带时间戳崩溃事件点。")
        lines.append("")

    timeline = ce.get("timeline") or []
    lines.append("**关键时间线节点（按时间先后排序，最多展示最近 24 个去重节点）**")
    lines.append("")
    if timeline:
        lines.append("| 时间 (UTC) | 来源类型 | 摘要 |")
        lines.append("|---|---|---|")
        for t in timeline:
            lines.append(f"| {_cell(t.get('time_utc'))} | `{_cell(t.get('kind'))}` | {_cell(t.get('summary'))} |")
        lines.append("")
    else:
        lines.append("- 暂无可展示的时间线节点（未捕获带时间戳的崩溃事件）。")
        lines.append("")

    pn_notes = ce.get("privacy_and_time_notes") or []
    if pn_notes:
        lines.append("**时间与隐私口径说明**")
        for n in pn_notes:
            lines.append(f"- {_cell(n)}")
        lines.append("")

    parts["official_stance"], lines = lines, []
    parts["actions"] = _md_actions(report, code)
    if not parts["actions"]:
        parts["advice"].extend(_md_support(report, code))

    # =====================================================================
    # audit: Probe audit, evidence legend & compliance
    # =====================================================================
    lines.append(_h2("audit", report, code))
    lines.append("")
    lines.append(_h3("audit", report, 1, "探针执行审计表"))
    lines.append("")
    lines.append("| 探针名称 | 状态 | 耗时 (ms) | 备注（已脱敏） |")
    lines.append("|---|---|---:|---|")
    for p in report.get("probes") or []:
        lines.append(f"| `{_cell(p.get('name'))}` | {_cell(p.get('status'))} | {_cell(p.get('elapsed_ms'))} | {_cell(p.get('note'))} |")
    lines.append("")
    scope = report.get("scope_notice") or {}
    lines.append(_h3("audit", report, 2, "M1+M2 能力边界说明"))
    lines.append(f"- 已覆盖：{_cell(scope.get('covered'))}")
    lines.append(f"- 未覆盖：{_cell(scope.get('not_covered'))}")
    wp = report.get("write_policy") or {}
    lines.append(f"- 写操作策略：默认零写入（`default_zero_write={str(wp.get('default_zero_write', True)).lower()}`，缓存未清理 `caches_cleaned={str(wp.get('caches_cleaned', False)).lower()}`，游戏目录未改动 `game_directory_modified={str(wp.get('game_directory_modified', False)).lower()}`，注册表/系统策略未改动 `registry_or_system_policy_modified={str(wp.get('registry_or_system_policy_modified', False)).lower()}`）。{_cell(wp.get('note') or '')}")
    lines.append("")
    lines.append(_h3("audit", report, 3, "证据分级图例（全文统一）"))
    lines.append("- **【官方资料】** 游戏、系统、引擎或硬件厂商的说明。请核对适用版本、型号和触发条件。")
    lines.append("- **【本机证据】** 本次设备读数、日志、系统事件或玩家本人的复测反馈。检查时的状态不一定与故障时相同。")
    lines.append("- **【技术推断】** 根据本次线索和技术原理提出的解释，需要进一步验证。")
    lines.append("")
    lines.append(_h3("audit", report, 4, "合规与隐私承诺"))
    lines.append("- 诊断命令 `run_diagnosis.py` 不修改游戏安装目录内任何文件（含 `PSOVersion.ini`、`PaperBin`、`.upipelinecache`、`pak` 等），不代写注册表/页面文件/TDR/MPO 等系统策略，不自动下载或安装驱动。")
    lines.append("- M1 清理能力仅在独立脚本 `clean_cache.py` 中提供，且强制执行“白名单目标 + 游戏未运行检查 + 空间预检 + 用户明确令牌确认 + 备份双向 SHA-256 校验 + 纯增量回滚”闭环；游戏目录私有文件、Steam `steamapps`、外部链接指向目录与反作弊目录永远不在清理范围内。")
    lines.append("- 本工具不探测、不扫描、不停止、不加白任何反作弊（如 EasyAntiCheat / BattlEye 等）目录、进程、驱动或服务；遍历目录时遇到反作弊命名目录会立即跳过。")
    lines.append("- 本工具仅解析 `.dmp` 的结构和元数据，不读取转储内存，不解密游戏私有编码日志，不探测进程命令行中的敏感参数，不进行进程注入、HOOK、内存读写或调试器附加，不结束任何进程。")
    lines.append("- 诊断脚本 `run_diagnosis.py` 本身完全离线运行，无任何网络请求、遥测或自动上报；执行 AI Agent 需要联网核验官方资料时使用宿主 Agent 自身的联网检索工具，并将检索结果整理为快照 JSON 通过 `--official-snapshot` 只读传给本脚本独立校验与引用。报告中个人用户名、用户目录、SteamID、邮箱、32 位十六进制标识、IP、MAC、GUID、SID 与硬件实例序列段已默认脱敏。")
    lines.append("- Skill 定位说明：本 Skill 是以文本化知识（分析方向、问题定位路径、修复方向候选、检查清单、证据模板与官方来源索引）配合只读证据脚本组成的工具包；脚本输出的归因排序、候选假设与操作参考均非最终结论，由执行 AI Agent 结合实机环境、日志、用户反馈与最新官方资料自主判断、验证与修正。")
    lines.append("")

    parts["audit"], lines = lines, []

    # Optional, non-mandatory advice always sits at the very end of the report (M4/T19 rule).
    card = report.get("device_card") if isinstance(report.get("device_card"), dict) else {}
    optional_advice = card.get("optional_advice")
    if optional_advice:
        lines.append(f"## {tr(code, 'card.optional_title')}")
        lines.append("")
        lines.append(f"- {_cell(optional_advice)}")
        lines.append("")

    body = [line for key in _present_sections(report) for line in parts.get(key, [])]
    return "\n".join([*parts["header"], *body, *lines])
