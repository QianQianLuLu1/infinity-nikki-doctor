"""Optional player observations. No attachments, paths, free text or automatic collection."""

from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite
import re

from scripts.collect_processes import OVERLAY_RULES
from scripts.error_guidance import describe_case, normalize_case


# Code -> display names, unit, upper bound for an input sanity check (never a fault threshold).
METRICS = {
    "cpu_c": ("CPU 温度", "CPU temperature", "°C", 150),
    "gpu_c": ("GPU 温度", "GPU temperature", "°C", 150),
    "hotspot_c": ("GPU 热点温度", "GPU hotspot", "°C", 180),
    "cpu_mhz": ("CPU 频率", "CPU clock", "MHz", 12000),
    "gpu_mhz": ("GPU 频率", "GPU clock", "MHz", 12000),
    "cpu_w": ("CPU 功耗", "CPU power", "W", 2000),
    "gpu_w": ("GPU 功耗", "GPU power", "W", 2000),
    "gpu_pct": ("GPU 占用", "GPU load", "%", 100),
    "cpu_pct": ("CPU 占用", "CPU load", "%", 100),
    "ram_mb": ("内存占用", "RAM used", "MB", 4194304),
    "vram_mb": ("显存占用", "VRAM used", "MB", 524288),
    "fps": ("帧率", "Frame rate", "FPS", 5000),
    "game_ping_ms": ("游戏延迟", "In-game ping", "ms", 60000),
    "packet_loss_pct": ("丢包率", "Packet loss", "%", 100),
    "frame_ms": ("帧时间", "Frame time", "ms", 600000),
}
SOURCES = {"game": ("游戏内读数", "In-game readings"), "gamepp": ("游戏加加", "GamePP"), "heybox": ("小黑盒", "HeyBox"),
           "other": ("玩家提供的监测记录", "Player-provided monitoring data")}
FEATURES = {rule["key"]: rule["feature"] for rule in OVERLAY_RULES}
PRODUCTS = {
    "rtss": "RTSS", "afterburner": "MSI Afterburner", "nvidia_overlay": "NVIDIA Share",
    "nvidia_app": "NVIDIA App", "geforce_experience": "GeForce Experience", "discord": "Discord",
    "gamebar": "Xbox Game Bar", "obs": "OBS Studio", "overwolf": "Overwolf", "steam_overlay": "Steam",
    "amd_recording": "AMD Software",
}
STABILITY = {"cooling", "overclock", "undervolt", "xmp", "expo", "power", "memory", "bsod", "reboot", "power_loss"}
STATES = ("confirmed", "improved", "enabled", "disabled", "no_effect")


def timestamp(value):
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        # Normalize nanosecond and Windows time strings for Python 3.10's ISO parser.
        value = re.sub(r"(?<=\d{2}:\d{2}:\d{2})[.,](\d{1,9})(?=Z|[+-])",
                       lambda m: "." + m[1][:6].ljust(6, "0"), value)
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def readings(values):
    if not isinstance(values, dict) or not values or not values.keys() <= METRICS.keys():
        raise ValueError("只填写能核实且单位明确的监测读数")
    for k, v in values.items():
        if type(v) not in (int, float) or not 0 <= v <= METRICS[k][3] or not isfinite(v):
            raise ValueError("监测读数超出范围，请核对原值和单位")
    return dict(values)


def normalize_observations(data):
    if not isinstance(data, dict) or not data.keys() <= {"monitor", "stability", "software", "case"}:
        raise ValueError("只接受已核实的报错、监测读数、稳定性和软件反馈")
    out = {}
    if "case" in data:
        out["case"] = normalize_case(data["case"])
    if "monitor" in data:
        m = data["monitor"]
        if (not isinstance(m, dict) or not m.keys() <= {"at", "source", "readings"}
                or not isinstance(m.get("source"), str) or m["source"] not in SOURCES):
            raise ValueError("请标明监测来源，勿附原始记录")
        at = timestamp(m.get("at"))
        if "at" in m and not at:
            raise ValueError("监测时间需包含时区，无法核实请省略 at")
        out["monitor"] = {"source": m["source"], "readings": readings(m.get("readings"))}
        if at:
            out["monitor"]["at"] = at.isoformat(timespec="seconds")
    if "stability" in data:
        flags = data["stability"]
        if not isinstance(flags, list) or not all(isinstance(x, str) and x in STABILITY for x in flags):
            raise ValueError("稳定性反馈仅填写玩家确认的现象或改动")
        out["stability"] = sorted(set(flags))
    if "software" in data:
        apps = data["software"]
        if (not isinstance(apps, dict) or not apps.keys() <= FEATURES.keys()
                or not all(v in STATES for v in apps.values())):
            raise ValueError("请核对软件名和玩家报告的功能状态")
        out["software"] = dict(apps)
    return out


def metric_label(key, value, en):
    item = METRICS[key]
    return f"{item[int(en)]} {value:g} {item[2]}"


def stability_history(events):
    """Project bounded Windows event properties, never message text or hardware IDs."""
    raw = events.get("memory_result")
    memory = {"status": "unavailable"}
    if isinstance(raw, dict):
        when = timestamp(raw.get("at"))
        if raw.get("empty") is True:
            memory = {"status": "not_found"}
        elif when and type(raw.get("id")) is int and 0 < raw["id"] < 65536:
            memory = {"status": "error" if raw.get("level") in (1, 2) else "recorded",
                      "id": raw["id"], "at": when.isoformat()}
    counts = {"corrected": 0, "severe": 0}
    for ev in events.get("events") or []:
        if not isinstance(ev, dict) or str(ev.get("ProviderName")).lower() != "microsoft-windows-whea-logger":
            continue
        if ev.get("Id") in (17, 19, 47):
            counts["corrected"] += 1
        if ev.get("Id") in (18, 46):
            counts["severe"] += 1
    available = events.get("ok") and events.get("whea_available") is not False
    return {"memory": memory, "whea": counts if available else None}


def _hardware_notes(report, assessment, flags, t):
    history = report.get("stability_history") or {}
    memory = history.get("memory") or {}
    whea = history.get("whea") or {}
    if "whea" in history and history["whea"] is None and flags:
        assessment["limitations"].append(t("未取得 WHEA 硬件错误记录，无法核对事件数量。",
                                           "WHEA records were unavailable. Event counts could not be checked."))
    if whea.get("corrected") or whea.get("severe"):
        counts = (whea["corrected"], whea["severe"])
        assessment["basis"].append(t("查询时段内的 WHEA 记录共含 %d 条已纠正事件、%d 条严重事件。" % counts,
                                     "WHEA events in the queried period include %d corrected and %d severe." % counts))
        if whea["corrected"] > 1 and not assessment["scope"].get("corrected_hardware_error"):
            assessment["limitations"].append(t("多条纠错记录尚未与本次异常对应，只作历史参考。",
                                               "Repeated corrections have not been linked to this incident."))
    if memory.get("status") == "error":
        flags.add("memory")
        label = f"{memory['at']} · {memory['id']}"
        assessment["basis"].append(t(f"Windows 内存诊断曾报告错误（{label}）。请核对当时配置与原记录，不能据此确定故障部件。",
                                     f"Windows Memory Diagnostic logged an error ({label}). Check the original record and configuration. The component is unknown."))
    if flags.intersection({"xmp", "expo", "memory", "tuning", "overclock", "undervolt", "corrected"}):
        config = (report.get("system") or {}).get("memory_configuration") or {}
        if config.get("configured"):
            rates = ", ".join(map(str, config["configured"]))
            assessment["basis"].append(t(f"Windows 报告的内存配置频率读数为 {rates}（ConfiguredClockSpeed）。无法据此确定 XMP 或 EXPO 是否开启。",
                                         f"Windows reports ConfiguredClockSpeed {rates}. This cannot establish whether XMP or EXPO is enabled."))
        if memory.get("status") == "recorded":
            stamp = memory["at"]
            assessment["basis"].append(t(f"找到 Windows 内存诊断记录（{stamp}），请在事件查看器确认结果。",
                                         f"Memory Diagnostic record at {stamp}. Verify the result in Event Viewer."))
        elif memory.get("status") == "not_found":
            assessment["limitations"].append(t("最近 90 天未找到 Windows 内存诊断结果。", "No Windows Memory Diagnostic result in the last 90 days."))
        elif memory.get("status") != "error":
            assessment["limitations"].append(t("未取得 Windows 内存诊断记录。", "Memory Diagnostic records unavailable."))


def add_observations(assessment, report, en):
    """Provide context without changing the confidence, fault type or write eligibility."""
    def t(zh, eng):
        return eng if en else zh

    info = normalize_observations(report.get("observations", {}))
    scope = assessment["scope"]
    basis = assessment["basis"]
    at = timestamp(assessment.get("incident_at"))
    flags = set(info.get("stability", []))
    answers = (report.get("triage") or {}).get("answers") or {}
    if answers.get("overclock") == "yes":
        flags.add("tuning")
    _hardware_notes(report, assessment, flags, t)
    describe_case(assessment, info.get("case"), en)
    monitor = info.get("monitor")
    if monitor:
        data = monitor["readings"]
        recorded = timestamp(monitor.get("at"))
        match = bool(at and recorded and abs((at - recorded).total_seconds()) <= 600)
        scope["monitor_near_incident"] = match
        source = SOURCES[monitor["source"]][int(en)]
        stamp = recorded.strftime("%Y-%m-%d %H:%M:%S UTC") if recorded else t("时间未知", "time unknown")
        values = (", " if en else "、").join(metric_label(k, v, en) for k, v in data.items())
        basis.append(f"{source} ({stamp}) · {values}")
        assessment["limitations"].append(
            t("这组读数在故障前后 10 分钟内。一次读数不足以判断过热、供电不足或硬件故障。",
              "These readings fall within ten minutes of the incident. One sample cannot establish overheating, power trouble or a component fault.")
            if match else t("这组读数无法与本次故障时间对应，仅供参考。",
                            "The readings cannot be matched to the incident time. Use them only as background."))
        if match and any(key.endswith("_c") for key in data):
            flags.add("cooling")
    if scope.get("corrected_hardware_error"):
        assessment["factors"].append(t("同一时段有 WHEA 已更正的硬件错误。Windows 已完成纠错，仍需核对是否反复出现。",
                                       "Windows corrected a WHEA error around this time. Check whether it recurs."))
        flags.add("corrected")
    if scope.get("system_stop") or scope.get("fatal_hardware_error"):
        flags.add("stop")
    if flags:
        scope["stability_checks"] = sorted(flags)
    return assessment


def stability_steps(flags, t, *, has_monitor=False):
    flags = set(flags)
    steps = []
    if "corrected" in flags or "stop" in flags:
        steps.append(t("在「事件查看器 → Windows 日志 → 系统」中核对 WHEA-Logger 的时间、部件和次数。事件 41 只说明曾异常关机。",
                       "In Event Viewer → Windows Logs → System, check WHEA-Logger times, components and frequency. Event 41 only records an unexpected shutdown."))
    # A blue screen alone does not identify any component. Withhold generic
    # hardware checks if a stop is active or we already have a specific lead.
    broad_check = "corrected" in flags and not flags.intersection(
        {"stop", "cooling", "overclock", "undervolt", "tuning", "memory", "xmp", "expo", "power"})
    if "cooling" in flags or broad_check:
        steps.append(t("查看风口是否堵塞。将已有的 CPU、GPU 温度和频率变化与设备厂商的温度限制对照，注意是否同时降频。",
                       "Check for blocked vents. Compare recorded CPU and GPU temperatures with the manufacturer's limits and look for simultaneous clock drops."))
    if flags & {"overclock", "undervolt", "tuning"} or broad_check:
        steps.append(t("核对最近的超频或降压记录。若改过参数，先保存原配置，再由熟悉设备的人按厂商说明检查默认值。不要自行加压。",
                       "Review recent overclocking or undervolting. Save the profile and have a qualified person check factory settings. Do not raise voltages."))
    if flags & {"power", "power_loss"} or broad_check:
        steps.append(t("核对电源适配器规格和外部供电是否稳定。若有断电或异味，停止使用并联系售后，不拆电源。",
                       "Check adapter specifications and external power. Stop using the PC after power loss or a burning smell and contact service. Do not open the PSU."))
    if flags & {"memory", "xmp", "expo", "tuning"} or broad_check:
        steps.append(t("确认内存是否启用 XMP 或 EXPO，查看已有的 Windows 内存诊断结果。若有报错，请让售后核查内存和默认频率。",
                       "Check for XMP or EXPO and review any Windows Memory Diagnostic results. Ask support to check memory and stock speeds if errors were recorded."))
    if not has_monitor and "stop" not in flags:
        steps.append(t("如果已有游戏加加、小黑盒等监测数据，可以在对话中发来隐去个人信息的截图、记录表或文字，注明时间和单位。无需安装软件或重新跑测试。",
                       "If available, share a redacted GamePP, HeyBox or similar screenshot, table or text in chat with times and units. No new software or tests are needed."))
    return steps


def software_check(report, t, *, graphics=False, network=False):
    """Pick one relevant check. A process or window cannot establish feature use."""
    software = normalize_observations(report.get("observations", {})).get("software", {})
    relevant = ({"network"} if network else {"overlay", "recording"} if graphics else set())
    if not relevant:
        return None
    matches = {i.get("key"): i.get("state", "running") for i in (report.get("processes") or {}).get("items", [])
               if isinstance(i, dict) and i.get("key") in FEATURES}
    matches.update(software)
    key = next((k for state in ("confirmed", "improved", "enabled", "running", "window_only")
                for k, v in matches.items() if v == state and FEATURES[k] in relevant), None)
    if not key:
        return None
    state = matches[key]
    product = PRODUCTS.get(key) or {
        "gamepp": t("游戏加加", "GamePP"), "heybox": t("小黑盒", "HeyBox"),
        "accelerator": t("游戏加速器", "game accelerator"), "proxy": t("代理软件", "proxy"),
        "recorders": t("录屏软件", "screen recorder"),
    }[key]
    feature = {"overlay": t("游戏内悬浮窗", "overlay"), "recording": t("录制功能", "recording"),
               "network": t("游戏连接", "game connection")}[FEATURES[key]]
    name = t(f"{product}的{feature}", f"{product} {feature}")
    tested = state in ("confirmed", "improved")
    why = {
        "window_only": t(f"有窗口标题提到{product}，还不能确认程序是否运行。", f"A window mentioned {product}. The app may not be running."),
        "running": t(f"检查时{product}正在运行，无法确定出错时是否使用了这项功能。", f"{product} was running at check time. Feature use at the incident is unknown."),
        "enabled": t(f"你确认当时使用了{name}，它是否影响游戏还需要验证。", f"You reported using {name}. Its effect is unknown."),
        "improved": t(f"你反馈停用{name}后有所好转。一次好转不能确定原因。", f"You reported improvement with {name} off. One test is inconclusive."),
        "confirmed": t(f"你反馈在同一场景反复对照后，问题只在使用{name}时出现。", f"You reported the issue only with {name} active in repeated comparisons."),
    }[state]
    trial = state == "enabled" and not network
    if tested:
        step = t("保持上次有效的设置，记录使用的软件版本和测试结果，无需反复触发故障。", "Keep the working setting. Record versions and results without forcing another failure.")
    elif network:
        step = t("只核对此程序是否处理了游戏连接，记录当时的线路和错误码。不要更改系统代理或关闭安全软件。",
                 "Check only whether it routed the game. Note the route and error code. Leave system proxies and security software unchanged.")
    elif trial:
        step = t(f"记下原设置，保存工作，只暂停{name}。", f"Note the original setting, save your work and pause only {name}.")
    else:
        step = t(f"先核对出错时是否开启了{name}，保持设置不变。", f"Check whether {name} was active then. Keep the settings unchanged.")
    return dict(title=t(f"核对{name}", f"Check {name}"), why=why, steps=[step],
                change=None if not trial else {"overlay": "overlay_off", "recording": "recording_off"}.get(FEATURES[key]),
                impact=t("核对记录即可，无需改设置。", "Review only. No changes needed.") if not trial else
                       t("暂停期间，这项功能暂时不可用。", "The feature will be unavailable while paused."),
                verify=t("对照时间和当时的记录。", "Compare times and observations.") if not trial else
                       t("保持其余设置不变，回到同一场景一次，记录相同症状是否再次出现。", "Retest the same scene once with other settings unchanged and note whether the symptom recurs."),
                rollback=t("没有新改动。", "No new change.") if not trial else
                         t("在该软件中恢复原来的开关状态。", "Restore the original switch in that app."))
