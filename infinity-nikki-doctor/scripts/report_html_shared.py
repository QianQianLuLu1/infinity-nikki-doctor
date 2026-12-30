"""Shared building blocks for the HTML report modules.

Everything here either escapes its input or only emits numeric geometry derived from validated
numbers, so the view modules can compose markup without re-thinking safety field by field.
"""

from __future__ import annotations

import html
import math
from typing import Any

from scripts.report_i18n import DEFAULT_LANG, tr

# The six crash dimensions of `crash_classification` (`scripts/parse_signature_rules.py`).
CANONICAL_DIMENSIONS = (
    "gpu_crash", "cache_corruption", "resource_exhaustion", "init_failure", "scene_or_version_issue", "system_policy",
)
_FALLBACK_DIMENSION_LABELS = {
    "gpu_crash": "GPU 崩溃",
    "cache_corruption": "着色器、管线或资源读取异常",
    "resource_exhaustion": "资源耗尽",
    "init_failure": "初始化失败",
    "scene_or_version_issue": "场景或版本问题",
    "system_policy": "系统与驱动策略",
    "environment": "环境配置",
}
KIND_BY_CONFIDENCE = {"high": "hi", "medium": "mid", "low": "low"}
KIND_BY_EVIDENCE_LEVEL = {"官方资料": "hi", "本机证据": "mid", "技术推断": "low"}
KIND_BY_LEVEL = {"high": "hi", "medium": "mid", "low": "low", "none": "none"}


def is_zh(lang: str | None) -> bool:
    return str(lang or DEFAULT_LANG).lower().startswith("zh")


def esc(value: Any) -> str:
    """HTML-escape one dynamic value; None renders as empty."""
    return html.escape("" if value is None else str(value), quote=True)


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def dict_items(value: Any) -> list[dict[str, Any]]:
    return [item for item in as_list(value) if isinstance(item, dict)]


def num(value: Any, default: str = "—") -> str:
    if isinstance(value, bool):
        return esc(value)
    if isinstance(value, float):
        return esc(f"{value:g}")
    if isinstance(value, int):
        return esc(value)
    return esc(value) if value not in (None, "") else default


class Raw(str):
    """Marker for a pre-escaped HTML fragment (table cells only)."""


def raw(fragment: str) -> Raw:
    return Raw(fragment)


def badge(text: Any, kind: str = "") -> str:
    cls = f"badge {kind}".strip()
    return f'<span class="{cls}">{esc(text)}</span>'


def bullets(items: Any, cls: str = "") -> str:
    """<ul> of verbatim, escaped strings; empty string when there is nothing to list."""
    values = ["" if item is None else str(item) for item in as_list(items)]
    if not values:
        return ""
    class_attr = f' class="{esc(cls)}"' if cls else ""
    return f"<ul{class_attr}>" + "".join(f"<li>{esc(value)}</li>" for value in values) + "</ul>"


def numbered(items: Any, cls: str = "") -> str:
    """<ol> of verbatim, escaped strings; empty string when there is nothing to list."""
    values = ["" if item is None else str(item) for item in as_list(items)]
    if not values:
        return ""
    class_attr = f' class="{esc(cls)}"' if cls else ""
    return f"<ol{class_attr}>" + "".join(f"<li>{esc(value)}</li>" for value in values) + "</ol>"


def table(headers: list[str], rows: list[list[Any]]) -> str:
    """Table inside a horizontal scroll wrapper: a wide table scrolls in place instead of widening the page."""
    out = ['<div class="table-wrap"><table><thead><tr>']
    out += [f"<th>{esc(header)}</th>" for header in headers]
    out.append("</tr></thead><tbody>")
    if not rows:
        out.append(f'<tr><td colspan="{len(headers)}" class="muted">—</td></tr>')
    for row in rows:
        out.append("<tr>" + "".join(f"<td>{cell if isinstance(cell, Raw) else esc(cell)}</td>" for cell in row) + "</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


def facts(pairs: list[tuple[Any, Any]], cls: str = "") -> str:
    """Key/value grid for label-shaped facts (device rows, check results); empty pairs are skipped."""
    cells = [
        f"<div><dt>{esc(label)}</dt><dd>{value if isinstance(value, Raw) else esc(value)}</dd></div>"
        for label, value in pairs
        if label not in (None, "") or value not in (None, "")
    ]
    if not cells:
        return ""
    class_attr = f' class="{cls}"' if cls else ""
    return f"<dl{class_attr}>" + "".join(cells) + "</dl>"


def plain_number(value: Any, default: str = "0") -> str:
    """Number for an i18n placeholder; anything that is not a real number falls back to `default`."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return f"{value:g}"


def section(anchor: str, title: str, body: str, cls: str = "", head: str = "") -> str:
    """Section wrapper; `body` and `head` are fragments the caller has already escaped."""
    if not body:
        return ""
    class_attr = f' class="{esc(cls)}"' if cls else ""
    return f'<section{class_attr} id="{esc(anchor)}"><h2>{esc(title)}{head}</h2>{body}</section>'


def details(summary: str, body: str, cls: str = "", *, opened: bool = False) -> str:
    """Native disclosure; `summary` and `body` are fragments the caller has already escaped."""
    if not body:
        return ""
    class_attr = f' class="{esc(cls)}"' if cls else ""
    # A single unpadded grid child can collapse all the way to zero.
    content = f'<div><div class="body">{body}</div></div>'
    return f'<details{class_attr}{" open" if opened else ""}><summary>{summary}</summary>{content}</details>'


def counted(label: str, count: int, lang: str) -> str:
    """Append the item count to an already-escaped label, with the punctuation of the report language."""
    return f"{label} ({count})" if not is_zh(lang) else f"{label}（{count}）"


def scope_note(lang: str, key: str) -> str:
    """Long positioning note kept verbatim but collapsed, so the first screen stays scannable."""
    return details(esc(tr(lang, "html.label.scope_note")), f'<p class="small">{esc(tr(lang, key))}</p>', cls="scope-note")


def pct(value: Any) -> int:
    """Integer 0-100 for bars; anything that is not a finite real number becomes 0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return 0
    return max(0, min(100, int(value)))


def bar(value: Any, kind: str = "") -> str:
    """Score bar. Its width is the only inline style, and it is always a validated integer."""
    cls = f"bar {kind}".strip()
    return f'<span class="{cls}"><span style="width:{pct(value)}%"></span></span>'


def dimension_label(key: Any, report: dict, lang: str) -> str:
    """i18n first (so `--lang en` is fully translated), then the report's own label, then a fixed fallback."""
    key = str(key or "")
    translated = tr(lang, f"dim.{key}")
    if translated != f"dim.{key}":
        return translated
    dimensions = as_dict(as_dict(report.get("crash_classification")).get("dimensions"))
    label = as_dict(dimensions.get(key)).get("label")
    return str(label or _FALLBACK_DIMENSION_LABELS.get(key, key))


def _card_dimensions(report: dict) -> list[str]:
    """Dimension of every filterable card: ranked causes and merged signatures."""
    signatures = dict_items(as_dict(report.get("crash_evidence")).get("signatures"))
    return [
        *(str(item.get("primary_category") or "") for item in dict_items(report.get("top_reasons"))),
        *(str(item.get("category") or "") for item in signatures),
    ]


def filter_dimensions(report: dict) -> list[str]:
    """Chip dimensions: the six canonical ones plus any dimension the data actually uses.

    Without the union, a card whose dimension is missing from a fixed list is only reachable
    under "all" — the previous renderer hid `environment` and `system_policy` cards that way.
    """
    extras: list[str] = []
    order = as_list(as_dict(report.get("crash_classification")).get("dimension_order"))
    for key in (*order, *_card_dimensions(report)):
        key = str(key or "")
        if key and key not in CANONICAL_DIMENSIONS and key not in extras:
            extras.append(key)
    return [*CANONICAL_DIMENSIONS, *extras]


def dimension_counts(report: dict) -> dict[str, int]:
    """How many ranked causes + merged signatures each dimension carries (shown on the chips)."""
    counts = {dim: 0 for dim in filter_dimensions(report)}
    for key in _card_dimensions(report):
        if key in counts:
            counts[key] += 1
    return counts


def classified_dimensions(report: dict) -> list[tuple[str, dict[str, Any]]]:
    """(key, data) for every dimension the classification lists, in the classification's own order."""
    classification = as_dict(report.get("crash_classification"))
    dimensions = as_dict(classification.get("dimensions"))
    order = [str(key) for key in as_list(classification.get("dimension_order"))] or list(CANONICAL_DIMENSIONS)
    return [(key, as_dict(dimensions.get(key))) for key in order]


def display_value(value, lang, group="read"):
    """Convert known pipeline labels only. Unrecognized source text stays intact."""
    if value is None or value == "":
        return "—"
    if type(value) is bool:
        return tr(lang, "common.yes" if value else "common.no")
    if isinstance(value, dict):
        return ", ".join(f"{key} = {display_value(v, lang)}" for key, v in value.items())
    key = f"{group}.{value}"
    text = tr(lang, key)
    return str(value) if text == key else text
