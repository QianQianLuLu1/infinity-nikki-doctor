"""Bilingual figures and text derived from the same bounded aggregates."""
from __future__ import annotations

from math import isfinite

from scripts.monitor_metrics import COUNTERS
from scripts.player_context import SOURCES
from scripts.report_html_shared import details, esc


_FRAMES = {
    "display": ("实际显示帧", "Displayed frames"),
    "application": ("应用渲染帧的 CPU 起始间隔", "Application CPU start intervals"),
    "present": ("提交帧间隔", "Present intervals"),
    "cpu": ("CPU 帧间隔（帧类型未知）", "CPU frame intervals (unclassified)"),
    "generated": ("生成帧的显示时长", "Generated frame display durations"),
}
_SOURCES = {**SOURCES, "lhm": ("LibreHardwareMonitor 实时", "Live LibreHardwareMonitor"),
            "lhm_csv": ("LibreHardwareMonitor 表格", "LibreHardwareMonitor CSV"),
            "ohm": ("OpenHardwareMonitor 实时", "Live OpenHardwareMonitor"),
            "table": ("监测表", "Sensor table"), "hwinfo": ("HWiNFO", "HWiNFO"),
            "presentmon": ("PresentMon", "PresentMon"), "windows": ("Windows 系统计数器", "Windows system counters")}
_WARNINGS = {
    "incomplete": ("传感器采样提前结束，已保留有效读数。", "Sensor sampling ended early. Only available samples are shown."),
    "sensor_unavailable": ("未读取到可识别的传感器，确认已有工具和本机 WMI 可用，或导入已有记录。", "No supported sensors found. Check the running tool and WMI or import an existing export."),
    "relative": ("只有相对时间，无法定位到故障时刻。", "Relative time only. No incident alignment."),
    "gap": ("故障前后 5 秒内没有读数，已省略故障标记。", "No samples within five seconds. Incident marker omitted."),
    "ambiguous": ("已跳过不能区分设备的同名读数。", "Ambiguous device readings were omitted."),
    "mixed_gpu": ("显卡指标的列数不一致，请逐项核实所属设备。", "GPU column counts differ. Verify each sensor's device."),
    "frame_type": ("记录未标明帧类型，CPU 帧间隔不代表实际显示帧。", "Unknown frame type. CPU intervals do not measure display cadence."),
    "unavailable": ("未获得有效样本，请检查系统计数器能否读取。", "No valid samples. Check counter availability."),
}
_ORDER = ("fps", "frame_ms", "gpu_busy_ms", "gpu_pct", "engine_pct", "gpu_c", "hotspot_c", "gpu_mhz", "gpu_w", "vram_mb",
          "cpu_pct", "cpu_c", "cpu_mhz", "cpu_w", "available_mb", "ram_mb", "pages_sec", "pagefile_pct", "disk_queue")


def _num(value):
    return type(value) in (int, float) and -1e10 <= value <= 1e10 and isfinite(value)


def monitor_sections(report, lang):
    en = int(lang == "en")
    offsets = report.get("analysis", {}).get("scope", {}).get("trace_offsets", [])
    for idx, trace in enumerate(report.get("monitoring", [])):
        source = _SOURCES.get(trace.get("source"), _SOURCES["table"])[en]
        duration = trace["duration_s"]
        count = trace["sample_count"]
        title = f"{idx+1:02d} · {source}"
        span = duration - trace.get("first_s", 0)
        subtitle = f"{count} samples · {span:g} s" if en else f"{count} 组读数 · 跨度 {span:g} 秒"
        if trace.get("start_utc"):
            subtitle += " · " + trace["start_utc"].replace("T", " ").replace("+00:00", " UTC")
        offset = offsets[idx] if idx < len(offsets) else None
        if _num(offset):
            subtitle += f" · Incident +{offset:g} s" if en else f" · 故障发生在第 {offset:g} 秒"
        notes = [_WARNINGS[code][en] for code in trace.get("warnings", []) if code in _WARNINGS]
        if trace.get("skipped"):
            notes.append(f"{trace['skipped']} unusable rows." if en else f"跳过 {trace['skipped']} 行无有效读数的记录。")
        series = []
        for key, pair in _FRAMES.items():
            stat = trace["frames"].get(key)
            if not stat:
                continue
            rates = [f"{stat['count']} frames" if en else f"{stat['count']} 帧"]
            for code, label, unit in (("avg_fps", "Mean" if en else "平均", "FPS"),
                                      ("low_1", "1% Low", "FPS"), ("p95_ms", "P95", "ms"), ("p99_ms", "P99", "ms")):
                if _num(stat.get(code)):
                    rates.append(f"{label} {stat[code]:g} {unit}")
            rates.append((f"{stat['long_count']} intervals" if en else f"{stat['long_count']} 个长帧") +
                         f" (> {stat['long_limit_ms']:g} ms)")
            series.append((pair[en], " · ".join(rates), stat["points"], "ms"))
        if trace["frames"]:
            notes.append(("1% Low uses the slowest 1% of intervals. P95 needs 20 samples, P99 and 1% Low need 100. "
                          "Generated frames are a subset of displayed frames. Never add the two counts.") if en else
                         "1% Low 按最慢 1% 帧的平均间隔计算。P95 至少需要 20 帧，P99 和 1% Low 至少需要 100 帧。生成帧包含在显示帧中，不重复相加。")
        for key in _ORDER:
            metric = trace["metrics"].get(key)
            if not metric:
                continue
            zh, english, unit, _ = COUNTERS[key]
            label = english if en else zh
            desc = f"{metric['min']:g}–{metric['max']:g} {unit} · " + ("Mean " if en else "均值 ") + f"{metric['avg']:g} {unit}"
            if "delta" in metric:
                desc += (" · Change " if en else " · 首尾变化 ") + f"{metric['delta']:+g} {unit}"
            series.append((label, desc, metric["points"], unit))
        if any("delta" in x for x in trace["metrics"].values()):
            notes.append("Change compares the median in the last third with the first third." if en else
                         "首尾变化比较末段和开头各三分之一样本的中位数。")
        yield title, subtitle, series, notes, duration, offset


def _figure(row, duration, offset):
    label, summary, points, unit = row
    points = [(x, y) for x, y in points if _num(x) and _num(y)]
    caption = f'<figcaption><strong>{esc(label)}</strong><span>{esc(summary)}</span></figcaption>'
    if not points or not _num(duration):
        return '<figure>' + caption + '</figure>'
    low, high = min(v for _, v in points), max(v for _, v in points)

    def x_pos(x):
        return 4 + 472 * max(0, min(x, duration)) / max(.0001, duration)

    def y_pos(y):
        return 40 if low == high else 73 - 66 * (y - low) / (high - low)

    line = " ".join(f"{x_pos(x):.2f},{y_pos(y):.2f}" for x, y in points)
    last_x, last_y = points[-1]
    mark = ""
    if _num(offset) and 0 <= offset <= duration:
        pos = x_pos(offset)
        mark = f'<path class="trace-event" d="M{pos:.2f} 1V79"/>'
    chart = (f'<svg role="img" aria-label="{esc(label)} · {esc(summary)}" viewBox="0 0 480 80" preserveAspectRatio="none">'
             '<path class="trace-grid" d="M4 7H476M4 40H476M4 73H476"/>'
             f'<polyline class="trace-line" points="{line}"/>{mark}'
             f'<circle cx="{x_pos(last_x):.2f}" cy="{y_pos(last_y):.2f}" r="3.1"/></svg>')
    axis = (f'<div class="trace-axis"><span>0 s</span><span>{low:g} – {high:g} {esc(unit)}</span>'
            f'<span>{duration:g} s</span></div>')
    return f'<figure>{caption}{chart}{axis}</figure>'


def render_monitoring(report, lang, *, professional=False):
    en = lang == "en"
    content = []
    for title, desc, series, notes, duration, offset in monitor_sections(report, lang):
        figures = [_figure(row, duration, offset) for row in series]
        visible = len(figures) if professional else 4
        charts = '<div class="trace-grid-box">' + "".join(figures[:visible]) + "</div>"
        if len(figures) > visible:
            more = len(figures) - visible
            charts += details(f"Show {more} more metrics" if en else f"查看其余 {more} 项指标",
                              '<div class="trace-grid-box">' + "".join(figures[visible:]) + "</div>")
        notice = "".join(f'<p class="trace-note">{esc(note)}</p>' for note in notes)
        content.append(f'<article><h3>{esc(title)}</h3><p>{esc(desc)}</p>{charts}{notice}</article>')
    if not content:
        return ""
    heading = "Performance over time" if en else "运行趋势"
    legend = ""
    if any(_num(x) for x in report.get("analysis", {}).get("scope", {}).get("trace_offsets", [])):
        legend = '<span class="trace-legend">' + ("Incident" if en else "故障时刻") + "</span>"
    return f'<div class="traces"><h2>{heading}{legend}</h2>' + "".join(content) + "</div>"


def monitor_markdown(report, lang):
    for title, subtitle, series, notes, _, _ in monitor_sections(report, lang):
        yield from ("", "### " + title, "", subtitle, "")
        for name, summary, _, _ in series:
            yield f"- **{name}**　{summary}"
        for line in notes:
            yield "- " + line
