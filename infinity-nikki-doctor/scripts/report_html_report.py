"""Self-contained dual-mode report, with a decision and a separate audit view.

Both modes are server-rendered from the same redacted dictionary. The offline page
can copy an instruction for the conversation. It cannot record approval or run a fix.

All dynamic values are HTML-escaped and official links remain inert text.
Only the four fixed About links can navigate off-page, on user activation.
Rendering loads no remote resources.
"""

from __future__ import annotations

import datetime as _dt
from typing import Callable

from scripts.html_about import render_about
from scripts.parse_official_snapshot import DEFAULT_CONFIRMATION_STEPS
from scripts.report_decision import ensure_decision
from scripts.report_html_decision import render_mode_switch, render_player, render_preparation, render_review_note, report_title
from scripts.report_html_detail_views import (
    render_advice,
    render_cards,
    render_classification,
    render_config,
    render_deep,
    render_dumps,
    render_environment,
    render_official_verification,
    render_optional_advice,
    render_probes,
    render_runtime,
    render_scope,
)
from scripts.report_html_shared import (
    as_dict, as_list, bullets, details, dict_items, dimension_counts, dimension_label, display_value, esc, filter_dimensions, section,
)
from scripts.report_html_theme import CSS, JS
from scripts.report_extras import STANDALONE, extra_html
from scripts.report_telemetry import render_monitoring
from scripts.report_context import render_context, render_versions
from scripts.report_html_views import (
    render_actions_block,
    render_device_block,
    render_evidence_block,
    render_metrics,
    render_top3_block,
    render_triage_block,
)
from scripts.report_i18n import DEFAULT_LANG, normalize_lang, tr

# The original audit sequence stays in the professional view.
_OVERVIEW_BLOCKS = (
    render_top3_block,
    render_evidence_block,
    render_device_block,
    render_triage_block,
    render_actions_block,
)

# Drill-down sections: sources, the full classification, then the raw evidence tables.
_DETAIL_SECTIONS: tuple[tuple[str, str, Callable[[dict, str], str]], ...] = (
    ("official-verification", "ov.title", render_official_verification),
    ("classification", "html.nav.classification", render_classification),
    ("advice", "html.nav.advice", render_advice),
    ("cards", "html.nav.cards", render_cards),
    ("env", "html.nav.env", render_environment),
    ("runtime", "html.nav.runtime", render_runtime),
    ("config", "html.nav.config", render_config),
    ("dumps", "html.nav.dumps", render_dumps),
    ("deep", "html.nav.deep", render_deep),
    ("probes", "html.nav.probes", render_probes),
    ("scope", "html.nav.scope", render_scope),
)


def _english_verification(official: dict) -> dict:
    """Localize generated status and instructions. Keep source quotes and user notes verbatim."""
    checks = dict(zip(DEFAULT_CONFIRMATION_STEPS, (
        "Check that the version in the launcher matches the version covered by the official requirements.",
        "When online, review the latest official requirements and patch notes.",
        "Review the current preset and individual options under Settings → Graphics.",
    )))
    checks["未获取最新的官方配置公告和已知问题说明"] = "Current requirements and known issues have not been checked."
    checks["部分官方资料已超过 30 天未复核，请重新核对适用版本。"] = "Some official sources were last checked over 30 days ago. Confirm version coverage."
    checks["本次填写的游戏版本与快照不一致，请重新核对公告适用范围。"] = "The reported game version differs from the snapshot. Confirm coverage."
    copy = dict(official)
    levels = {
        "官方资料": "Official", "官方客服口径": "Official support",
        "仅有搜索摘要，正文待核验": "Search snippet only. Full text unverified.",
        "官方资料（内置官方基线，本次未联网检索）": "Bundled official requirements. No live verification.",
        "官方公告全文（适用范围或其他资料待核验）": "Official text. Coverage or other sources still need checking.",
    }
    categories = {"tier_spec": "Requirements", "known_issue": "Known issue",
                  "announcement": "Release notice", "customer_service": "Customer service"}
    def translated(row):
        row = dict(row)
        if row.get("category") in categories:
            row["category_label"] = categories[row["category"]]
        if row.get("evidence_level") in levels:
            row["evidence_level"] = levels[row["evidence_level"]]
        return row
    if copy.get("tier_source"):
        copy["tier_source"] = translated(copy["tier_source"])
    copy["sources"] = [translated(row) for row in as_list(copy.get("sources")) if isinstance(row, dict)]
    mode = copy.get("mode")
    source = as_dict(copy.get("tier_source"))
    retrieved = source.get("retrieved_at") or copy.get("retrieved_at")
    status = {
        "builtin_baseline": "Using the bundled requirements. No web check was performed.",
        "web_snapshot_offline": "The official requirements could not be checked online.",
        "web_snapshot_verified": f"Checked the official requirements ({retrieved}). See the {tr('en', 'player.view.professional')} view for other notices."
        if retrieved else "Checked the official requirements.",
        "web_snapshot_partial": "Some details still need to be verified. See the checks below.",
    }
    if copy.get("status_label") and mode in status:
        copy["status_label"] = status[mode]
    for field in ("uncertainty_reasons", "user_confirmation_steps"):
        if field in copy:
            copy[field] = [checks.get(str(v), v) for v in as_list(copy[field])]
    return copy


def render_html_report(report: dict | None, links: dict | None = None, lang: str | None = None) -> str:
    """Render the redacted report dict into one self-contained HTML document."""
    rep = as_dict(report)
    try:
        code = normalize_lang(lang or rep.get("lang"))
    except ValueError:
        code = DEFAULT_LANG
    if rep.get("mode") not in STANDALONE | {"summary_comparison", "quality_comparison"}:
        rep = ensure_decision(rep, code)
    if code == "en" and rep.get("official_verification"):
        rep["official_verification"] = _english_verification(as_dict(rep["official_verification"]))
    if code == "en" and rep.get("device_card") and rep["analysis"].get("scope", {}).get("performance"):
        card = as_dict(rep["device_card"])
        tier = as_dict(card.get("tier"))
        if tier.get("basis") not in ("settings_reference", "vram_reference"):
            names = {"平衡档": "Balanced", "精致档": "Refined", "极致档": "Ultra"}
            methods = {"官方列名": "Listed GPU", "按官方参考卡推算": "Estimated from listed GPUs", "参考对照": "Estimate"}
            tier = dict(tier, official_tier_label=names.get(tier.get("official_tier_label"), tier.get("official_tier_label")),
                        confirmation_label=methods.get(tier.get("confirmation_label"), tier.get("confirmation_label")))
        summary = str(card.get("summary_line") or "").replace(" 内存", " RAM").replace("（Build ", " (Build ").replace("）", ")")
        rep["device_card"] = dict(card, tier=tier, summary_line=summary)
    rendered_at = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    css = CSS
    if rep.get("mode") == "health_history" and rep.get("trends"):
        from scripts.history_charts import CSS as history_css
        css += history_css
    brand = tr(code, "report.brand")
    optional = section("optional", tr(code, "card.optional_title"), render_optional_advice(rep, code))
    return f"""<!DOCTYPE html>
<html lang="{esc(code)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>{esc(report_title(rep, code))} | {esc(brand)}</title>
<style>{css}</style>
</head>
<body>
<div class="wrap">
{render_mode_switch(rep, code)}
<main data-dim-scope>
{render_player(rep, code)}
<div id="professional">
{_professional(rep, code)}
{optional}
</div>
</main>
<footer>
<p>{esc(tr(code, "report.attribution", brand=brand))}</p>
<p>{esc(tr(code, "html.footer.privacy"))}</p>
<p>{esc(tr(code, "html.footer.render"))}: {esc(rendered_at)}</p>
</footer>
{render_about(code)}
</div>
<script>{JS}</script>
</body>
</html>
"""


def _professional(rep: dict, lang: str) -> str:
    if rep.get("mode") in STANDALONE:
        return extra_html(rep, lang, technical=True)
    if rep.get("mode") in ("summary_comparison", "quality_comparison"):
        return render_versions(rep["comparison"]["versions"], lang, professional=True)
    plan = rep["repair_plan"]
    if "incident_choices" in rep["analysis"]:
        rows = [f'{row["number"]}. {row["at"]} · {row["label"]}' for row in rep["analysis"]["incident_choices"]]
        return section("overview", rep["analysis"]["cause"], bullets(rows + [rep["analysis"]["direction"]]))
    if plan.get("purpose") == "windows_repair":
        row = plan["agent"][0]
        analysis = rep["analysis"]
        overview = [analysis.get("cause"), row["why"], *(analysis.get("basis") or []), *(analysis.get("limitations") or [])]
        steps = [row.get("target_summary")] if row.get("repair_state") == "reboot_pending" else row["steps"]
        outcome = [row.get("result"), as_dict(rep.get("follow_up")).get("next_step")]
        content = render_preparation(plan, lang) + bullets([line for line in overview + steps + outcome if line])
        return (section("overview", row["title"], content, "finding")
                + section("scope", tr(lang, "html.actions.verify"), bullets(row["verify"] + row["rollback"]), "plan-group")
                + extra_html(rep, lang, technical=True) + render_monitoring(rep, lang, professional=True))
    if plan.get("purpose") == "quality":
        analysis = rep["analysis"]
        item = plan["manual"][0]
        content = f'<p class="cause">{esc(analysis["cause"])}</p>' + bullets(analysis["basis"])
        content += f'<h3>{esc(item["title"])}</h3>' + bullets(item["steps"])
        content += bullets(item["verify"] + item["rollback"] + analysis["limitations"])
        return (section("overview", report_title(rep, lang), content, "finding") + extra_html(rep, lang, technical=True) + render_device_block(rep, lang)
                + section("official-verification", tr(lang, "ov.title"), render_official_verification(rep, lang)))
    if plan.get("purpose") in ("cache_clean", "cache_restore", "cache_verify"):
        item = plan["agent"][0]
        content = render_preparation(plan, lang) + '<div class="card">' + bullets(item.get("steps")) + "</div>"
        if item.get("result"):
            content += f'<p class="result-note">{esc(item["result"])}</p>'
        if item.get("groups"):
            from scripts.clean_safety import CLEAN_WHITELIST
            paths = ["%LOCALAPPDATA%/" + path for path, meta in CLEAN_WHITELIST.items() if (meta[0] in item["targets"] if item.get("targets") else meta[1] in item["groups"])]
            content += f'<h3>{esc(tr(lang, "player.directories"))}</h3>' + bullets(paths)
        return section("overview", item["title"], content, "finding") + section(
            "scope", tr(lang, "player.impact"), bullets([item.get("impact")] + as_list(item.get("rollback"))), "plan-group")
    monitored = (render_preparation(plan, lang) + extra_html(rep, lang, technical=True)
                 + render_context(rep, lang) + render_monitoring(rep, lang, professional=True))
    if any(rep["analysis"].get("scope", {}).get(k) for k in ("performance", "network")) or rep.get("mode") == "feedback":
        analysis = rep["analysis"]
        content = (section("overview", report_title(rep, lang), f'<p class="cause">{esc(analysis["cause"])}</p>'
                           + bullets(analysis["basis"] + analysis["factors"] + analysis["limitations"] + [analysis["direction"]]))
                   + render_review_note(rep, lang, compact=True) + monitored)
        if rep.get("mode") == "feedback":
            return content
        return (content + render_device_block(rep, lang)
                + section("official-verification", tr(lang, "ov.title"), render_official_verification(rep, lang))
                + section("probes", tr(lang, "html.nav.probes"), render_probes(rep, lang))
                + section("scope", tr(lang, "html.nav.scope"), render_scope(rep, lang)))
    return (_header(rep, lang) + render_review_note(rep, lang) + monitored + _overview(rep, lang) + _detail_zone(rep, lang))


def _header(report: dict, lang: str) -> str:
    redacted = as_dict(report.get("redaction")).get("applied")
    values = (
        (tr(lang, "report.skill_version"), report.get("skill_version") or "—"),
        (tr(lang, "report.schema"), report.get("schema_version") or "—"),
        (tr(lang, "report.mode"), display_value(report.get("mode"), lang)),
    )
    chips = "".join(f'<span class="chip">{esc(label)} · {esc(value)}</span>' for label, value in values)
    meta = (
        f'<p>{esc(tr(lang, "html.lead"))}</p><div class="chips">{chips}</div>'
        f'<p class="muted">{esc(tr(lang, "report.generated_at"))} · {esc(report.get("generated_at_utc") or "—")}</p>'
    )
    state = tr(lang, "html.redacted" if redacted else "html.not_redacted")
    return (
        '<header class="report-head"><div class="mast">'
        f'<strong class="audit-title">{esc(tr(lang, "player.audit"))}</strong>'
        f'<span class="privacy">{esc(tr(lang, "common.read_only"))} · {esc(state)}</span>'
        f'<span class="stamp">{esc(report.get("generated_at_utc"))}</span></div>'
        + details(esc(tr(lang, "html.compact.info")), meta, cls="report-info")
        + render_metrics(report, lang)
        + '</header>'
    )


def _overview(report: dict, lang: str) -> str:
    """Professional evidence: one filter drives all related audit blocks."""
    counts = dimension_counts(report)
    chips = [f'<button type="button" data-dim="all" aria-pressed="true">{esc(tr(lang, "html.filter.all"))}</button>']
    chips += [
        f'<button type="button" data-dim="{esc(dim)}" aria-pressed="false">{esc(dimension_label(dim, report, lang))}'
        f' <span class="count">{counts.get(dim, 0)}</span></button>'
        for dim in filter_dimensions(report)
    ]
    filter_bar = (
        f'<div class="filters" role="group" aria-label="{esc(tr(lang, "html.filter.by_dimension"))}">'
        f'<span class="filter-title" title="{esc(tr(lang, "html.compact.count_hint"))}">'
        f'{esc(tr(lang, "html.filter.by_dimension"))}</span>{"".join(chips)}</div>'
    )
    blocks = "".join(view(report, lang) for view in _OVERVIEW_BLOCKS[:2])
    tail = "".join(view(report, lang) for view in _OVERVIEW_BLOCKS[2:])
    if tail:
        # One auto-fit row: device / hypotheses / actions split the width however many of them exist.
        blocks += f'<div class="overview-tail">{tail}</div>'
    return f'<div class="overview" id="overview">{filter_bar}{blocks}</div>'


def _detail_zone(report: dict, lang: str) -> str:
    """Build navigation only for rendered sections. Keep official caveats visible when closed."""
    blocks, links = [], [f'<a href="#overview">{esc(tr(lang, "html.nav.overview"))}</a>']
    for anchor, title, render in _DETAIL_SECTIONS:
        body = render(report, lang)
        if not body:
            continue
        warning = ""
        if anchor == "official-verification":
            ov = as_dict(report.get("official_verification"))
            for field in ("uncertainty_reasons", "user_confirmation_steps"):
                items = [esc(item) for item in as_list(ov.get(field)) if str(item).strip()]
                if items:
                    warning += (
                        f'<div class="callout"><strong>{esc(tr(lang, "ov." + field))}</strong>'
                        + "<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul></div>"
                    )
        summary = f'<h2>{esc(tr(lang, title))}</h2>'
        if anchor == "probes":
            probes = dict_items(report.get("probes"))
            ok = sum(1 for probe in probes if probe.get("status") == "ok")
            summary += '<span class="small muted">' + esc(
                tr(lang, "html.probes.summary", total=len(probes), ok=ok, other=len(probes) - ok)
            ) + "</span>"
        fold = details(summary, body, cls="detail-fold")
        blocks.append(f'<section class="detail" id="{anchor}">{fold}{warning}</section>')
        link_label = "ov.nav" if anchor == "official-verification" else title
        links.append(f'<a href="#{anchor}">{esc(tr(lang, link_label))}</a>')
    if not blocks:
        return ""
    return (
        f'<div class="zone"><nav class="toc" aria-label="{esc(tr(lang, "html.zone.details"))}">'
        + "".join(links) + "</nav>" + "".join(blocks) + "</div>"
    )
