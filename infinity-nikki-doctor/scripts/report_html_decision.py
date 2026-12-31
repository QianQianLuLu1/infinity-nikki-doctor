"""Player-facing decision and plan. All text is escaped, including confirmation text."""

from __future__ import annotations

from scripts.parse_analysis import signal_label
from scripts.actions_approval import PLAN_SCHEMA, approval_text
from scripts.report_html_shared import as_dict, as_list, bullets, details, dict_items, esc, numbered
from scripts.report_html_views import _support_bundle
from scripts.report_i18n import tr
from scripts.report_extras import STANDALONE, TITLES, extra_html, review_links
from scripts.report_telemetry import render_monitoring
from scripts.report_context import render_context
from scripts.retest_ui import report_editor
from scripts.report_step_map import step_map
from scripts.repair_actions import player_step
from scripts.repair_preparation import preparation_text
from scripts.report_support_bundle import share_summaries


_ICONS = {
    "mark": "M10 2Q11 12 19 13Q11 14 10 23Q9 14 1 13Q9 12 10 2ZM19 1V9M15 5H23",
    "agent": "M8 19H5A3 3 0 0 1 2 16V9A3 3 0 0 1 5 6H19A3 3 0 0 1 22 9V16A3 3 0 0 1 19 19H14L9 22V19M12 6V2M10 2H14M8 11V14M16 11V14",
    "manual": "M7 7A5 5 0 1 0 17 7A5 5 0 1 0 7 7M3 22V20C3 13 21 13 21 20V22",
    "copy": "M9 9H21V21H9ZM15 5V3H3V15H5",
    "audit": "M3 20V14M9 20V8M15 20V12M21 20V4",
    "list": "M4 5H20M4 12H20M4 19H14",
}


def _icon(name: str) -> str:
    return f'<svg class="glyph" viewBox="0 0 24 24" aria-hidden="true"><path d="{_ICONS[name]}"></path></svg>'


def report_title(report, lang):
    if report.get("mode") in TITLES:
        return TITLES[report["mode"]][lang == "en"]
    if report.get("mode") == "quality_comparison":
        return "Graphics profiles" if lang == "en" else "画质方案对比"
    if report.get("mode") == "summary_comparison":
        return "Game version comparison" if lang == "en" else "游戏版本对比"
    if "incident_choices" in as_dict(report.get("analysis")):
        return "Choose an incident" if lang == "en" else "确认故障时间"
    if report.get("mode") == "windows_repair":
        return "Windows repair" if lang == "en" else "Windows 修复"
    if report.get("mode") == "feedback":
        return tr(lang, "html.title.feedback")
    if as_dict(as_dict(report.get("analysis")).get("scope")).get("network"):
        return "Network diagnosis" if lang == "en" else "网络连接排查"
    if as_dict(as_dict(report.get("analysis")).get("scope")).get("performance"):
        return tr(lang, "html.title.performance")
    purpose = as_dict(report.get("repair_plan")).get("purpose")
    if purpose == "cache_verify":
        return "Verify backup" if lang == "en" else "备份校验"
    return tr(lang, "html.title." + purpose if purpose in ("cache_clean", "cache_restore", "quality") else "html.title")


def render_mode_switch(report: dict, lang: str) -> str:
    """Native radio inputs switch views even when a file viewer disables JavaScript."""
    sample = esc(report.get("sample_note"))
    description = f'<p class="sample-note">{sample}</p>' if sample else ""
    return (
        '<input class="mode-toggle" name="view" id="mode-player" type="radio" autocomplete="off" checked>'
        '<input class="mode-toggle" name="view" id="mode-professional" type="radio" autocomplete="off">'
        '<header class="mode-bar">'
        f'<h1>{_icon("mark")}{esc(report_title(report, lang))}</h1>'
        f'<div class="switch" role="group" aria-label="{esc(tr(lang, "player.view"))}">'
        f'<label for="mode-player">{_icon("list")}{esc(tr(lang, "player.view.player"))}</label>'
        f'<label for="mode-professional">{_icon("audit")}{esc(tr(lang, "player.view.professional"))}</label>'
        f'</div></header>{description}'
    )


def _lines(data: dict, key: str) -> list[str]:
    return [str(text).strip() for text in as_list(data.get(key)) if text and str(text).strip()]


def _field(title: str, value: object, cls: str = "") -> str:
    if not value:
        return ""
    return f'<p class="field {cls}"><strong>{esc(title)}</strong>{esc(value)}</p>'


def render_preparation(plan, lang):
    """Label grouped items explicitly. Standalone tasks already identify the target."""
    if plan.get("schema_version") != PLAN_SCHEMA or plan.get("status") in ("completed", "stopped"):
        return ""
    parts = []
    for row in plan["agent"]:
        if text := preparation_text(row, lang):
            prefix = (f'<strong>{esc(row["code"])} · {esc(row["title"])}</strong>　'
                      if plan["purpose"] == "diagnosis" else "")
            parts.append(f'<p class="preparation">{prefix}{esc(text)}</p>')
    return "".join(parts)


def _enum(lang: str, category: str, key: object) -> str:
    label = f"player.{category}.{key}"
    value = tr(lang, label)
    return esc(value if value != label else tr(lang, "common.unknown"))


def render_review_note(report: dict, lang: str, *, compact=False) -> str:
    analysis = as_dict(report.get("analysis"))
    rules = " · ".join(filter(None, (signal_label(key, lang) for key in _lines(analysis, "rule_ids"))))
    context = ""
    if not compact and (report.get("observations") or analysis.get("scope", {}).get("stability_checks")):
        context = bullets(_lines(analysis, "basis") + _lines(analysis, "factors") + _lines(analysis, "limitations"))
    for row in as_dict(report.get("repair_plan")).get("manual", []):
        if row.get("id") in ("check_stability", "system_support", "background_apps_close"):
            context += _field(row["title"], row["why"]) + bullets(row.get("steps"))
    comparison = as_dict(report.get("comparison"))
    if comparison:
        context += _field(tr(lang, "history.title"), comparison.get("summary"))
        context += bullets(_lines(comparison, "details") + _lines(comparison, "limitations"))
    if compact:
        return f'<div class="audit-note">{context}</div>' if context else ""
    return (
        '<div class="audit-note">'
        + _field(tr(lang, "player.conclusion"), analysis.get("cause"))
        + context
        + _field(tr(lang, "player.rules"), rules)
        + f'<p class="muted">{esc(tr(lang, "player.audit.note"))}</p></div>'
    )


def _analysis(report: dict, lang: str) -> str:
    data = as_dict(report.get("analysis"))
    if "incident_choices" in data:
        choices = "".join(f'<li>{esc(row["local_time"])} · {esc(row["label"])}</li>'
                          for row in data["incident_choices"])
        return (f'<section id="analysis"><h2>{esc(data["cause"])}</h2>{bullets(data["basis"])}'
                f'<ol class="incidents">{choices}</ol><p class="field">{esc(data["direction"])}</p></section>')
    plan = as_dict(report.get("repair_plan"))
    if plan.get("purpose") == "windows_repair":
        row = plan["agent"][0]
        en = lang == "en"
        labels = [("Administrator" if en else "管理员权限") if row["requires_admin"] else ("Current user" if en else "当前用户"),
                  ("May go online" if en else "可能联网") if row["may_connect"] else ("Local" if en else "本地操作")]
        heading = ("Individual confirmation" if en else "单项确认") if plan["status"] == "pending" else ("Result" if en else "本次结果")
        return ('<section id="analysis" class="finding repair-preview">'
                f'<h2>{heading}<span>{esc(" · ".join(labels))}</span></h2>'
                f'<p class="cause">{esc(row.get("result") or row["title"])}</p>'
                + _field("Target" if en else "本次范围", row.get("target_summary", row["why"]))
                + render_preparation(plan, lang)
                + ("" if row.get("repair_state") == "reboot_pending" else _field(tr(lang, "player.impact"), row["impact"]))
                + _field(tr(lang, "html.actions.rollback"), row["rollback"][0])
                + _field(tr(lang, "player.next"), (report.get("follow_up") or {}).get("next_step"))
                + review_links(report, lang) + "</section>")
    task = data.get("status") in ("task", "quality")
    title = tr(lang, "player.task" if task else "player.conclusion")
    basis = _lines(data, "basis")
    factors = _lines(data, "factors")
    limits = _lines(data, "limitations")
    certainty = str(data.get("confidence") or "")
    confidence = ""
    if certainty in ("high", "medium", "low"):
        confidence = esc(tr(lang, "player.confidence", confidence=tr(lang, f"confidence.{certainty}")))
    context = as_dict(report.get("official_verification"))
    extra = ""
    for key, values in (("player.basis", basis[1:]), ("player.factors", factors[1:]), ("player.limits", limits[1:])):
        if values:
            extra += f'<h3>{esc(tr(lang, key))}</h3>' + bullets(values)
    extra += _field(tr(lang, "player.incident"), data.get("incident_at"))
    if context:
        extra += _field(tr(lang, "ov.nav"), context.get("status_label") or tr(lang, "html.ov.generated"))
        for key in ("uncertainty_reasons", "user_confirmation_steps"):
            values = _lines(context, key)
            if values:
                extra += f'<h3>{esc(tr(lang, "ov." + key))}</h3>' + bullets(values)
    follow_up = as_dict(report.get("follow_up"))
    comparison = as_dict(report.get("comparison"))
    if comparison:
        extra += f'<h3>{esc(tr(lang, "history.title"))}</h3>' + bullets(_lines(comparison, "details"))
        extra += bullets(_lines(comparison, "limitations"))
    finished = as_dict(report.get("repair_plan")).get("status") in ("completed", "stopped")
    retest = _field(tr(lang, "player.outcome" if finished else "player.follow_up"), follow_up.get("summary"))
    retest += _field(tr(lang, "history.title"), comparison.get("summary"))
    retest += _field(tr(lang, "player.next"), follow_up.get("next_step") or data.get("direction"))
    if plan.get("purpose") == "diagnosis" and not finished:
        from scripts.repair_actions import choices, CARDS
        keys = choices(report)
        if keys:
            repair_title = "Repairs you can preview in chat" if lang == "en" else "可在对话中预览的修复"
            retest += details(repair_title, bullets([CARDS[k][0][int(lang == "en")] + " · " +
                                              CARDS[k][1][int(lang == "en")] for k in keys]), "analysis-details")
    return (
        '<section id="analysis" class="finding">'
        '<div class="orbit" aria-hidden="true"><i></i><i></i><i></i></div>'
        f'<h2>{esc(title)}<span>{_enum(lang, "diagnosis", data.get("status"))}</span>'
        f'<span>{confidence}</span></h2>'
        f'<p class="cause">{esc(data.get("cause") or tr(lang, "player.unknown"))}</p>'
        + _field(tr(lang, "player.scope" if task else "player.basis"), basis[0] if basis else "")
        + (render_preparation(plan, lang) if plan.get("purpose") in ("cache_clean", "cache_restore") else "")
        + retest
        + _field(tr(lang, "player.factors"), factors[0] if factors else "")
        + _field(tr(lang, "player.limits"), limits[0] if limits else "")
        + details(esc(tr(lang, "player.more")), extra, "analysis-details")
        + review_links(report, lang)
        + "</section>"
    )


def _copy_button(lang: str, label: str) -> str:
    return (
        f'<button type="button" class="copy-phrase" hidden data-copied="{esc(tr(lang, "player.copied"))}" '
        f'data-select="{esc(tr(lang, "player.select"))}">{_icon("copy")}'
        f'<span aria-live="polite">{esc(label)}</span></button>'
    )


def _copy_line(prompt: str, lang: str, *, all_items: bool = False) -> str:
    # No form, external link, URL handler or persistent state. The JS enhancement
    # only copies this line on request. Manual selection stays available offline.
    return (
        f'<div class="copy-line"><strong class="phrase">{esc(prompt)}</strong>'
        + _copy_button(lang, tr(lang, "player.copy_all" if all_items else "player.copy"))
        + '</div>'
    )


def _repair_status(row, lang):
    from scripts.diagnosis_summary import REPAIR_STATES
    labels = REPAIR_STATES.get(row.get("repair_state"))
    return labels[int(lang == "en")] if labels else ""


def _counts(items: list[dict], lang: str) -> str:
    if len(items) == 1 and _repair_status(items[0], lang):
        return _repair_status(items[0], lang)
    return " · ".join(
        tr(lang, "player.status." + state) + " " + str(count)
        for state in ("succeeded", "skipped", "failed", "blocked", "cancelled")
        if (count := sum(row.get("status") == state for row in items))
    )


def _approval(plan: dict, items: list[dict], lang: str) -> str:
    state = plan.get("status", "pending")
    if not items:
        return ""
    if state != "pending" or any(item.get("status", "pending") != "pending" for item in items):
        counts = _counts(items, lang)
        if plan.get("purpose") == "windows_repair" and counts:
            return f'<p class="result-note"><strong>{esc(counts)}</strong></p>'
        extra = f'<br><strong>{esc(counts)}</strong>' if counts else ""
        return f'<p class="result-note">{_enum(lang, "plan", state)}{extra}</p>'
    if plan.get("schema_version") != PLAN_SCHEMA:
        return f'<p class="result-note">{esc(tr(lang, "player.legacy"))}</p>'
    prompt = plan["approval_prompt"]
    example = plan.get("approval_example")
    partial = ""
    if len(items) > 1 and example:
        partial = f'<p>{esc(tr(lang, "player.partial"))} <strong>{esc(example)}</strong></p>'
    return (
        '<div class="approval">'
        f'<p><strong>{esc(tr(lang, "player.waiting"))}</strong> {esc(tr(lang, "player.in_chat" if len(items) > 1 else "player.in_chat_one"))}</p>'
        + _copy_line(prompt, lang, all_items=len(items) > 1)
        + partial
        + f'<p class="consent-note">{esc(tr(lang, "player.consent"))}</p></div>'
    )


def _step_card(item: dict, lang: str, owner: str, prompt: str = "", *, current: bool = True) -> str:
    status = item.get("status", "pending")
    progress = esc(_repair_status(item, lang)) or _enum(lang, "status", status)
    if owner == "manual" and status == "pending":
        progress = esc(tr(lang, "player.user_pending"))
    risk = str(item.get("risk") or "")
    risk_key = f"html.actions.risk.{risk}" if risk in ("low", "medium", "high") else "html.actions.risk_unknown"
    kind = _enum(lang, "kind", item.get("kind"))
    if item.get("kind") == "preview" and item.get("allow_write"):
        kind = esc(tr(lang, "player.kind.cache" if status in ("pending", "approved", "waiting_confirmation")
                      else "player.kind.cache_done"))
    pending_reboot = item.get("repair_state") == "reboot_pending"
    steps = numbered([item.get("target_summary")] if pending_reboot else item.get("steps"))
    diagram = step_map(item, lang) if current and status == "pending" else ""
    if item.get("url"):
        steps += f'<p><code>{esc(item["url"])}</code></p>'
    for key in ("verify", "rollback"):
        if _lines(item, key):
            steps += f'<h4>{esc(tr(lang, "html.actions." + key))}</h4>' + bullets(_lines(item, key))
    further = ""
    single = ""
    if prompt:
        code = item.get("code")
        single = (
            f'<span class="single-copy"><span hidden>{esc(prompt)}</span>'
            + _copy_button(lang, tr(lang, "player.copy_one", code=code))
            + "</span>"
        )
    if current and owner == "agent" and status == "waiting_confirmation" and item.get("confirmation_prompt"):
        further = (
            f'<div class="approval"><strong>{esc(tr(lang, "player.reconfirm"))}</strong>'
            + _copy_line(item["confirmation_prompt"], lang)
            + "</div>"
        )
    return (
        '<article class="plan-item">'
        f'<h3><span class="item-code">{esc(item.get("code"))}</span>{esc(item.get("title"))}</h3>'
        f'<div class="item-meta"><span>{kind}</span>'
        f'<span class="risk-{esc(risk)}">{esc(tr(lang, risk_key))}</span>'
        f'<strong class="state-{esc(status)}">{progress}</strong>{single}</div>'
        + _field(tr(lang, "player.result"), item.get("result"), "result")
        + further
        + _field(tr(lang, "player.why"), item.get("why"))
        + _field(tr(lang, "player.manual_reason"), item.get("manual_reason"))
        + ("" if pending_reboot else _field(tr(lang, "player.impact"), item.get("impact")))
        + diagram
        + details(esc(tr(lang, "player.steps")), steps, "step-details")
        + "</article>"
    )


def _group(report: dict, owner: str, items: list[dict], lang: str) -> str:
    plan = as_dict(report.get("repair_plan"))
    introduction = ""
    support = ""
    scope = as_dict(as_dict(report.get("analysis")).get("scope"))
    if owner == "agent":
        if plan.get("purpose") == "diagnosis":
            introduction = render_preparation(plan, lang)
        introduction += _approval(plan, items, lang)
    else:
        if len(items) > 1 and plan.get("purpose") == "diagnosis" and not (scope.get("system_stop") or scope.get("fatal_hardware_error")):
            introduction = f'<p class="manual-note">{esc(tr(lang, "player.manual_note"))}</p>'
        if as_dict(report.get("support_bundle")).get("available"):
            support = '<div class="support-draft">' + _support_bundle(report, lang) + "</div>"
    empty = tr(lang, "quality.agent" if owner == "agent" and plan.get("purpose") == "quality" else f"player.empty.{owner}")
    if plan.get("purpose") == "windows_repair" and owner == "manual":
        empty = player_step(report, lang)
    current = plan.get("schema_version") == PLAN_SCHEMA
    offer = (current and owner == "agent" and len(items) > 1 and plan.get("status") == "pending"
             and all(i.get("status") == "pending" for i in items))
    body = "".join(_step_card(item, lang, owner,
                              approval_text(plan.get("lang", lang), item["code"]) if offer else "",
                              current=current) for item in items) or f'<p class="empty-plan">{esc(empty)}</p>'
    return (
        f'<section id="{owner}-plan" class="plan-group {owner}">'
        f'<h2>{_icon(owner)}{esc(tr(lang, "player." + owner))}<span>{len(items)}</span></h2>'
        f'{introduction}{body}{support}</section>'
    )


def _share(report, lang):
    texts = share_summaries(report, lang)
    if not texts:
        return ""
    title, note = (("Share a short summary", "Preview before copying. Nothing is sent automatically.") if lang == "en" else
                   ("复制求助摘要", "先预览，再复制。只包含本轮信息，不会自动发送。"))
    blocks = []
    for key, labels in (("community", ("玩家社群版", "Community")), ("support", ("客服版", "Support"))):
        label = labels[int(lang == "en")]
        button = ("Copy " + label.lower() + " summary" if lang == "en" else
                  "复制社群求助摘要" if key == "community" else "复制客服反馈摘要")
        opened = " open" if key == "community" else ""
        blocks.append(f'<details class="preview-{key}"{opened}><summary>{label}</summary>'
                      f'<div><pre>{esc(texts[key])}</pre>'
                      f'<button type="button" class="copy-summary" hidden data-copied="{esc(tr(lang, "player.copied"))}" '
                      f'data-select="{esc(tr(lang, "player.select"))}"><span aria-live="polite">{button}</span></button>'
                      '</div></details>')
    return f'<aside class="share"><h2>{title}</h2><p>{note}</p>{"".join(blocks)}</aside>'


def render_player(report: dict, lang: str) -> str:
    if report.get("mode") in STANDALONE:
        return '<div id="player">' + extra_html(report, lang) + '</div>'
    if report.get("mode") in ("summary_comparison", "quality_comparison"):
        return '<div id="player">' + render_context(report, lang) + '</div>'
    if "incident_choices" in report["analysis"]:
        return '<div id="player">' + _analysis(report, lang) + '</div>'
    plan = as_dict(report.get("repair_plan"))
    groups = {owner: dict_items(plan.get(owner)) for owner in ("agent", "manual")}
    # The narrow-screen summary keeps both responsibilities visible above long lists.
    shortcuts = ""
    for owner, items in groups.items():
        preview = items[0].get("title") if items else tr(lang, "player.none")
        label = tr(lang, f"player.short.{owner}", n=len(items))
        if owner == "agent" and plan.get("status") in ("completed", "stopped"):
            label, preview = tr(lang, "player.outcome"), _counts(items, lang)
        if plan.get("purpose") == "windows_repair" and owner == "manual":
            label = tr(lang, "player.next")
            preview = player_step(report, lang)
        shortcuts += f'<a href="#{owner}-plan"><strong>{esc(label)}</strong><span>{esc(preview)}</span></a>'
    return (
        '<div id="player">'
        + _analysis(report, lang)
        + f'<nav class="plan-jumps">{shortcuts}</nav>'
        + '<div class="plans">'
        + "".join(_group(report, owner, items, lang) for owner, items in groups.items())
        + "</div>" + extra_html(report, lang) + report_editor(report, lang) + render_context(report, lang) + render_monitoring(report, lang) + _share(report, lang) + "</div>"
    )
