"""Interpret independent observations without promoting a load signal to a crash cause."""
from __future__ import annotations

from scripts.player_context import timestamp
from scripts.monitor_metrics import COUNTERS


def _trends(metrics, t, pairs):
    # Medians of the final and first thirds, never an instantaneous peak.
    notes = []
    flags = set()
    for key, threshold in (("cpu_c", 5), ("gpu_c", 5), ("hotspot_c", 5), ("cpu_mhz", 200),
                           ("gpu_mhz", 200), ("cpu_w", 10), ("gpu_w", 10), ("ram_mb", 512),
                           ("vram_mb", 512), ("available_mb", 512)):
        change = metrics.get(key, {}).get("delta")
        if change is None or abs(change) < threshold:
            continue
        zh, en, unit, _ = COUNTERS[key]
        notes.append(f"{t(zh, en)} {change:+g} {unit}")
        flags.add(key + ("+" if change > 0 else "-"))
    if any(chip + "_thermal" in pairs and chip + "_c+" in flags and chip + "_mhz-" in flags
           for chip in ("cpu", "gpu")):
        flags.add("thermal")
    if "delta" in metrics.get("available_mb", {}) and metrics["available_mb"]["avg"] < 1024:
        flags.add("memory")
    for key, code, threshold in (("cpu_pct", "cpu", 90), ("gpu_pct", "gpu", 95),
                                 ("engine_pct", "engine", 95), ("disk_queue", "disk", 4)):
        series = metrics.get(key, {})
        if (series.get("avg", 0) >= threshold and series.get("count", 0) >= 6 and "delta" in series):
            flags.add(code)
    return notes, flags


def _reading(trace, goal, t):
    metrics, frames = trace["metrics"], trace["frames"]
    notes, signals = _trends(metrics, t, trace.get("aligned_pairs", ()))
    facts = []
    display = frames.get("display")
    if display and display["count"] >= 20:
        rate = display["avg_fps"]
        facts.append(t(f"平均显示帧率 {rate:g} FPS", f"Average displayed rate {rate:g} FPS"))
        if display["long_count"]:
            signals.add("spikes")
            count, peak = display["long_count"], display["max_ms"]
            facts.append(t(f"长帧 {count} 个，最长 {peak:g} ms", f"Long frames {count}, longest {peak:g} ms"))
    elif "fps" in metrics:
        rate = metrics["fps"]["avg"]
        facts.append(t(f"帧率采样均值 {rate:g} FPS", f"Sampled mean rate {rate:g} FPS"))
    else:
        rate = None
    target = goal.get("target_fps")
    if target and rate is not None:
        facts.append(t(f"目标 {target} FPS", f"Target {target} FPS"))
    if target and rate is not None and rate < target * .9 and (
            (display and display["count"] >= 20) or "delta" in metrics.get("fps", {})):
        signals.add("below")
    for key in ("gpu_pct", "cpu_pct", "engine_pct", "available_mb", "disk_queue"):
        if key in metrics:
            zh, en, unit, _ = COUNTERS[key]
            facts.append(f"{t(zh, en)} {metrics[key]['avg']:.1f} {unit}".rstrip())
    return facts, notes, signals


def add_monitoring(result, report, en=False):
    def t(zh, eng):
        return eng if en else zh

    scope = result["scope"]
    if scope.get("system_stop") or scope.get("fatal_hardware_error") or scope.get("network"):
        return result
    goal = report.get("performance_goal") or {}
    character = (report.get("triage") or {}).get("performance_pattern")
    incident = timestamp(result.get("incident_at"))
    offsets, signals, spans = [], set(), []
    for number, trace in enumerate(report.get("monitoring") or [], 1):
        start = timestamp(trace.get("start_utc"))
        if start and trace.get("sample_count"):
            spans.append((start.timestamp() + trace.get("first_s", 0), start.timestamp() + trace["duration_s"]))
        offset = (incident - start).total_seconds() if incident and start else None
        covered = (offset is not None and trace.get("first_s", 0) <= offset <= trace["duration_s"]
                   and "gap" not in trace.get("warnings", []))
        offsets.append(round(offset, 3) if covered else None)
        label = t(f"记录 {number} · ", f"Trace {number} · ")
        if not trace.get("sample_count"):
            result["limitations"].append(label + t("没有可用读数，无法判断负载。", "No usable measurements. Load is unknown."))
            continue
        if incident and not covered:
            result["limitations"].append(label + t("时间未覆盖故障或缺少时区，仅供参考。", "Missing time zone or outside the incident. Background only."))
            continue
        window = trace.get("window") or {}
        aligned = incident and timestamp(window.get("at_utc")) == incident
        segment = window["before"] if aligned else trace
        facts, notes, flags = _reading(segment, goal, t)
        if aligned:
            seconds = window["seconds"]
            period = t(f"故障前 {seconds} 秒内（含当时）· ", f"Up to {seconds} s through the incident · ")
        else:
            period = t("整段统计 · ", "Full trace · ")
        if facts:
            result["basis"].append(label + period + t("，", ", ").join(facts))
        if aligned:
            other, _, _ = _reading(window["after"], goal, t)
            if other:
                result["basis"].append(label + t(f"故障后 {seconds} 秒内（仅供对照）· ",
                                                  f"Up to {seconds} s after the incident (context only) · ")
                                       + t("，", ", ").join(other))
            if not (segment["metrics"] or segment["frames"]):
                result["limitations"].append(label + t("故障前没有可对应的读数。", "No readings near the time before the incident."))
        elif incident:
            result["limitations"].append(label + t("缺少故障前的分段统计，整段读数只作背景。",
                                                   "No pre-incident breakdown. Full-trace averages are background only."))
            continue
        if notes:
            prefix = t("故障前时段，", "Pre-incident interval, ") if aligned else ""
            measured = label + prefix + t("末段与开头相比，", "Last third vs first, ") + t("，", ", ").join(notes)
            if "thermal" in flags and not {"ambiguous", "mixed_gpu"}.intersection(trace["warnings"]):
                result["factors"].insert(0, measured)
            else:
                result["factors"].append(measured)
        if {"ambiguous", "mixed_gpu"}.intersection(trace["warnings"]):
            flags.discard("thermal")
            flags.discard("gpu")
        signals.update(flags)
        if "gpu" in flags and "below" in flags and "gpu_fps" in segment.get("aligned_pairs", []):
            signals.add("gpu_trial")
    if len(spans) > 1:
        common = round(max(0, min(end for _, end in spans) - max(first for first, _ in spans)), 3)
        scope["trace_overlap_s"] = common
        result["factors"].append(t(f"有绝对时间的有效记录共同覆盖 {common:g} 秒。各来源独立统计，只对照相同时间段。",
                                   f"Traces with absolute times overlap by {common:g} s. Compare matching periods only. Statistics stay separate."))
    if goal:
        size = " × ".join(map(str, goal.get("resolution") or []))
        fps = goal.get("target_fps")
        target = " · ".join(s for s in (size, f"{fps} FPS" if fps else "") if s)
        result["basis"].append(t("玩家目标为 ", "Requested target is ") + target)
    if offsets:
        scope["trace_offsets"] = offsets
        result["limitations"].append(t("负载和温度变化只能提供线索。系统读数还包含其他程序的活动。",
                                       "Load and temperature changes are clues. System readings include other programs."))
    if not scope.get("performance"):
        return result

    hint = result["direction"]
    key = "observe"
    if "thermal" in signals:
        key = "thermal"
        hint = t("先对照温度上升和频率下降的时间，核对厂商温度限制、负载变化与通风情况。",
                 "Check whether rising temperatures and falling clocks coincide. Review vendor limits, workload and airflow.")
    elif "memory" in signals or "ram_mb+" in signals or "available_mb-" in signals:
        key = "memory"
        hint = t("核对后台应用与游戏各自的内存变化，看看卡顿是否伴随可用内存减少和换页增加。",
                 "Compare game and background memory use with available RAM and paging during stutters.")
    elif character == "first" or "disk" in signals:
        key = "loading"
        hint = t("先核对区域资源下载和首次着色器编译进度。比较下次正常进入时的等待时长。",
                 "Check area downloads and initial shader compilation. Compare the wait on the next normal visit.")
    elif "gpu_trial" in signals:
        key = "shadow_down"
        hint = t("在「设置 → 图像」记下阴影原值。若还有调整空间，只把阴影调低一档。",
                 "Note the original shadow setting in Settings → Graphics. Lower only shadows by one step if available.")
    elif "vram_mb+" in signals:
        key = "vram"
        hint = t("核对同一张显卡的显存用量与预算，观察切换场景后占用能否回落。",
                 "Compare VRAM used and budget on the same GPU. Check whether usage falls after leaving the scene.")
    elif "cpu" in signals or "engine" in signals:
        key = "load"
        hint = t("先区分游戏和其他应用的负载，核对卡顿时是否有录制或后台任务。", "Separate game load from other apps. Check recording and background jobs at that time.")
    elif "spikes" in signals:
        hint = t("对照长帧发生时间和场景切换、读盘或录制情况。", "Match long frames against scene changes, storage activity or recording.")
    if signals.intersection({"below", "spikes"}):
        result["status"] = "observed"
    if key == "shadow_down":
        result["cause"] = t("显卡在这段记录中负载较高，可以先验证降低阴影能否改善流畅度。",
                            "GPU load was high in this trace. Test whether reducing shadows helps.")
    elif "thermal" in signals:
        result["cause"] = t("同一段记录中温度上升、频率下降。需要核对是否发生降频。",
                            "Temperatures rose while clocks fell. Check for throttling.")
    elif "spikes" in signals:
        result["cause"] = t("记录中出现了显示时间较长的帧，可能对应你感到的短暂停顿。",
                            "Long displayed frames were recorded. They may explain the brief pauses you felt.")
    elif "below" in signals:
        result["cause"] = t("实测平均帧率低于目标。还需要分清是帧率上限、场景负载还是其他因素。",
                            "Average FPS fell below the target. Check the frame cap and scene load.")
    elif signals:
        result["cause"] = t("记录中存在与卡顿有关的线索，仍需对照同一场景核实。",
                            "The trace provides clues about stuttering. Check them in the same scene.")
    scope["performance_step"] = key
    result["direction"] = hint
    return result
