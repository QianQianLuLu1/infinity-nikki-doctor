"""First-screen blocks of the HTML report.

The overview answers five questions without scrolling: what the leading conclusion is, what
evidence backs it (sources and timeline), what the device is, which hypotheses are pending and
which actions are candidates. Every block renders only from fields that already exist in the
report dictionary — nothing here collects or rewrites diagnostic content. Long scope notes keep
their wording verbatim and sit in native `<details>` so the first screen stays scannable.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from scripts.report_html_shared import display_value
from scripts.parse_analysis import signal_label
from scripts.report_html_shared import (
    KIND_BY_CONFIDENCE,
    KIND_BY_EVIDENCE_LEVEL,
    as_dict,
    as_list,
    badge,
    bar,
    bullets,
    counted,
    details,
    dict_items,
    dimension_label,
    esc,
    facts,
    numbered,
    num,
    plain_number,
    scope_note,
    section,
)
from scripts.report_i18n import tr


def _tier_heading(tier: dict, lang: str) -> str:
    reference = tier.get("basis") in ("settings_reference", "vram_reference")
    return tr(lang, "html.reference_tier" if reference else "card.tier_recommended")


def render_metrics(report: dict, lang: str) -> str:
    """A single compact row. The leading classification is distinct from the ranked causes."""
    card = as_dict(report.get("device_card"))
    tier = as_dict(card.get("tier")) if card.get("available") else {}
    tier_label = tier.get("official_tier_label") or tier.get("recommended_label") or "—"
    classification = as_dict(report.get("crash_classification"))
    key = classification.get("leading_dimension")
    lead = dimension_label(key, report, lang) if key else tr(lang, "html.label.insufficient")
    evidence = as_dict(report.get("crash_evidence"))
    cells = [
        (_tier_heading(tier, lang), tier_label),
        (tr(lang, "html.label.leading"), lead),
        (tr(lang, "html.compact.signatures"), len(dict_items(evidence.get("signatures")))),
        (tr(lang, "html.compact.events"), len(dict_items(evidence.get("timeline")))),
    ]
    return '<dl class="metrics">' + "".join(
        f'<div><dt>{esc(label)}</dt><dd>{esc(value)}</dd></div>' for label, value in cells
    ) + "</dl>"


def _confidence_label(item: dict, lang: str) -> str:
    """Translate only the known confidence enum, never derive a label from a score."""
    confidence = str(item.get("confidence") or "")
    if lang == "en" and confidence in KIND_BY_CONFIDENCE:
        return tr(lang, f"confidence.{confidence}")
    return item.get("confidence_label") or confidence or "—"


def _confidence_badge(item: dict, lang: str) -> str:
    confidence = str(item.get("confidence") or "")
    text = _confidence_label(item, lang)
    return badge(f"{tr(lang, 'html.label.confidence')} {text}", KIND_BY_CONFIDENCE.get(confidence, ""))


def _level_badge(item: dict) -> str:
    level = str(item.get("evidence_level") or "")
    text = item.get("evidence_level_tag") or level
    return badge(text, KIND_BY_EVIDENCE_LEVEL.get(level, "")) if text else ""


def _translated(prefix: str, key: Any, lang: str) -> str:
    """i18n text for `<prefix>.<key>`; an unknown key falls back to the raw key."""
    key = str(key or "")
    translated = tr(lang, f"{prefix}.{key}")
    return translated if translated != f"{prefix}.{key}" else key


def _source_name(kind: Any, lang: str) -> str:
    return _translated("source", kind, lang)


# --------------------------------------------------------- conclusion block ---


def render_top3_block(report: dict, lang: str) -> str:
    """Keep the original ordering and scores, with one disclosure per ranked cause."""
    reasons = dict_items(report.get("top_reasons"))
    rows = [_rank_row(rank, item, report, lang) for rank, item in enumerate(reasons, start=1)]
    body = "".join(rows[:3]) or f'<p class="muted">{esc(tr(lang, "html.label.empty"))}</p>'
    if len(rows) > 3:
        body += details(esc(tr(lang, "html.compact.more", n=len(rows) - 3)), "".join(rows[3:]), "more-reasons")
    body += scope_note(lang, "html.top3.note")
    head = badge(tr(lang, "html.top3.pending"), "mid")
    return section("top3", tr(lang, "html.top3.title"), body, cls="block block-top3", head=head)


def _rank_row(rank: int, item: dict, report: dict, lang: str) -> str:
    dim = str(item.get("primary_category") or "")
    tier = item.get("advice_tier")
    tier_label = (tr(lang, f"tier.{tier}") if tier in ("immediate", "needs_confirmation", "official")
                  else item.get("advice_tier_label") or tier or "—")
    actions = as_list(item.get("actions"))
    excerpts = as_list(item.get("evidence"))
    fallback = badge(tr(lang, "html.label.fallback"), "mid") if item.get("is_fallback_assumption") else ""
    summary = (
        f'<span class="rank-no">{rank:02d}</span><span class="rank-main">'
        f'<span class="rank-title">{esc(item.get("title"))}</span>{fallback}'
        f'<span class="rank-metrics">{bar(item.get("score"))}'
        f'<span class="rank-score" title="{esc(tr(lang, "html.label.score"))}">{num(item.get("score"))}/100</span>'
        + _confidence_badge(item, lang)
        + (f'<span class="rank-dim">{esc(dimension_label(dim, report, lang))}</span>' if dim else "")
        + f'<span class="rank-count">{esc(tr(lang, "html.compact.excerpts", n=len(excerpts)))}</span>'
        + "</span></span>"
    )
    body = (
        '<div class="chips">' + _level_badge(item)
        + badge(tier_label) + "</div>"
        + _related_evidence(dim, report, lang)
        + (f'<h4>{esc(tr(lang, "html.label.evidence_excerpts"))}</h4>' + bullets(excerpts, cls="excerpt") if excerpts else "")
        + (f'<h4>{esc(tr(lang, "html.label.candidate_actions"))}</h4>' + bullets(actions) if actions else "")
    )
    dim_attr = f' data-dim="{esc(dim)}"' if dim else ""
    return (
        f'<article class="rank-row"{dim_attr} data-dim-mode="highlight" data-rank="{rank}">'
        + details(summary, body, cls="reason") + "</article>"
    )


def _rule_dimensions(evidence: dict) -> dict[str, str]:
    """Only an explicit, unambiguous rule match can assign an event to a dimension."""
    result: dict[str, str] = {}
    for sig in dict_items(evidence.get("signatures")):
        rule, dim = str(sig.get("rule_id") or ""), str(sig.get("category") or "")
        if rule:
            result[rule] = dim if result.get(rule, dim) == dim else ""
    return result


def _event_dimension(node: dict, rules: dict[str, str]) -> str:
    if node.get("kind") == _CONTEXT_LANE:
        return ""
    return rules.get(str(node.get("signature_rule_id") or ""), "")


def _related_evidence(dim: str, report: dict, lang: str) -> str:
    evidence = as_dict(report.get("crash_evidence"))
    rules = _rule_dimensions(evidence)
    if not dim:
        return ""
    signatures = sum(1 for sig in dict_items(evidence.get("signatures")) if sig.get("category") == dim)
    count = sum(1 for node in dict_items(evidence.get("timeline")) if _event_dimension(node, rules) == dim)
    return (
        f'<div class="small muted">{esc(tr(lang, "html.label.related_evidence"))} · '
        f'{esc(tr(lang, "html.kpi.sig_count", n=signatures))} · {esc(tr(lang, "html.kpi.nodes", n=count))}</div>'
    )


# ---------------------------------------------------------- evidence block ---


_CONTEXT_LANE = "kernel_power_41"
_SOURCES = {
    "ue_log": ("ue_logs", "available"),
    "crash_context": ("crash_contexts", "available"),
    "wer": ("wer", "available"),
    "event_log": ("event_log", "query_ok"),
}


def render_evidence_block(report: dict, lang: str) -> str:
    """Keep full evidence reachable without interleaving it with the timeline."""
    evidence = as_dict(report.get("crash_evidence"))
    if not evidence:
        body = f'<p class="muted">{esc(tr(lang, "html.label.empty"))}</p>'
    else:
        nodes = dict_items(evidence.get("timeline"))
        signatures = dict_items(evidence.get("signatures"))
        clusters = dict_items(evidence.get("clusters"))
        rules = _rule_dimensions(evidence)
        cross_count = sum(bool(cluster.get("cross_source")) for cluster in clusters)
        body = _timeline(evidence, nodes, rules, lang)
        body += (
            '<div class="cluster-summary">'
            f'<span>{esc(tr(lang, "html.kpi.clusters", n=len(clusters)))}</span>'
            f'<span>{esc(tr(lang, "html.compact.cross", n=cross_count))}</span>'
            f'<span>{esc(tr(lang, "html.compact.single", n=len(clusters) - cross_count))}</span></div>'
            '<div class="filter-feedback" aria-live="polite">'
            f'<span data-empty="events" hidden>{esc(tr(lang, "html.compact.no_events"))}</span>'
            f'<span data-empty="signatures" hidden>{esc(tr(lang, "html.compact.no_signatures"))}</span></div>'
        )
        listing = _event_list(nodes, rules, lang)
        if listing:
            body += details(esc(tr(lang, "html.ev.event_list")), listing, "events-fold")
        if signatures or clusters:
            summary = esc(tr(lang, "html.compact.evidence_details"))
            body += details(summary, _signatures(evidence, lang) + _clusters(evidence, lang), "signals-fold")
    return section("evidence", tr(lang, "html.ev.title"), body, cls="block block-evidence",
                   head=f'<span class="time-title">{esc(tr(lang, "html.ev.timeline"))}</span>')


def _source_stat(label_key: str, source: dict, lang: str) -> str:
    if label_key == "ue_log":
        return tr(lang, "html.ev.ue_logs_stat", scanned=plain_number(source.get("files_scanned")), crash=plain_number(source.get("files_with_crash")))
    if label_key == "crash_context":
        return tr(lang, "html.ev.contexts_stat", n=plain_number(source.get("context_count")))
    if label_key == "wer":
        return tr(lang, "html.ev.wer_stat", kept=plain_number(source.get("relevant_reports")), scanned=plain_number(source.get("reports_scanned")))
    return tr(
        lang, "html.ev.events_stat",
        kept=plain_number(source.get("relevant_events")), scanned=plain_number(source.get("events_scanned_raw")), days=plain_number(source.get("window_days"), "—"),
    )


def _parse_utc(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _timeline_positions(nodes: list[dict]) -> list[tuple[dict, datetime | None, float | None]]:
    """(node, parsed time, 0-100 lane position); an unusable timestamp gets None and stays out of the lanes."""
    stamps = [_parse_utc(node.get("time_utc")) for node in nodes]
    valid = [stamp for stamp in stamps if stamp is not None]
    if not valid:
        return [(node, None, None) for node in nodes]
    first, last = min(valid), max(valid)
    span = (last - first).total_seconds()
    placed: list[tuple[dict, datetime | None, float | None]] = []
    for node, stamp in zip(nodes, stamps):
        if stamp is None:
            placed.append((node, None, None))
        elif span == 0:
            placed.append((node, stamp, 50.0))
        else:
            placed.append((node, stamp, round((stamp - first).total_seconds() / span * 100, 1)))
    return placed


def _timeline(evidence: dict, nodes: list[dict], rules: dict[str, str], lang: str) -> str:
    """One label per source, combining scan status and its time-proportional track."""
    placed = _timeline_positions(nodes)
    summary = as_dict(evidence.get("sources_summary"))
    marks: dict[str, list[str]] = {key: [] for key in _SOURCES}
    for index, (node, _, position) in enumerate(placed, 1):
        if position is None:
            continue
        kind = str(node.get("kind") or "")
        dim = _event_dimension(node, rules)
        attrs = f' data-dim="{esc(dim)}" data-dim-mode="highlight"' if dim else ""
        tip = f"{_source_name(kind, lang)} · {node.get('time_utc') or ''} · {node.get('summary') or ''}"
        css_kind = kind if kind in _SOURCES or kind == _CONTEXT_LANE else "other"
        marks.setdefault(kind, []).append(
            f'<a class="tl-mark kind-{css_kind}" href="#event-{index}"{attrs} '
            f'style="left:{position:g}%" title="{esc(tip)}" aria-label="{esc(tip)}"></a>'
        )
    lanes = []
    for kind, events in marks.items():
        stat, attrs = "", ""
        if kind in _SOURCES and summary:
            key, ready_key = _SOURCES[kind]
            source = as_dict(summary.get(key))
            text = _source_stat(kind, source, lang) if source.get(ready_key) else tr(lang, "html.ev.source_unavailable")
            attrs = f' data-source="{key}"'
            stat = f'<span class="s-stat">{esc(text)}</span>'
        lanes.append(
            f'<div class="lane{"" if events else " off"}" data-kind="{esc(kind)}"{attrs}>'
            f'<div class="lane-label">{esc(_source_name(kind, lang))}{stat}</div>'
            f'<div class="lane-track">{"".join(events)}</div></div>'
        )
    track = f'<div class="timeline" role="group" aria-label="{esc(tr(lang, "html.ev.sources"))}">{"".join(lanes)}</div>'
    stamps = [stamp for _, stamp, _ in placed if stamp is not None]
    if not stamps:
        return track + f'<p class="muted small">{esc(tr(lang, "html.ev.timeline_empty"))}</p>'
    first, last = min(stamps), max(stamps)
    fmt = "%H:%M:%S" if first.date() == last.date() and first != last else "%Y-%m-%d %H:%M:%S"
    end = f"<span>{last.strftime(fmt)}</span>" if first != last else ""
    return (
        track + f'<div class="tl-axis"><span>{esc(tr(lang, "html.ev.timeline_hint"))}</span>'
        f'<div><span>{first.strftime(fmt)}</span>{end}</div></div>'
    )


def _event_list(nodes: list[dict], rules: dict[str, str], lang: str) -> str:
    rows = []
    for index, node in enumerate(nodes, 1):
        dim = _event_dimension(node, rules)
        attrs = f' data-dim="{esc(dim)}" data-dim-mode="hide"' if dim else ""
        context = "" if dim else badge(tr(lang, "html.compact.context"))
        rows.append(
            f'<li id="event-{index}" tabindex="-1"{attrs}><span class="tl-time">{esc(node.get("time_utc"))}</span>'
            f'{badge(_source_name(node.get("kind"), lang))}{context} '
            f'<span class="excerpt">{esc(node.get("summary"))}</span>'
            + (f' <code>{esc(signal_label(node.get("signature_rule_id"), lang) or node.get("signature_rule_id"))}</code>' if node.get("signature_rule_id") else "")
            + "</li>"
        )
    return f'<ol class="tl-list" data-filter-list="events">{"".join(rows)}</ol>' if rows else ""


def _clusters(evidence: dict, lang: str) -> str:
    clusters = dict_items(evidence.get("clusters"))
    if not clusters:
        return ""
    chips = "".join(_cluster_chip(cluster, lang) for cluster in clusters)
    return (
        f'<h3>{esc(tr(lang, "html.ev.clusters", minutes=plain_number(evidence.get("window_minutes"), "—")))}</h3>'
        f'<div class="chips">{chips}</div>'
    )


def _cluster_chip(cluster: dict, lang: str) -> str:
    cross = bool(cluster.get("cross_source"))
    text = tr(
        lang, "html.ev.cluster",
        start=cluster.get("start_utc") or "—", end=cluster.get("end_utc") or "—",
        count=plain_number(cluster.get("event_count")),
    )
    names = " + ".join(_source_name(kind, lang) for kind in as_list(cluster.get("source_kinds")))
    return (
        f'<span class="cluster-chip{" cross" if cross else ""}">'
        f'{badge(tr(lang, "html.ev.cross_source" if cross else "html.ev.single_source"), "hi" if cross else "")}'
        f"{esc(text)}<span class=\"small muted\"> · {esc(names)}</span></span>"
    )


def _signatures(evidence: dict, lang: str) -> str:
    signatures = dict_items(evidence.get("signatures"))
    if not signatures:
        return ""
    cards = "".join(_signature_card(signature, lang) for signature in signatures)
    return f'<h3>{esc(tr(lang, "html.ev.signatures"))}</h3><div data-filter-list="signatures">{cards}</div>'


def _source_label(detail: dict, lang: str) -> str:
    source = detail.get("source_type")
    label = detail.get("source_label")
    if not label or (source and f"（{source}）" in str(label)):
        return _source_name(source, lang)
    return str(label)


def _signature_card(signature: dict, lang: str) -> str:
    """Evidence card: what was seen, how often, from which sources, with the excerpts verbatim."""
    corroborated = bool(signature.get("corroborated"))
    source_details = dict_items(signature.get("sources_detail"))
    excerpts = as_list(signature.get("excerpts"))
    source_rows = "".join(
        f"<li>{esc(_source_label(detail, lang))}："
        f"<code>{esc(detail.get('source_path'))}</code></li>"
        for detail in source_details
    )
    link = signature.get("source_link_url")
    body = (
        '<div class="sig-head">'
        f'<span class="sig-title">{esc(signature.get("title"))}</span>'
        + _level_badge(signature)
        + badge(tr(lang, "html.ev.corroborated" if corroborated else "html.ev.uncorroborated"), "hi" if corroborated else "")
        + '<span class="sig-meta">'
        + esc(tr(lang, "html.ev.occurrences", n=plain_number(signature.get("total_count"))))
        + " · " + esc(tr(lang, "html.ev.weight", n=plain_number(signature.get("weight"))))
        + "</span></div>"
        + '<div class="sig-meta">'
        + esc(tr(lang, "html.ev.first_seen")) + " " + esc(signature.get("first_seen_utc"))
        + " → " + esc(tr(lang, "html.ev.last_seen")) + " " + esc(signature.get("last_seen_utc"))
        + "</div>"
        + '<div class="chips">'
        + "".join(badge(_source_name(kind, lang)) for kind in as_list(signature.get("source_types")))
        + "</div>"
        + (details(esc(counted(tr(lang, "html.ev.source_detail"), len(source_details), lang)), f"<ul>{source_rows}</ul>") if source_rows else "")
        + (details(esc(counted(tr(lang, "html.label.evidence_excerpts"), len(excerpts), lang)), bullets(excerpts, cls="excerpt")) if excerpts else "")
        + (f'<div class="small">{esc(tr(lang, "html.ev.source_link"))}：<code>{esc(link)}</code></div>' if link else "")
    )
    return (
        f'<article class="sig-card" data-dim="{esc(signature.get("category"))}" data-dim-mode="hide">'
        f"{body}</article>"
    )


# ------------------------------------------------------------- device block ---


_VERDICT_KIND = {"满足": "low", "部分满足": "mid"}


def _tail_body(meta_html: str, title: Any, summary: str, full_html: str, title_badge: str = "") -> str:
    """One visible fact and one disclosure per overview card. Only the title and summary are raw text."""
    return (
        f'<div class="tail-summary"><div class="tail-meta">{meta_html}</div>'
        f'<p class="tail-title">{esc(title)}{title_badge}</p></div>'
        + details(esc(summary), full_html, cls="tail-details")
    )


def render_device_block(report: dict, lang: str) -> str:
    """Device profile (Ant Design `Descriptions`): facts as a key/value grid, the tier verdict up front."""
    card = as_dict(report.get("device_card"))
    if not card.get("available"):
        body = f'<p class="muted">{esc(tr(lang, "card.unavailable"))}</p>'
        return section("device", tr(lang, "card.title"), body, cls="block block-device")

    tier = as_dict(card.get("tier"))
    device_rows = facts([(row.get("item"), row.get("value")) for row in dict_items(card.get("device_rows"))])
    full = (
        (f'<p class="anchor">{esc(tier.get("anchor"))}</p>' if tier.get("anchor") else "")
        + (f'<h3>{esc(tr(lang, "card.device"))}</h3>{device_rows}' if device_rows else "")
        + _spec_rows(card, lang)
        + (f'<p class="small">{esc(card.get("verdict"))}</p>' if card.get("verdict") else "")
        + details(esc(tr(lang, "html.device.detail_summary")), _tier_details(tier, lang))
        + _tier_source_line(tier, report, lang)
        + (f'<p class="muted small">{esc(card.get("note"))}</p>' if card.get("note") else "")
    )
    body = _tail_body(_tier_meta(tier, lang), card.get("summary_line"), tr(lang, "html.compact.device.details"), full)
    return section("device", tr(lang, "card.title"), body, cls="block block-device")


def _tier_meta(tier: dict, lang: str) -> str:
    label = tier.get("official_tier_label") or tier.get("recommended_label")
    if label:
        confirmation = tier.get("confirmation_label") or tr(lang, "html.device.confirmation_default")
        value = f'<strong>{esc(label)}</strong>' + badge(confirmation)
    else:
        value = f'<span class="small">{esc(tr(lang, "html.device.tier_missing"))}</span>'
    return f'<span>{esc(_tier_heading(tier, lang))}</span>{value}'


def _spec_rows(card: dict, lang: str) -> str:
    rows = dict_items(card.get("spec_rows"))
    if not rows:
        return ""
    items = "".join(
        '<div class="spec-row"><div>'
        f'<span class="spec-item">{esc(row.get("item"))}</span>'
        f'<div class="spec-ref">{esc(tr(lang, "card.official_recommended"))}：{esc(row.get("official"))}</div>'
        f'<div>{esc(tr(lang, "card.your_device"))}：{esc(row.get("actual"))}</div></div>'
        f"{badge(row.get('verdict'), _VERDICT_KIND.get(str(row.get('verdict')), ''))}</div>"
        for row in rows
    )
    return f'<h3>{esc(tr(lang, "card.spec"))}</h3>{items}'


def _tier_details(tier: dict, lang: str) -> str:
    """Basis, current settings and scope notes: verbatim, but folded away from the first glance."""
    reading = as_dict(tier.get("current_reading"))
    current = tier.get("current_label") or reading.get("summary") or tr(lang, "common.not_available")
    parts = [f"<p><strong>{esc(tr(lang, 'card.tier_current'))}</strong>：{esc(current)}</p>"]
    if reading.get("detail"):
        parts.append(f'<p class="small muted">{esc(tr(lang, "ov.current_detail"))}：{esc(reading.get("detail"))}</p>')
    steps = [str(step) for step in as_list(reading.get("check_steps"))]
    if steps:
        parts.append(numbered(steps, cls="small"))
    if tier.get("reason"):
        parts.append(f"<p><strong>{esc(tr(lang, 'card.tier_reason'))}</strong>：{esc(tier.get('reason'))}</p>")
    adjustments = dict_items(tier.get("adjustments"))
    if adjustments:
        parts.append(
            f"<p><strong>{esc(tr(lang, 'card.tier_adjust'))}</strong></p><ul>"
            + "".join(
                f"<li>{esc(item.get('label'))}：{esc(item.get('from'))} → {esc(item.get('to'))}"
                f"（{esc(tr(lang, 'html.device.adjust_note'))}）</li>"
                for item in adjustments
            )
            + "</ul>"
        )
    parts.append(_stability_options(tier, lang))
    gaps = [str(gap) for gap in as_list(tier.get("tier_gaps"))]
    if gaps:
        parts.append(f"<p><strong>{esc(tr(lang, 'ov.tier_gaps'))}</strong></p>" + bullets(gaps))
    advisory = [str(item) for item in as_list(tier.get("advisory"))]
    if advisory:
        parts.append(f"<p><strong>{esc(tr(lang, 'card.tier_advisory'))}</strong>：{esc('；'.join(advisory))}</p>")
    expected = tier.get("expected_peak_mb")
    if isinstance(expected, (int, float)) and not isinstance(expected, bool) and expected > 0:
        parts.append(f"<p><strong>{esc(tr(lang, 'card.tier_expected'))}</strong>：{esc(f'{round(expected / 1024, 1):g} GB')}</p>")
    notes = [str(note) for note in as_list(tier.get("notes"))]
    if notes:
        parts.append(f"<p><strong>{esc(tr(lang, 'card.tier_note'))}</strong></p>" + bullets(notes))
    return "".join(parts)


def _stability_options(tier: dict, lang: str) -> str:
    options = dict_items(tier.get("stability_candidates"))
    if not options:
        return ""
    parts = [f"<p><strong>{esc(tr(lang, 'html.device.stability_title'))}</strong></p>"]
    for option in options:
        parts.append(
            f'<div class="small"><strong>{esc(option.get("title"))}</strong> '
            f"{badge(tr(lang, 'html.triage.pending'), 'mid')} "
            f'<span class="muted">{esc(option.get("detail"))}</span></div>'
        )
        if option.get("verify"):
            parts.append(f'<div class="small">{esc(tr(lang, "html.actions.verify"))}：{esc(option.get("verify"))}</div>')
        if option.get("rollback"):
            parts.append(f'<div class="small">{esc(tr(lang, "html.device.rollback"))}：{esc(option.get("rollback"))}</div>')
    return "".join(parts)


def _tier_source_line(tier: dict, report: dict, lang: str) -> str:
    source = as_dict(tier.get("source")) or as_dict(as_dict(report.get("official_verification")).get("tier_source"))
    if not source:
        return ""
    web = str(source.get("origin") or "") in ("web_snapshot", "web_snapshot_verified")
    origin = tr(lang, "ov.source_origin_web" if web else "ov.source_origin_builtin")
    meta = [source.get("title") or tr(lang, "html.ov.source_title_default"), source.get("published_at"), source.get("applicable_version"), origin]
    text = " · ".join(esc(value) for value in meta if value)
    url = f" <code>{esc(source.get('url'))}</code>" if source.get("url") else ""
    return (
        f'<div class="cite">{esc(tr(lang, "ov.tier_source"))}：{text}{url}'
        f' · <a href="#official-verification">{esc(tr(lang, "html.device.source_note"))}</a></div>'
    )


# ------------------------------------------------------------- triage block ---


def render_triage_block(report: dict, lang: str) -> str:
    """Pending hypotheses as audit rows: rank, reference strength, matched evidence, verification."""
    triage = as_dict(report.get("triage"))
    if not triage:
        return ""
    hypotheses = dict_items(triage.get("hypotheses"))
    first = hypotheses[0] if hypotheses else {}
    meta = (
        f'<strong>{esc(triage.get("branch_label") or triage.get("branch"))}</strong>'
        + badge(tr(lang, "html.compact.triage.count", n=len(hypotheses)))
    )
    full = (
        f'<h3>{esc(tr(lang, "triage.title"))}</h3>'
        + _triage_meta(triage, lang) + _hypotheses(hypotheses, lang) + _questions(triage, lang)
        + bullets(triage.get("notes"), cls="muted small") + _skipped_probes(triage, lang)
    )
    body = _tail_body(
        meta, first.get("label") or tr(lang, "html.label.empty"), tr(lang, "html.compact.triage.details"),
        full, " " + _strength_badge(first, lang) if first else "",
    )
    head = badge(tr(lang, "html.triage.pending"), "mid")
    return section("triage", tr(lang, "triage.nav"), body, cls="block block-triage", head=head)


def _triage_meta(triage: dict, lang: str) -> str:
    chips = [
        f'<span class="chip">{esc(tr(lang, "html.triage.direction"))}：<strong>{esc(triage.get("branch_label"))}</strong>'
        f" · "
        f"{esc(_translated('html.triage.source', triage.get('branch_source'), lang))}</span>",
        '<span class="chip">'
        + esc(tr(lang, "html.triage.scope_run", n=len(as_list(triage.get("planned_probes")))))
        + " · "
        + esc(tr(lang, "html.triage.scope_skip", n=len(as_list(triage.get("skipped_probes")))))
        + "</span>",
    ]
    keywords = [str(keyword) for keyword in as_list(triage.get("matched_keywords"))]
    if keywords:
        chips.append(f'<span class="chip">{esc(tr(lang, "html.triage.keywords"))}：' + "、".join(esc(k) for k in keywords) + "</span>")
    return '<div class="chips">' + "".join(chips) + "</div>"


def _hypotheses(hypotheses: list[dict], lang: str) -> str:
    if not hypotheses:
        return ""
    heading = f'<h3>{esc(tr(lang, "html.triage.hypotheses"))}</h3>' + scope_note(lang, "html.triage.note")
    return heading + "".join(_hypothesis_row(hypothesis, lang) for hypothesis in hypotheses)


def _strength_badge(hypothesis: dict, lang: str) -> str:
    confidence = str(hypothesis.get("confidence") or "")
    strength = _confidence_label(hypothesis, lang)
    return badge(f"{tr(lang, 'html.triage.strength')} {strength}", KIND_BY_CONFIDENCE.get(confidence, ""))


def _hypothesis_row(hypothesis: dict, lang: str) -> str:
    confidence = str(hypothesis.get("confidence") or "")
    score = hypothesis.get("score")
    score = "—" if score in (None, "") else score
    steps = [str(step) for step in as_list(hypothesis.get("verification"))] or [tr(lang, "html.triage.verify_default")]
    matched = [display_value(key, lang, "clue") for key in as_list(hypothesis.get("matched_evidence"))]
    deferred = [display_value(key, lang, "clue") for key in as_list(hypothesis.get("evidence_deferred"))]
    basis = str(hypothesis.get("basis_note") or "")
    if basis.startswith(("命中证据", "部分证据本次未采集")):
        basis = basis.partition("。")[2]
    summary = f"{esc(tr(lang, 'html.triage.clues'))} · {esc(tr(lang, 'html.triage.verification'))}"
    body = (
        f'<div class="hyp-label">{esc(hypothesis.get("label"))}</div>'
        f'<div class="rank-metrics">{bar(hypothesis.get("score"), KIND_BY_CONFIDENCE.get(confidence, ""))}'
        f'<span class="rank-score">{esc(tr(lang, "html.triage.points", n=score))}</span></div>'
        '<div class="chips">'
        + badge(tr(lang, "html.triage.pending"), "mid")
        + _strength_badge(hypothesis, lang)
        + "".join(badge(f"{tr(lang, 'html.triage.matched')}：{key}") for key in matched)
        + "".join(badge(f"{tr(lang, 'html.triage.deferred')}：{key}", "mid") for key in deferred)
        + "</div>"
        + details(
            summary,
            f'<p class="small">{esc(basis)}</p>' + numbered(steps, cls="small"),
        )
    )
    return (
        f'<article class="hyp-row" data-rank="{esc(hypothesis.get("rank"))}">'
        f'<div class="hyp-no">{num(hypothesis.get("rank"), "")}</div><div>{body}</div></article>'
    )


def _questions(triage: dict, lang: str) -> str:
    questions = dict_items(triage.get("questions"))
    if not questions:
        return ""
    items = "".join(
        f"<li><strong>{esc(question.get('text'))}</strong><ul class=\"small\">"
        + "".join(
            f"<li>{esc(option.get('label'))}</li>"
            for option in dict_items(question.get("options"))
        )
        + "</ul></li>"
        for question in questions
    )
    hint = f'<p class="muted small">{esc(tr(lang, "html.triage.answer_hint_pre"))}</p>'
    return f'<h3>{esc(tr(lang, "html.triage.questions"))}</h3><ul>{items}</ul>{hint}'


def _skipped_probes(triage: dict, lang: str) -> str:
    skipped = dict_items(triage.get("skipped_probes"))
    rows = "".join(f"<li><code>{esc(display_value(item.get('probe'), lang, 'probe'))}</code>：{esc(item.get('reason'))}</li>" for item in skipped)
    if not rows:
        return ""
    return details(esc(tr(lang, "html.triage.skipped", n=len(skipped))), f"<ul>{rows}</ul>")


# ------------------------------------------------------------ actions block ---


_ACTION_KINDS = ("command", "gui", "manual")


def render_actions_block(report: dict, lang: str) -> str:
    """Candidate references (`candidate_reference_only`): what, why, and how to verify or roll back."""
    actions = as_dict(report.get("actions"))
    items = dict_items(actions.get("items"))
    if not items:
        support = _support_bundle(report, lang, heading=False)
        return section("support", tr(lang, "html.actions.bundle"), support, cls="block") if support else ""
    kinds: list[str] = []
    for kind in (*_ACTION_KINDS, *(str(action.get("kind") or "") for action in items)):
        if kind not in kinds and any(str(action.get("kind") or "") == kind for action in items):
            kinds.append(kind)
    groups = "".join(
        f"<h3>{esc(_translated('html.actions.kind', kind, lang))}</h3>"
        + "".join(_action_card(action, lang) for action in items if str(action.get("kind") or "") == kind)
        for kind in kinds
    )
    first = items[0]
    meta = f'<strong>{esc(tr(lang, "html.compact.actions.count", n=len(items)))}</strong>' + _action_flags(first, lang)
    full = (
        f'<h3>{esc(tr(lang, "actions.title"))}</h3>'
        + scope_note(lang, "html.actions.note") + groups + _restart_gate(report, lang) + _support_bundle(report, lang)
    )
    body = _tail_body(meta, first.get("title"), tr(lang, "html.compact.actions.details"), full)
    head = badge(tr(lang, "html.actions.reference"), "mid")
    return section("actions", tr(lang, "html.compact.actions.title"), body, cls="block block-actions", head=head)


def _action_flags(action: dict, lang: str) -> str:
    flags = [_risk_badge(action.get("risk"), lang)]
    if action.get("requires_admin"):
        flags.append(badge(tr(lang, "html.actions.flag.admin"), "mid"))
    if action.get("restart_required"):
        flags.append(badge(tr(lang, "html.actions.flag.restart"), "mid"))
    if action.get("user_confirmation_required"):
        flags.append(badge(tr(lang, "html.actions.flag.confirm")))
    return "".join(flags)


def _action_card(action: dict, lang: str) -> str:
    gui = as_dict(action.get("gui"))
    argv = [str(part) for part in as_list(action.get("argv"))]
    inner = "".join(part for part in (
        f"<p><strong>{esc(tr(lang, 'html.actions.command'))}</strong>：<code>{esc(' '.join(argv))}</code></p>" if argv else "",
        f'<p class="small"><strong>{esc(tr(lang, "html.actions.official_link"))}</strong>：<code>{esc(gui.get("url"))}</code></p>' if gui.get("url") else "",
        f'<p class="small"><strong>{esc(tr(lang, "html.actions.settings_uri"))}</strong>：<code>{esc(gui.get("uri"))}</code></p>' if gui.get("uri") else "",
        numbered(gui.get("steps"), cls="muted small"),
        _labelled_lines(tr(lang, "html.actions.notes"), action.get("notes")),
        _labelled_lines(tr(lang, "html.actions.verify"), action.get("verify")),
        _labelled_lines(tr(lang, "html.actions.rollback"), action.get("rollback")),
        f'<p class="small muted"><strong>{esc(tr(lang, "html.actions.manual_reason"))}</strong>：{esc(action.get("manual_reason"))}</p>' if action.get("manual_reason") else "",
    ) if part)
    return (
        f'<article class="action-card" data-kind="{esc(action.get("kind"))}">'
        f'<div class="action-head"><span class="action-title">{esc(action.get("title"))}</span>{_action_flags(action, lang)}</div>'
        f'<p class="why"><strong>{esc(tr(lang, "html.actions.why"))}</strong>：{esc(action.get("why"))}</p>'
        + details(esc(tr(lang, "html.actions.steps")), inner)
        + "</article>"
    )


def _risk_badge(risk: Any, lang: str) -> str:
    risk = str(risk or "")
    text = tr(lang, f"html.actions.risk.{risk}")
    if text == f"html.actions.risk.{risk}":
        return badge(tr(lang, "html.actions.risk_unknown"))
    return badge(text, KIND_BY_CONFIDENCE.get(risk, ""))


def _labelled_lines(label: str, items: Any) -> str:
    values = [str(value) for value in as_list(items)]
    if not values:
        return ""
    return f'<p class="small muted"><strong>{esc(label)}</strong>：' + " ".join(esc(value) for value in values) + "</p>"


def _restart_gate(report: dict, lang: str) -> str:
    gate = as_dict(report.get("restart_gate"))
    if not gate.get("restart_required"):
        return ""
    names = {a.get("id"): a.get("title") for a in dict_items(as_dict(report.get("actions")).get("items"))}
    ids = [str(names[item]) for item in as_list(gate.get("action_ids")) if names.get(item)]
    rows = f"<li>{esc(gate.get('gate_message'))}</li>"
    if ids:
        rows += f"<li>{esc(tr(lang, 'html.actions.restart_ids'))}：{esc('、'.join(ids))}</li>"
    rows += f"<li>{esc(tr(lang, 'html.actions.restart_note_pre'))}</li>"
    return f'<h3>{esc(tr(lang, "html.actions.restart_gate"))}</h3><div class="callout"><ul>{rows}</ul></div>'


def _support_bundle(report: dict, lang: str, *, heading: bool = True) -> str:
    bundle = as_dict(report.get("support_bundle"))
    if not bundle.get("available"):
        return ""
    attachments = "".join(
        "<li>{label}（{redaction}）→ <code>{path}</code></li>".format(
            label=esc(att.get("label")),
            redaction=esc(tr(lang, "html.actions.redacted" if att.get("redaction_applied") else "html.actions.unredacted")),
            path=esc(att.get("path_hint")),
        )
        for att in dict_items(bundle.get("attachments"))
    )
    inner = (
        f"<p><strong>{esc(tr(lang, 'html.actions.bundle_title'))}</strong>：{esc(bundle.get('ticket_title'))}</p>"
        f'<p class="small muted">{esc(tr(lang, "html.actions.bundle_note"))}</p>'
        + (f"<pre>{esc(bundle.get('ticket_body'))}</pre>" if bundle.get("ticket_body") else "")
        + (f"<ul>{attachments}</ul>" if attachments else "")
    )
    head = f'<h3>{esc(tr(lang, "html.actions.bundle"))}</h3>' if heading else ""
    return head + details(esc(tr(lang, "html.actions.bundle_open")), inner)
