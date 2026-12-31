"""Offline figures and equivalent text for the selected local calendar months."""
from __future__ import annotations

from math import ceil

from scripts.diagnosis_summary import OUTCOMES
from scripts.report_html_shared import esc
from scripts.report_telemetry import _SOURCES
from scripts.scene_guidance import SCENES
from scripts.triage_symptom_branches import branch_label

_OUTCOMES = ("recurred", "no_recurrence", "inconclusive")
_METRICS = {"sample_fps": ("采样帧率", "Sampled frame rate", "FPS"),
            "display_fps": ("显示帧率", "Displayed frame rate", "FPS"),
            "vram_mb": ("显存占用", "VRAM use", "MB")}
_BASIS = {"incident": ("故障前读数，按故障月份", "Before the incident, by incident month"),
          "test": ("整段读数，按复测开始月份", "Full recording, by retest start month"),
          "report": ("整段读数，按报告月份", "Full recording, by report month")}


def _month(row):
    return row["month"] + ("*" if row["partial"] else "")


def _figure(metric, title, months, samples, legend, en):
    """Each element of samples is a tuple of values for one month, or None for a gap."""
    peak = max(max(sample) for sample in samples if sample is not None)
    step = 10 ** max(0, len(str(int(peak))) - 2)
    ceiling = 2 * step * max(1, ceil(peak / (2 * step)))
    width = 600 / len(months)
    shapes = ['<path class="history-grid" d="M0 8H600M0 58H600M0 108H600"/>']
    labels, line, dots = [], [], []
    previous = None
    for i, (month, sample) in enumerate(zip(months, samples)):
        x = width * (i + .5)
        label = _month(month)
        short = label if len(months) <= 3 else label[5:]
        labels.append(f'<span title="{esc(label)}">{esc(short)}</span>')
        if sample is None:
            shapes.append(f'<path class="history-gap" d="M{x-5:.2f} 58h10"/>')
            previous = None
            continue
        if metric in _METRICS:
            value, = sample
            point = f"{x:.2f} {108 - 100 * value / ceiling:.2f}"
            if previous is not None:
                line.append(f'<path class="history-line" d="M{previous}L{point}"/>')
            previous = point
            # Round, non-scaling strokes keep markers circular at every aspect ratio.
            dots.append(f'<path class="history-point" d="M{point}h.01">'
                        f'<title>{esc(label)} · {value:.12g} {esc(_METRICS[metric][2])}</title></path>')
            continue
        # Separate positions and outlines keep retest categories identifiable in grayscale.
        bar = min(30, .73 * width / len(sample))
        for j, value in enumerate(sample):
            if not value:
                continue
            left = x + (j - len(sample) / 2 + .085) * bar
            height = 100 * value / ceiling
            tooltip = f"{label} · {legend[j]} · {value}"
            shapes.append(f'<rect class="history-bar{j}" x="{left:.2f}" y="{108-height:.2f}" '
                          f'width="{bar*.83:.2f}" height="{height:.2f}" rx="1.6">'
                          f'<title>{esc(tooltip)}</title></rect>')
    caption = "".join(f'<span class="history-key{j}">{esc(name)}</span>' for j, name in enumerate(legend))
    key = ("* partial month" if en else "* 仅覆盖该月部分日期") if any(m["partial"] for m in months) else ""
    gap = ("— no data" if en else "— 无记录") if None in samples else ""
    note = "　".join(filter(None, (gap, key)))
    period = " – ".join(dict.fromkeys((months[0]["month"], months[-1]["month"])))
    summary = f"{title} · {period} · " + ("Values in the table below" if en else "数值见下表")
    dense = " dense" if len(months) > 7 else ""
    return ('<figure class="history-chart">'
            f'<figcaption><b>{esc(period)}</b>{caption}<span>{esc(note)}</span></figcaption>'
            '<div class="history-plot">'
            f'<div class="history-scale" aria-hidden="true"><span>{ceiling}</span>'
            f'<span>{ceiling//2}</span><span>0</span></div>'
            f'<svg role="img" data-metric="{esc(metric)}" aria-label="{esc(summary)}" '
            'viewBox="0 0 600 116" preserveAspectRatio="none">'
            + "".join(shapes + line + dots) + '</svg>'
            + f'<div class="history-months{dense}" aria-hidden="true">' + "".join(labels) + '</div>'
            + '</div></figure>')


def _performance_view(group, months, month, en):
    from scripts.quality_advice import LABELS, LEVELS

    def t(zh, eng):
        return eng if en else zh

    metric = group["metric"]
    name, unit = _METRICS[metric][en], _METRICS[metric][2]
    median = t("月度中位数", "Monthly median") + f" ({unit})"
    points = {p["month"]: p for p in group["points"]}
    samples, rows = [], []
    for m in months:
        point = points.get(m["month"])
        samples.append((point["median"],) if point else None)
        if point:
            rows.append([_month(m), f'{point["median"]:.12g}', point["count"]])
    title = name + " · " + SCENES[group["scenario"]][en]
    source = (t("显示帧统计", "Displayed frames") if group["source"] == "display" else
              _SOURCES.get(group["source"], ("来源不明", "Unknown source"))[en])
    width, height = group["resolution"]
    when, value, count = rows[-1]
    lead = t(f"{when} 中位数 {value} {unit}，共 {count} 条记录。",
             f"{when} median {value} {unit} ({count} {'record' if count == 1 else 'records'}).")
    conditions = " · ".join((branch_label(group["branch"], en), t("游戏版本 ", "Game ") + group["version"],
                             f"{width} × {height}", t("目标 ", "Target ") + str(group["target_fps"]) + " FPS",
                             source, _BASIS[group["basis"]][en]))
    device = group["device"]
    rig = " · ".join((device["gpu"], t("驱动 ", "Driver ") + device["driver_version"], device["cpu"],
                      f'{device["ram_gb"]:g} GB', "Windows " + device["os_build"]))
    settings = group["settings"]
    labels = [f"{pair[en]} {LEVELS[en][int(settings[key])]}" for key, pair in LABELS.items() if key in settings]
    for key, names in (("FrameRateLimit", ("帧率上限", "Frame cap")), ("ResolutionSizeX", ("宽度", "Width")),
                       ("ResolutionSizeY", ("高度", "Height"))):
        if key in settings:
            labels.append(f"{names[en]} {settings[key]}")
    return dict(title=title, lead=lead, figure=_figure(metric, title, months, samples, [median], en),
                tables=[(t("可比读数", "Comparable readings"), [month, median, t("有效记录数", "Records")], rows)],
                notes=[conditions, rig, " · ".join(labels) or
                       t("未读到画质设置，无法确认各项都相同。", "Graphics settings unavailable. Some differences may be unknown.")])


def trend_views(trends, en):
    """The caller escapes ordinary text and emits only the generated figure as HTML."""
    months = trends.get("months")
    if not months:
        return
    month = "Month" if en else "月份"
    if any(m["partial"] for m in months):
        month += " (* partial)" if en else "（* 为不完整月）"
    crashes = [(m["crashes"],) if m["crashes"] is not None else None for m in months]
    if any(crashes):
        title = "Monthly crashes" if en else "月度闪退记录"
        label = "Distinct crashes" if en else "闪退次数"
        lead = ("Each incident counts once in its local month. Counts do not measure crashes per hour played." if en
                else "按故障发生的本地月份统计，同一次闪退只计一次。缺少总游玩时长，无法计算闪退率。")
        rows = [[_month(m), *v] for m, v in zip(months, crashes) if v]
        yield dict(title=title, lead=lead, figure=_figure("crashes", title, months, crashes, [label], en),
                   tables=[("Months with records" if en else "有记录的月份", [month, label], rows)])

    retests = [tuple(m["retests"][key] for key in _OUTCOMES) if m["retests"] else None for m in months]
    if any(retests):
        title = "Monthly retest outcomes" if en else "月度复测结果"
        labels = [OUTCOMES[key][en] for key in _OUTCOMES]
        total = sum(sum(sample) for sample in retests if sample)
        lead = (f"Retests recorded by start month · {total} in total. Conflicting reports count as inconclusive." if en
                else f"共 {total} 轮，按复测开始的本地月份统计。反馈相互矛盾时记为结果不明。")
        rows = [[_month(m), *v] for m, v in zip(months, retests) if v]
        yield dict(title=title, lead=lead, figure=_figure("retests", title, months, retests, labels, en),
                   tables=[("Retest counts" if en else "复测轮数", [month, *labels], rows)])

    if not trends.get("series"):
        yield dict(title="Performance trends" if en else "性能趋势",
                   lead=("A trend needs comparable readings from at least two months. See individual readings below."
                         if en else "至少需要两个月的同条件读数才能绘制趋势。已有的单次读数可在下方查看。"))
    for group in trends.get("series", ()):
        yield _performance_view(group, months, month, en)


CSS = """
.history-chart{margin:16px 0 0;padding:14px 18px 10px;border:1px solid var(--seam,var(--line));
 border-radius:12px;break-inside:avoid;--hist-rose:#a64a69;--hist-green:#146b62;--hist-slate:#596782}
.history-chart figcaption{display:flex;flex-wrap:wrap;gap:6px 16px;align-items:center;font-size:13px}
.history-chart figcaption span{display:inline-flex;align-items:center;gap:6px}
.history-chart figcaption span:last-child{margin-left:auto;color:var(--muted)}
.history-chart figcaption [class^=history-key]::before{content:"";width:10px;height:10px;
 border-radius:2px;box-sizing:border-box;border:1px solid var(--hist-rose);background:var(--hist-rose)}
.history-chart figcaption .history-key1::before{border:2px solid var(--hist-green);background:white}
.history-chart figcaption .history-key2::before{border:2px dashed var(--hist-slate);background:#e4e9f1}
.history-plot{display:grid;grid-template-columns:auto minmax(0,1fr);column-gap:10px;margin-top:10px;
 color:var(--muted);font-size:12px}
.history-scale{display:flex;flex-direction:column;justify-content:space-between;align-items:end;line-height:1.8}
.history-plot svg{width:100%;height:154px;display:block}
.history-plot path,.history-plot rect{vector-effect:non-scaling-stroke}
.history-grid{stroke:var(--seam,var(--line));fill:none}
.history-gap{stroke:currentColor;stroke-width:1.5}
.history-line,.history-point{fill:none;stroke:var(--hist-rose);stroke-width:2.5;stroke-linecap:round}
.history-point{stroke-width:9}
.history-bar0{fill:var(--hist-rose);stroke:var(--hist-rose)}
.history-bar1{fill:white;stroke:var(--hist-green);stroke-width:2}
.history-bar2{fill:#e4e9f1;stroke:var(--hist-slate);stroke-width:2;stroke-dasharray:4 2}
.history-months{grid-column:2;display:flex;line-height:1.45}
.history-months span{flex:1 1 0;min-width:0;text-align:center;white-space:nowrap}
@media screen and (max-width:520px){
 .history-chart{padding:10px}.history-chart figcaption{gap:4px 10px}
 .history-chart figcaption span:last-child{margin-left:0}
 .history-plot{column-gap:6px;font-size:11px}
 .history-months.dense span:nth-child(even):not(:last-child),
 .history-months.dense span:nth-last-child(2){visibility:hidden}
}
@media (forced-colors:active){.history-chart{--hist-rose:CanvasText;--hist-green:CanvasText;--hist-slate:CanvasText}
 .history-chart svg,.history-chart figcaption [class^=history-key]::before{forced-color-adjust:none}
 .history-chart figcaption .history-key1::before,.history-chart figcaption .history-key2::before,
 .history-bar1,.history-bar2{background:Canvas;fill:Canvas}
 .history-grid{stroke:GrayText}.history-gap{stroke:CanvasText}}
@media print{
 .history-chart{padding:8px;print-color-adjust:exact}.history-plot svg{height:104px}
 .monthly-values::details-content{content-visibility:visible}
 .monthly-values summary{display:none}
}
"""
