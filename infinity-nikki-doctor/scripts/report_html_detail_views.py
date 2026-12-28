"""Drill-down sections of the HTML report.

Everything here backs the first-screen overview: source citations, the full dimension
classification, advice, guide cards and the raw environment / evidence tables. Table-shaped data
stays in tables, prose stays verbatim, and long audit material sits in native `<details>`.
"""

from __future__ import annotations

from typing import Any

from scripts.report_html_shared import (
    KIND_BY_LEVEL,
    as_dict,
    as_list,
    badge,
    bar,
    bullets,
    classified_dimensions,
    counted,
    details,
    dict_items,
    dimension_label,
    display_value,
    esc,
    facts,
    numbered,
    num,
    plain_number,
    raw,
    table,
)
from scripts.report_i18n import runtime_status, tr


def _labels(lang: str, *keys: str) -> list[str]:
    return [tr(lang, key) for key in keys]


# ------------------------------------------------- official verification ---


def render_official_verification(report: dict, lang: str) -> str:
    """Official-verification appendix: citations, open questions and the steps that need the user."""
    ov = as_dict(report.get("official_verification"))
    source = _tier_source(report)
    out = [f'<div class="card"><p class="small">{esc(tr(lang, "ov.candidate_note"))}</p></div>']
    if ov:
        out.append(facts([
            (tr(lang, "ov.status_label"), ov.get("status_label") or tr(lang, "html.ov.generated")),
            (tr(lang, "ov.mode"), display_value(ov.get("mode") or "builtin_baseline", lang)),
            (tr(lang, "ov.checked_at"), ov.get("checked_at") or "—"),
            (tr(lang, "ov.retrieved_at"), ov.get("retrieved_at") or tr(lang, "html.ov.not_retrieved")),
        ]))
    if source:
        out.append(f'<h3>{esc(tr(lang, "ov.tier_source"))}</h3>')
        out.append(facts([
            (tr(lang, "ov.source_title"), source.get("title") or tr(lang, "html.ov.source_title_default")),
            (tr(lang, "ov.source_url"), raw(f"<code>{esc(source.get('url') or '')}</code>")),
            (tr(lang, "ov.published_at"), source.get("published_at") or "—"),
            (tr(lang, "ov.retrieved_at"), source.get("retrieved_at") or "—"),
            (tr(lang, "ov.applicable_version"), source.get("applicable_version") or "—"),
            (tr(lang, "ov.evidence_level"), source.get("evidence_level") or tr(lang, "evidence.官方资料")),
            (tr(lang, "ov.origin"), _origin_text(source, lang)),
        ]))

    # Uncertainty and user checks sit outside this disclosure in the page shell.
    issues = dict_items(ov.get("online_known_issues"))
    if issues:
        out.append(f'<h3>{esc(tr(lang, "ov.online_issues"))}</h3>')
        out.append(table(_labels(lang, "ov.issue_title", "ov.issue_status", "ov.issue_fixed_ver", "ov.issue_url"), [_issue_cells(issue, lang) for issue in issues]))

    notes = dict_items(ov.get("customer_service_notes"))
    if notes:
        out.append(f'<h3>{esc(tr(lang, "ov.cs_notes"))}</h3><div class="card"><ul>')
        for note in notes:
            out.append(f"<li><strong>{esc(note.get('channel'))}</strong>：{esc(note.get('summary'))}")
            out.append(f'<div class="small muted">{esc(note.get("applicability_note"))} · {esc(note.get("retrieved_at") or ov.get("retrieved_at") or "")}</div>')
            if note.get("source_url"):
                out.append(f"<div><code>{esc(note.get('source_url'))}</code></div>")
            out.append("</li>")
        out.append("</ul></div>")

    sources = [item for item in dict_items(ov.get("sources")) if item.get("url")]
    if sources:
        rows = [[
            item.get("category_label") or item.get("category"),
            item.get("title"),
            raw(f"<code>{esc(item.get('url'))}</code>"),
            item.get("published_at") or "—",
            item.get("retrieved_at") or ov.get("retrieved_at") or "—",
            item.get("applicable_version") or "—",
            item.get("evidence_level"),
            tr(lang, "html.ov.access_full" if item.get("content_access") == "full_text" else "html.ov.access_snippet"),
        ] for item in sources]
        out.append(f"<h3>{esc(tr(lang, 'html.ov.sources_index'))}</h3>")
        out.append(table(
            _labels(lang, "html.ov.col_category", "ov.source_title", "ov.source_url", "ov.published_at", "ov.retrieved_at", "ov.applicable_version", "ov.evidence_level", "html.ov.col_access"),
            rows,
        ))

    if not ov and source:
        out.append(f'<p class="small muted">{esc(tr(lang, "ov.source_origin_builtin"))}</p>')
    return "".join(out)


def _tier_source(report: dict) -> dict:
    ov = as_dict(report.get("official_verification"))
    tier = as_dict(as_dict(report.get("device_card")).get("tier"))
    return as_dict(ov.get("tier_source")) or as_dict(tier.get("source"))


def _origin_text(source: dict, lang: str) -> str:
    web = str(source.get("origin") or "") in ("web_snapshot", "web_snapshot_verified")
    return tr(lang, "ov.source_origin_web" if web else "ov.source_origin_builtin")


def _issue_cells(issue: dict, lang: str) -> list[Any]:
    """A fix version is only stated when the official notes actually list one."""
    fixed = issue.get("status") == "fixed_in_version_notes"
    version = (issue.get("fixed_in_version") or tr(lang, "html.ov.no_fix_version")) if fixed else tr(lang, "html.ov.no_fix_version")
    return [
        issue.get("title"),
        tr(lang, "html.ov.issue_fixed" if fixed else "html.ov.issue_acknowledged"),
        version,
        raw(f"<code>{esc(issue.get('source_url'))}</code>"),
    ]


# --------------------------------------------------------- classification ---


def render_classification(report: dict, lang: str) -> str:
    """Every dimension bar, every matched signal (verbatim) and the basis note."""
    classification = as_dict(report.get("crash_classification"))
    classified = classification.get("classification_status") == "classified"
    lead = (dimension_label(classification["leading_dimension"], report, lang) if classification.get("leading_dimension")
            else tr(lang, "html.label.insufficient"))
    status = badge(tr(lang, "html.cls.classified")) if classified else badge(tr(lang, "html.label.insufficient"))
    threshold = esc(tr(lang, "html.cls.threshold", n=plain_number(classification.get("threshold_score"), "—")))
    head = (
        f"<p>{esc(tr(lang, 'html.label.leading'))}: <strong>{esc(lead)}</strong> · {status} · {threshold}</p>"
        f'<p class="small muted">{esc(tr(lang, "table.dimension"))} · {esc(tr(lang, "html.label.score"))} · '
        f'{esc(tr(lang, "table.status"))} · {esc(tr(lang, "html.label.evidence"))}</p>'
    )
    rows = "".join(_dimension_line(key, dim, report, lang) for key, dim in classified_dimensions(report))
    basis = classification.get("basis_note")
    if basis and ("static_env_only" in basis or "证据归类结论" in basis):
        basis = tr(lang, "read.score_explain" if classified else "read.score_empty")
    tail = f'<p class="small muted">{esc(tr(lang, "html.cls.basis"))}：{esc(basis)}</p>' if basis else ""
    empty = f'<p class="empty" data-empty="classification" hidden>{esc(tr(lang, "html.compact.no_classification"))}</p>'
    return head + f'<div data-filter-list="classification">{rows}</div>' + empty + tail


def _dimension_line(key: str, dim: dict, report: dict, lang: str) -> str:
    kind = KIND_BY_LEVEL.get(str(dim.get("level") or ""), "none")
    meta = [f"{num(dim.get('score', 0))}/100"]
    corroborated = dim.get("corroborated_signal_count")
    if corroborated:
        meta.append(tr(lang, "html.cls.corroborated", n=plain_number(corroborated)))
    signals = [str(signal) for signal in as_list(dim.get("matched_signals"))]
    level = display_value(dim.get("level") or dim.get("level_label"), lang)
    return (
        f'<div class="cls-row" data-dim="{esc(key)}" data-dim-mode="hide">'
        f'<div class="cls-head"><span class="cls-name">{esc(dimension_label(key, report, lang))}</span>'
        f"{badge(level, kind)}"
        + "".join(f'<span class="small muted">{esc(item)}</span>' for item in meta)
        + "</div>"
        + bar(dim.get("score", 0), kind)
        + (details(esc(counted(tr(lang, "html.cls.matched_signals"), len(signals), lang)), bullets(signals, cls="small")) if signals else "")
        + "</div>"
    )


# ----------------------------------------------------------------- advice ---


_ADVICE_TIERS = (("immediate", "tier.immediate"), ("needs_confirmation", "tier.needs_confirmation"), ("official", "tier.official"))


def render_advice(report: dict, lang: str) -> str:
    """Three-tier advice summary as three cards side by side."""
    advice = as_dict(report.get("advice_summary"))
    cards = []
    for key, label in _ADVICE_TIERS:
        items = bullets(advice.get(key)) or f'<ul><li class="muted">{esc(tr(lang, "html.label.empty"))}</li></ul>'
        cards.append(f'<div class="card"><h3>{esc(tr(lang, label))}</h3>{items}</div>')
    return '<div class="grid-3">' + "".join(cards) + "</div>"


# ------------------------------------------------------------- guide cards ---


def render_cards(report: dict, lang: str) -> str:
    cards = dict_items(report.get("guide_cards"))
    if not cards:
        return f'<p class="muted">{esc(tr(lang, "html.label.empty"))}</p>'
    out = [f'<p class="small">{esc(tr(lang, "read.references"))}</p>']
    for card in cards:
        steps = bullets(card.get("steps"))
        links = [f'<li class="mono">{esc(_link_text(link))}</li>' for link in dict_items(card.get("links")) if link.get("url")]
        open_attr = " open" if card.get("emphasized") else ""
        out.append(
            f"<details{open_attr}><summary>{esc(card.get('title') or card.get('card_id') or '')}</summary>"
            f'<div class="body"><p>{esc(card.get("summary") or "")}</p>{steps}'
            + (f'<p class="small muted">{esc(card.get("safety_note"))}</p>' if card.get("safety_note") else "")
            + (f'<p class="small"><strong>{esc(tr(lang, "html.label.official_links"))}</strong></p><ul>{"".join(links)}</ul>' if links else "")
            + "</div></details>"
        )
    return "".join(out)


def _link_text(link: dict) -> str:
    """Official links stay inert text: `label: url`, never an anchor."""
    label = str(link.get("label") or "").strip()
    url = str(link.get("url") or "").strip()
    return f"{label}: {url}" if label else url


# ------------------------------------------------------------- environment ---


def render_environment(report: dict, lang: str) -> str:
    system = as_dict(report.get("system"))
    gpu = as_dict(report.get("gpu"))
    storage = as_dict(report.get("storage"))
    body = f"<h3>{esc(tr(lang, 'html.env.system'))}</h3>" + _system_facts(system, gpu, storage, lang)

    adapters = dict_items(gpu.get("adapters"))
    body += "<h3>GPU</h3>" + table(
        ["GPU", tr(lang, "html.table.vendor"), tr(lang, "html.table.gpu_kind"), tr(lang, "html.table.driver"), tr(lang, "html.table.date")],
        [[item.get("name"), item.get("vendor"), display_value(item.get("gpu_kind"), lang), item.get("driver_version"), item.get("driver_date")] for item in adapters],
    )
    body += _overlay(report, lang)
    body += _gpu_usage(report, lang)
    body += _system_policy(report, lang)
    return body


def _system_facts(system: dict, gpu: dict, storage: dict, lang: str) -> str:
    yes, no = tr(lang, "common.yes"), tr(lang, "common.no")
    def answer(value: Any) -> str:
        return yes if value is True else no if value is False else tr(lang, "common.unknown")

    ascii_ok = as_dict(storage.get("path_analysis")).get("is_ascii")
    discrete = gpu.get("has_discrete_gpu") if gpu.get("adapters") else None
    return facts([
        ("OS", " · ".join(str(value) for value in (system.get("os_caption"), system.get("os_build")) if value)),
        (tr(lang, "table.ram_gb"), f"{num(system.get('total_ram_gb'))} GB · {tr(lang, 'html.env.free_ram', n=plain_number(system.get('free_ram_gb'), '—'))}"),
        (tr(lang, "table.pagefile_policy"), display_value(as_dict(system.get("pagefile")).get("policy"), lang)),
        (tr(lang, "table.dgpu"), f"{answer(discrete)} · {tr(lang, 'html.env.physical', n=plain_number(gpu.get('physical_adapter_count'), '—'))}"),
        (tr(lang, "table.install_drive"), " · ".join(str(value) for value in (storage.get("drive"), storage.get("media_type")) if value)),
        (tr(lang, "table.free_gb"), f"{num(storage.get('free_gb'))} GB · {tr(lang, 'html.env.free_60', yn=answer(storage.get('meets_60gb_recommendation')))}"),
        (tr(lang, "table.path_ascii"), " · ".join(str(value) for value in (answer(ascii_ok), storage.get("install_dir")) if value)),
    ])


def _overlay(report: dict, lang: str) -> str:
    overlay = as_dict(report.get("processes"))
    scan = as_dict(overlay.get("window_scan"))
    rows = [[
        item.get("category"), display_value(item.get("weight_tier"), lang), num(item.get("instance_count")), num(item.get("window_hit_count")),
        "、".join(display_value(rule, lang) for rule in as_list(item.get("matched_by"))),
    ] for item in dict_items(overlay.get("items"))]
    scanned = tr(lang, "html.env.windows_scanned", n=plain_number(scan.get("scanned_window_count")))
    return (
        f"<h3>{esc(tr(lang, 'md.overlay_section'))}</h3>"
        f'<p class="small muted">{esc(tr(lang, "html.label.window_scan"))}: {esc(display_value(scan.get("status"), lang))} · {esc(scanned)}</p>'
        + f'<p class="small muted">{esc(tr(lang, "read.overlay_note"))}</p>'
        + table(_labels(lang, "table.overlay", "table.weight", "table.processes", "table.windows", "table.match_method"), rows)
    )


def _gpu_usage(report: dict, lang: str) -> str:
    usage = as_dict(report.get("gpu_usage"))
    if not usage:
        return ""
    body = f"<h3>{esc(tr(lang, 'html.env.gpu_usage'))}</h3>"
    if not usage.get("available"):
        reason = usage.get("reason") or tr(lang, "html.env.gpu_not_run")
        return body + f'<p class="small muted">{esc(tr(lang, "html.env.gpu_usage_missing"))}：{esc(reason)}</p>'
    rows = [[
        item.get("process"), f"{num(item.get('utilization'))}%", num(item.get("engine_count")),
        tr(lang, "common.yes") if item.get("is_game") else tr(lang, "common.no"),
    ] for item in dict_items(usage.get("top"))]
    body += table(_labels(lang, "html.table.process", "html.table.util", "html.table.engines", "html.table.is_game"), rows)
    if usage.get("contention_detected"):
        names = "、".join(str(item.get("process")) for item in dict_items(usage.get("background_consumers")))
        body += f'<p class="small"><strong>{esc(tr(lang, "html.env.gpu_contention"))}</strong>：{esc(names)}</p>'
    else:
        body += f'<p class="small muted">{esc(tr(lang, "html.env.gpu_quiet"))}</p>'
    if usage.get("note"):
        body += f'<p class="small muted">{esc(tr(lang, "read.gpu_note"))}</p>'
    return body


def _system_policy(report: dict, lang: str) -> str:
    policy = as_dict(report.get("system_policy"))
    checks = dict_items(policy.get("checks"))
    if not checks:
        return ""
    rows = [[
        check.get("name"), display_value(check.get("status"), lang), display_value(check.get("value"), lang) or "—", check.get("note"),
    ] for check in checks]
    body = f"<h3>{esc(tr(lang, 'html.env.policy'))}</h3>"
    body += table(_labels(lang, "html.table.check", "html.table.read_state", "html.table.current", "html.table.desc"), rows)
    findings = dict_items(policy.get("findings"))
    if findings:
        body += '<ul class="small">' + "".join(
            f"<li>{badge(tr(lang, 'html.env.finding', severity=display_value(item.get('severity'), lang), evidence_level=item.get('evidence_level')))}"
            f"<strong>{esc(item.get('label'))}</strong>：{esc(item.get('detail'))}</li>"
            for item in findings
        ) + "</ul>"
    else:
        body += f'<p class="small muted">{esc(tr(lang, "html.env.policy_quiet"))}</p>'
    if policy.get("note"):
        body += f'<p class="small muted">{esc(tr(lang, "read.policy_note"))}</p>'
    return body


# ------------------------------------------------------- runtime libraries ---


def render_runtime(report: dict, lang: str) -> str:
    runtime = as_dict(report.get("runtime_libs"))
    if not runtime:
        return f'<p class="muted">{esc(tr(lang, "html.label.empty"))}</p>'
    vc = as_dict(runtime.get("vc_runtime"))
    dotnet = as_dict(runtime.get("dotnet"))
    empty_key = "common.none" if runtime.get("system_dlls") else "common.unknown"
    rows = []
    for arch in ("x64", "x86"):
        item = as_dict(vc.get(arch))
        rows.append([f"VC++ 2015-2022 ({arch})", runtime_status(lang, item), item.get("version") or "—"])
    rows.append([".NET Framework", runtime_status(lang, dotnet), dotnet.get("label") or "—"])
    missing = [f"{as_dict(item).get('name')}({as_dict(item).get('arch')})" for item in as_list(runtime.get("missing_critical"))]
    body = table(_labels(lang, "table.component", "table.status", "table.version"), rows)
    body += f'<p class="small"><strong>{esc(tr(lang, "html.label.missing_dlls"))}</strong>: {esc("、".join(missing) or tr(lang, empty_key))}</p>'
    if runtime.get("note"):
        body += f'<p class="small muted">{esc(runtime.get("note"))}</p>'
    return body


# ---------------------------------------------------------- game config ---


_CONFIG_FILES = (("psoversion", "html.label.psoversion"), ("user_settings", "html.label.settings"))


def render_config(report: dict, lang: str) -> str:
    config = as_dict(report.get("game_config"))
    if not config:
        return f'<p class="muted">{esc(tr(lang, "html.label.empty"))}</p>'
    body = ""
    for key, label in _CONFIG_FILES:
        item = as_dict(config.get(key))
        values = as_dict(item.get("values"))
        body += f"<h3>{esc(tr(lang, label))}</h3>"
        body += f'<p class="small muted">{esc(display_value(item.get("status"), lang))}{" · " + esc(item["path_label"]) if item.get("path_label") else ""}</p>'
        note = str(as_dict(item.get("diagnostics")).get("read_note") or "").strip()
        if not values and note:
            body += f'<p class="small muted">{esc(note)}</p>'
        if values:
            body += table(_labels(lang, "table.item", "table.value"), [[name, value] for name, value in values.items()])
    warnings = [item.get("message") for item in dict_items(config.get("warnings"))]
    if warnings:
        body += f"<h3>{esc(tr(lang, 'html.label.warnings'))}</h3>" + bullets(warnings)
    if config.get("note"):
        body += f'<p class="small muted">{esc(config.get("note"))}</p>'
    return body


# ----------------------------------------------------------------- dumps ---


def render_dumps(report: dict, lang: str) -> str:
    meta = as_dict(as_dict(report.get("crash_evidence")).get("dumps_metadata"))
    structure = as_dict(meta.get("structure"))
    items = dict_items(structure.get("items"))
    if not items:
        return f'<p class="muted">{esc(tr(lang, "html.label.empty"))} · {esc(tr(lang, "read.dump_count", count=plain_number(meta.get("count"))))}</p>'
    rows = [[
        item.get("file_hint"), item.get("arch"), item.get("exception_code"), item.get("exception_name"),
        num(item.get("module_count")), "、".join(str(module) for module in as_list(item.get("top_modules"))),
    ] for item in items]
    body = table(_labels(lang, "table.file", "table.arch", "table.exception", "table.meaning", "table.module", "table.top_module"), rows)
    if structure.get("note"):
        body += f'<p class="small muted">{esc(structure.get("note"))}</p>'
    return body


# ------------------------------------------------------------ deep sampling ---


def render_deep(report: dict, lang: str) -> str:
    deep = as_dict(report.get("deep_profile"))
    if not deep or not deep.get("enabled"):
        return f'<p class="muted">{esc(tr(lang, "html.label.no_deep"))}</p>'
    rows = [[
        item.get("counter"), num(item.get("min")), num(item.get("max")), num(item.get("avg")),
    ] for item in dict_items(deep.get("counters"))]
    body = f'<p class="small muted">{esc(display_value(deep.get("status"), lang))} · {esc(tr(lang, "read.sample", count=plain_number(deep.get("sample_count")), seconds=plain_number(deep.get("duration_sec"))))}</p>'
    body += table(_labels(lang, "table.counter", "table.min", "table.max", "table.avg"), rows)
    findings = dict_items(deep.get("findings"))
    body += f'<h3>{esc(tr(lang, "html.label.deep_findings"))}</h3>'
    if findings:
        body += "<ul>" + "".join(f"<li>{badge(display_value(item.get('severity'), lang))}{esc(item.get('message'))}</li>" for item in findings) + "</ul>"
    else:
        body += f'<p class="muted">{esc(tr(lang, "html.label.empty"))}</p>'
    if deep.get("note"):
        body += f'<p class="small muted">{esc(deep.get("note"))}</p>'
    return body


# ------------------------------------------------------------ probe audit ---


def render_probes(report: dict, lang: str) -> str:
    """The page shell places the probe totals on the outer disclosure."""
    probes = dict_items(report.get("probes"))
    rows = [[
        display_value(probe.get("name"), lang, "probe"), raw(badge(display_value(probe.get("status"), lang), "" if probe.get("status") == "ok" else "mid")),
        num(probe.get("elapsed_ms")), "—" if probe.get("note") == "完成" else probe.get("note"),
    ] for probe in probes]
    return table(_labels(lang, "table.probe", "table.status") + [tr(lang, "read.probe_time"), tr(lang, "table.note")], rows)


# ------------------------------------------------------------------ scope ---


def render_scope(report: dict, lang: str) -> str:
    """Positioning and capability boundary."""
    scope = as_dict(report.get("scope_notice"))
    cards = (
        f'<div class="card"><h3>{esc(tr(lang, "html.scope.title_positioning"))}</h3>'
        f'<p class="small">{esc(tr(lang, "html.scope.positioning"))}</p></div>'
        f'<div class="card"><h3>{esc(tr(lang, "html.scope.covered"))}</h3><p class="small">{esc(scope.get("covered"))}</p></div>'
        f'<div class="card"><h3>{esc(tr(lang, "html.scope.not_covered"))}</h3><p class="small">{esc(scope.get("not_covered"))}</p></div>'
    )
    return cards


def render_optional_advice(report: dict, lang: str) -> str:
    """Hardware-related advice is only allowed in the final section, with its fixed framing."""
    advice = as_dict(report.get("device_card")).get("optional_advice")
    if not advice:
        return ""
    return f'<div class="card"><p>{esc(advice)}</p></div>'
