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
_ORDER = ("game_ping_ms", "packet_loss_pct", "fps", "frame_ms", "gpu_busy_ms", "gpu_pct", "engine_pct", "gpu_c", "hotspot_c", "gpu_mhz", "gpu_w", "vram_mb",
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
                delta_unit = ("pp" if en else "个百分点") if key == "packet_loss_pct" else unit
                desc += (" · Change " if en else " · 首尾变化 ") + f"{metric['delta']:+g} {delta_unit}"
            if "peak_s" in metric:
                desc += (" · Peak at " if en else " · 峰值位置 ") + f"{metric['peak_s']:g} s"
            if "mean_step_ms" in metric:
                desc += (" · Mean / max adjacent difference " if en else " · 相邻读数平均 / 最大差值 ")
                desc += f"{metric['mean_step_ms']:g} / {metric['max_step_ms']:g} ms"
                notes.append("Only adjacent ping samples up to 5 seconds apart are compared." if en else
                             "延迟波动按相邻有效读数的绝对差计算，间隔超过 5 秒的两点跳过。")
            if key == "packet_loss_pct":
                notes.append("Loss is the mean of reported percentages. It does not give a total packet count." if en else
                             "丢包率均值按各次报告的百分比计算，无法据此推算丢包总数。")
                spans = metric.get("positive_spans_s") or []
                if spans:
                    marks = ", ".join((f"{a:g}–{b:g}" if a != b else f"{a:g}") + " s" for a, b in spans)
                    caption = (f"Reported loss in {metric['span_count']} groups. First {len(spans)} from trace start" if en else
                               f"共 {metric['span_count']} 组读数出现丢包，以下为从记录起点算起的前 {len(spans)} 组")
                    notes.append(caption + " · " + marks)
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
    if unit == "FPS" or label in COUNTERS["game_ping_ms"][:2] or label in COUNTERS["packet_loss_pct"][:2]:
        low = 0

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


def _timing_text(pair, en):
    count = pair["count"]
    yield (f"{count} matched readings · " if en else f"共 {count} 组同步读数 · ") + (
        ("Separate sources, within 0.5 s" if en else "不同来源，时间差不超过 0.5 秒") if pair["cross_file"]
        else ("Same timestamps" if en else "同一时刻"))
    if pair.get("incident_at") and pair.get("offset") is not None:
        yield (f'{pair["used"]} pairs fall in the window through the incident. Peaks may occur outside it.'
               if en else f'故障前及当时的有效窗口内有 {pair["used"]} 组读数。整段峰值可能出现在其他时刻。')
    if pair["displayed"]:
        yield ("Displayed FPS in one-second bins." if en else "按秒计算实际显示帧率。")
    if pair.get("note"):
        yield pair["note"]
        yield pair["observation"]
    else:
        yield ("Not enough readings in the relevant time window." if en else "有效时段内读数不足，仅作参考。")
    if pair.get("offset") is not None:
        yield (f'Incident at {pair["offset"]:g} s' if en else f'故障时间在第 {pair["offset"]:g} 秒')


def _paired_chart(pair, en):
    rows = [(t, p, f) for t, p, f in pair["points"] if all(_num(v) for v in (t, p, f))]
    if not rows:
        return ""
    start, end = rows[0][0], rows[-1][0]
    def x(t):
        return 4 + 472 * (t-start)/(end-start) if end > start else 240
    lines, labels = [], []
    for k, label, unit, extreme in ((1, "Game ping" if en else "游戏延迟", "ms", max),
                                     (2, "Frame rate" if en else "帧率", "FPS", min)):
        lo, hi = min(r[k] for r in rows), max(r[k] for r in rows)
        floor = 60 if k == 1 else 135
        def y(v):
            # A narrow FPS range should look steady even beside a large ping spike.
            return floor - (50 * v / hi if hi else 0)
        points = " ".join(f'{x(r[0]):.2f},{y(r[k]):.2f}' for r in rows)
        t = extreme(rows, key=lambda r: r[k])[0]
        v = extreme(lo, hi)
        cap = "Peak at" if en else "最高值出现在"
        if k == 2:
            cap = "Low at" if en else "最低值出现在"
        bounds = f"{lo:g}–{hi:g}" if lo != hi else f"{hi:g}"
        detail = f" · {cap} {t:g} s" if lo != hi else ""
        labels.append(f'<span><strong>{label}</strong> {bounds} {unit}{detail}</span>')
        lines.append(f'<g class="series-{k}"><polyline class="trace-line" points="{points}"/>'
                     f'<circle cx="{x(t):.2f}" cy="{y(v):.2f}" r="3.6"><title>{label} {v:g} {unit} · {t:g} s</title></circle></g>')
    if _num(pair.get("offset")):
        mark = x(pair["offset"])
        lines.append(f'<path class="trace-event" d="M{mark:.2f} 1V145"/>')
    title = "In-game ping and FPS" if en else "游戏延迟与帧率"
    scale = "Both scales start at zero" if en else "两条纵轴均从 0 起"
    notes = "".join(f"<p>{esc(text)}</p>" for text in _timing_text(pair, en))
    return (f'<article class="paired-chart"><h3>{title}</h3>{notes}<figure>'
            + '<figcaption>' + "".join(labels) + '</figcaption>'
            + f'<svg role="img" aria-label="{title}" viewBox="0 0 480 145" preserveAspectRatio="none">'
            + '<path class="trace-grid" d="M4 10H476M4 60H476M4 85H476M4 135H476"/>'
            + "".join(lines) + '</svg>'
            + f'<div class="trace-axis"><span>{start:g} s</span><span>{(start+end)/2:g} s</span><span>{end:g} s</span></div>'
            + f'<div class="trace-note">{scale}</div></figure></article>')


def render_monitoring(report, lang, *, professional=False):
    en = lang == "en"
    content = []
    lines = report.get("analysis", {}).get("scope", {}).get("network_readings", [])
    if lines:
        title = "Network readings" if en else "网络读数"
        content.append(f"<article><h3>{title}</h3>" + "".join(f"<p>{esc(line)}</p>" for line in lines) + "</article>")
    pair = report.get("analysis", {}).get("scope", {}).get("game_timing")
    if pair:
        content.append(_paired_chart(pair, en))
    laptop = report.get("analysis", {}).get("scope", {}).get("laptop")
    if laptop:
        heading = "Laptop checks" if en else "笔记本专项检查"
        notes = "".join(f'<p>{esc(line)}</p>' for line in laptop)
        content.append(f'<article class="laptop"><h3>{heading}</h3>{notes}</article>')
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
    if _num((pair or {}).get("offset")) or any(_num(x) for x in report.get("analysis", {}).get("scope", {}).get("trace_offsets", [])):
        legend = '<span class="trace-legend">' + ("Incident" if en else "故障时刻") + "</span>"
    return f'<div class="traces"><h2>{heading}{legend}</h2>' + "".join(content) + "</div>"


def monitor_markdown(report, lang):
    pair = report.get("analysis", {}).get("scope", {}).get("game_timing")
    if pair:
        yield from ("", "### In-game ping and FPS" if lang == "en" else "### 游戏延迟与帧率", "")
        yield from _timing_text(pair, lang == "en")
    laptop = report.get("analysis", {}).get("scope", {}).get("laptop")
    if laptop:
        yield from ("", "### Laptop checks" if lang == "en" else "### 笔记本专项检查", "")
        for line in laptop:
            yield "- " + line
    for title, subtitle, series, notes, _, _ in monitor_sections(report, lang):
        yield from ("", "### " + title, "", subtitle, "")
        for name, summary, _, _ in series:
            yield f"- **{name}**　{summary}"
        for line in notes:
            yield "- " + line
