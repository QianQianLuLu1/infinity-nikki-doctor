"""Compare player-supplied in-game ping and FPS before chart downsampling."""
from __future__ import annotations

from bisect import bisect_left
from math import ceil
from statistics import median

from scripts.monitor_metrics import MAX_POINTS, WINDOW_SECONDS
from scripts.player_context import timestamp


def _display_fps(stream):
    """Only actual display intervals, grouped into one-second bins in their own clock."""
    times, values = [], []
    start, total, count = None, 0., 0
    for seconds, duration in zip(*stream):
        if start is None or seconds >= start + 1:
            if count >= 2:
                times.append(start + .5)
                values.append(1000 * count / total)
            start, total, count = int(seconds), 0., 0
        total += duration
        count += 1
    if count >= 2:
        times.append(start + .5)
        values.append(1000 * count / total)
    return times, values


def channels(trace):
    """Transient channel references for the current import only. Never serialize them."""
    fps = trace.series.get("fps")
    displayed = not fps and "display" in trace.intervals
    if displayed:
        fps = _display_fps(trace.intervals["display"])
    return trace.origin, trace.series.get("game_ping_ms"), fps, displayed, trace.series.get("packet_loss_pct")


def _nearest(times, value, *, tie_later=False):
    k = bisect_left(times, value)
    if not k:
        return 0
    if k == len(times):
        return k - 1
    left, right = value - times[k-1], times[k] - value
    if abs(left - right) < 1e-9:
        return k if tie_later else k - 1
    return k - 1 if left < right else k


def _matched(ping, fps, shift, same):
    # A sparse export must not reuse a single FPS sample or extrapolate past either trace.
    pt, pv = ping
    ft, fv = fps
    if not ft or not pt:
        return []
    lo, hi = max(pt[0], ft[0] + shift), min(pt[-1], ft[-1] + shift)
    rows = []
    for i, when in enumerate(pt):
        if not lo <= when <= hi:
            continue
        k = _nearest(ft, when - shift)
        gap = abs(ft[k] + shift - when)
        # Opposite tie breaks keep regular 1 Hz readings matched to the preceding
        # display bin. Choosing the earlier point in both directions loses every pair.
        if gap <= (1e-6 if same else .5 + 1e-9) and _nearest(pt, ft[k] + shift, tie_later=True) == i:
            rows.append((when, pv[i], fv[k], ft[k] + shift))
    return rows


def _plot(rows):
    if len(rows) <= MAX_POINTS:
        indices = range(len(rows))
    else:
        width = ceil((len(rows)-2) / ((MAX_POINTS - 2) // 4))
        keep = {0, len(rows)-1}
        for i in range(1, len(rows)-1, width):
            bucket = range(i, min(i+width, len(rows)-1))
            for column in (1, 2):
                for extreme in (min, max):
                    keep.add(extreme(bucket, key=lambda k: rows[k][column]))
        indices = sorted(keep)
    return [[round(v, 4) for v in rows[k][:3]] for k in indices]


def pair_channels(streams, incident_at=None):
    """Prefer a unique combined series. Separate exports require shared absolute time."""
    both = [row for row in streams if row[1] and row[2]]
    ping = both or [row for row in streams if row[1]]
    fps = both or [row for row in streams if row[2]]
    if len(ping) != 1 or len(fps) != 1:
        return None
    start, delay, _, _ = ping[0][:4]
    origin, _, rate, displayed = fps[0][:4]
    loss = ping[0][4] if len(ping[0]) > 4 else None
    if not both and (not start or not origin):
        return None
    shift = (origin - start).total_seconds() if not both else 0
    rows = _matched(delay, rate, shift, bool(both))
    if not rows:
        return None
    when = timestamp(incident_at)
    offset = (when-start).total_seconds() if start and when else None
    focus = rows
    if when:
        focus = []
        if offset is not None and rows[0][0] <= offset <= rows[-1][0]:
            # A paired FPS reading may be slightly later than the ping. A binned
            # display reading represents a full second, centered on its timestamp.
            radius = .5 if displayed else 0
            focus = [r for r in rows if offset - WINDOW_SECONDS <= min(r[0], r[3] - radius)
                     and max(r[0], r[3] + radius) <= offset]
        if not focus or offset - focus[-1][0] > 5:
            focus, offset = [], None
    result = {"pattern": "insufficient", "points": _plot(rows), "count": len(rows),
              "used": len(focus), "offset": offset, "cross_file": not bool(both), "displayed": bool(displayed),
              "incident_at": when.isoformat() if when else None}
    if len(focus) < 6 or focus[-1][0] - focus[0][0] < 10:
        return result
    edge = len(focus) // 3
    left, right = focus[:edge], focus[-edge:]
    p, f = [median(row[k] for row in left) for k in (1, 2)]
    end_p, end_f = [median(row[k] for row in right) for k in (1, 2)]
    # Illustrative change thresholds, never a network quality or hardware limit.
    ping_up = end_p - p >= max(30, p * .5)
    fps_down = f - end_f >= max(5, f * .1)
    pattern = ("both" if fps_down else "network") if ping_up else ("performance" if fps_down else "stable")
    if loss:
        # Only attach loss from the ping source at the exact paired times.
        # A dropout in another trace may involve an entirely different route.
        samples = dict(zip(*loss))
        matched = [samples[r[0]] for r in focus if r[0] in samples]
        if matched:
            result.update(loss_max_pct=round(max(matched), 3), loss_count=len(matched))
            if max(matched) > 0:
                pattern = "both" if fps_down else "network"
    result.update(pattern=pattern, ping=[round(p, 1), round(end_p, 1)], fps=[round(f, 1), round(end_f, 1)])
    return result


def _network_stats(result, report, en):
    """Only a player-supplied percentage measures loss. A gap is never evidence of loss."""
    traces = report.get("monitoring") or []
    single = ((report.get("observations") or {}).get("monitor") or {}).get("readings") or {}
    incident = timestamp(result.get("incident_at"))
    offsets = result["scope"].get("trace_offsets") or []
    measured_loss = "packet_loss_pct" in single
    has_ping = "game_ping_ms" in single
    lines = []
    for idx, trace in enumerate(traces):
        full = trace.get("metrics", {})
        if not {"packet_loss_pct", "game_ping_ms"}.intersection(full):
            continue
        has_ping |= "game_ping_ms" in full
        measured_loss |= "packet_loss_pct" in full
        label = (f"Trace {idx+1}" if en else f"记录 {idx+1}")
        if incident:
            window = trace.get("window") or {}
            offset = offsets[idx] if idx < len(offsets) else None
            segment = window.get("before", {}).get("metrics", {})
            if offset is None or timestamp(window.get("at_utc")) != incident:
                segment = {}
            metrics = {k: m for k, m in segment.items() if "last_s" in m and 0 <= offset - m["last_s"] <= 5}
            label += " · Up to 30 s through the incident" if en else " · 故障前 30 秒内，含当时"
            if "packet_loss_pct" in full and "packet_loss_pct" not in metrics:
                lines.append(label + (" · No aligned loss readings." if en else " · 没有可对应的丢包率读数。"))
        else:
            metrics = full
            label += " · Full trace" if en else " · 整段记录"
        parts = []
        ping, loss = metrics.get("game_ping_ms"), metrics.get("packet_loss_pct")
        if ping:
            parts.append(("Ping mean / peak " if en else "延迟均值 / 峰值 ") + f"{ping['avg']:g} / {ping['max']:g} ms")
            if "mean_step_ms" in ping:
                parts.append(("Mean absolute step " if en else "相邻平均差值 ") + f"{ping['mean_step_ms']:g} ms")
            else:
                parts.append("Insufficient adjacent readings" if en else "相邻读数不足，无法评估波动")
        if loss:
            parts.append(("Reported loss mean / peak " if en else "丢包率均值 / 峰值 ") + f"{loss['avg']:g}% / {loss['max']:g}%")
        if parts:
            lines.append(" · ".join([label, *parts]))
    result["basis"].extend(lines)
    if not measured_loss and (has_ping or result["scope"].get("network")):
        result["limitations"].append("Packet loss unmeasured. Ping cannot establish packet loss." if en else
                                     "丢包率未测量，无法从延迟推算。")
    if lines:
        result["scope"]["network_readings"] = lines


def add_timing(result, report, en):
    scope = result["scope"]
    if scope.get("system_stop") or scope.get("fatal_hardware_error") or not (
            scope.get("performance") or scope.get("network")):
        return result
    _network_stats(result, report, en)
    traces = report.get("monitoring") or []
    if not any("game_ping_ms" in t.get("metrics", {}) for t in traces):
        return result
    pairs = [t["game_timing"] for t in traces if t.get("game_timing")]
    if len(pairs) != 1 or timestamp(pairs[0].get("incident_at")) != timestamp(result.get("incident_at")):
        result["limitations"].append("Select one in-game ping and one FPS source with overlapping timestamps." if en else
                                     "请选择各一份时间可对应的游戏延迟与帧率记录。现有数据仅分开展示。")
        return result
    pair = pairs[0]
    scope["game_timing"] = pair
    pattern = pair["pattern"]
    if pattern == "insufficient":
        result["limitations"].append("Too few matching samples or no coverage of this incident." if en else
                                     "同步读数不足或未覆盖本次故障，不能判断延迟与帧率的变化。")
        return result
    p, f = pair["ping"], pair["fps"]
    trend = f"{p[0]:g} → {p[1]:g} ms · {f[0]:g} → {f[1]:g} FPS"
    messages = {
        "both": ("游戏延迟升高且帧率下降，分别核对网络和设备负载。", "Ping rose and FPS fell. Check the connection and device load separately."),
        "network": ("游戏延迟升高，帧率未明显下降。优先核对网络波动。", "Ping rose without a clear FPS drop. Check connectivity first."),
        "performance": ("帧率下降，游戏延迟未明显升高。优先核对设备负载。", "FPS fell without a clear ping rise. Check device load first."),
        "stable": ("首尾未见明显延迟升高或掉帧，继续核对长帧和资源加载。", "No clear ping rise or FPS drop between segments. Check long frames and loading."),
    }
    observation = messages[pattern][int(en)]
    if pair.get("loss_max_pct", 0) > 0:
        observation = (("Loss was reported alongside an FPS drop. Review both the connection and device load." if en else
                        "同一时段有丢包记录且帧率下降，分别核对网络和设备负载。") if pattern == "both" else
                       ("Loss was reported without a clear FPS drop. Check the connection first." if en else
                        "同步读数中出现丢包，帧率未明显下降。先核对网络波动。"))
        trend += (" · Peak reported loss " if en else " · 同步丢包率峰值 ") + f"{pair['loss_max_pct']:g}%"
    if pattern != "stable" and result.get("status") == "insufficient":
        result["status"] = "observed"
    period = (("Up to 30 s through the incident" if en else "故障前 30 秒内，含当时") if pair.get("incident_at")
              else ("Paired interval" if en else "共同采样时段"))
    note = period + (" · first and last third medians · " if en else " · 首尾各三分之一的中位数 · ") + trend
    scope["game_timing"] = dict(pair, note=note, observation=observation)
    result["basis"].insert(0, note)
    result["limitations"].append("These paired readings do not identify the cause or a server outage." if en else
                                 "同期变化只能提供排查方向，不能确定故障原因或区服状态。")
    if scope.get("network") in ("login_fail", "disconnect"):
        result["factors"].insert(0, observation)
    elif scope.get("network") or scope.get("performance_step") in (None, "observe", "shadow_down"):
        result["cause"] = observation
        result["direction"] = {
            "network": ("核对同一时段其他应用的网络表现，以及游戏是否出现回弹或延迟响应。",
                        "Check whether other apps had network issues at the same time and whether the game rubber-banded."),
            "performance": ("核对掉帧时的显卡和处理器负载，留意是否正在切换场景或加载资源。",
                            "Review GPU and CPU load during frame drops and check for a scene change or asset loading."),
            "both": ("分别对照其他应用的网络表现与游戏负载，每次只改变一项。",
                     "Compare connectivity in other apps and game load separately. Change one thing at a time."),
            "stable": ("对照卡顿时刻与短时延迟峰值、长帧或资源加载，首尾稳定仍可能有短时波动。",
                       "Check for brief ping spikes, long frames or asset loading around the stutter."),
        }[pattern][int(en)]
        if scope.get("performance"):
            scope["performance_step"] = "observe"
    else:
        result["factors"].insert(0, observation)
    return result
