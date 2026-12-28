"""Explain one incident from dated source records. No I/O or mutation.

Scores and candidate actions are deliberately not inputs to this decision. The
same occurrence may produce many matches, including secondary symptoms. Only
the selected incident supplies the evidence handed to the repair planner.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from math import isfinite
from typing import Any

from scripts.parse_crash_correlator import compare_driver_versions
from scripts.parse_quality_budget import gpu_model, graphics_trial
from scripts.player_context import add_observations
from scripts.network_advice import assess_network, NETWORK_BRANCHES
from scripts.performance_advice import add_monitoring, add_laptop
from scripts.game_timing import add_timing
from scripts.scene_guidance import scene_check, pattern_check
from scripts.parse_signature_rules import get_rule
from scripts.triage_evidence import missing_system_dlls, missing_vc_arches


# Explicit allocation/read/load failures are more specific than a subsequent
# graphics failure. A module in a stack, low RAM, WHEA and settings are context.
_FAULTS = {
    "memory": ("out_of_memory_explicit", "crashcontext_oom_flag"),
    "pak": ("pak_iostore_corruption",),
    "dll": ("dll_not_found_or_missing_runtime",),
    "image": ("status_invalid_image_format_c000007b", "image_hash_or_checksum_error"),
    "login": ("login_init_failure_text",),
    "shader": ("shader_compile_failure", "pso_creation_failure"),
    "driver": ("engine_driver_blacklist_notice",),
    "rt": ("raytracing_error_signature",),
    "gpu": ("dxgi_device_hung", "dxgi_device_reset", "dxgi_driver_internal_error",
            "dxgi_device_removed", "gpu_crashed_d3d_removed_text", "ue_gpucrash_context_marker"),
    "hang": ("application_hang",),
    "timeout": ("display_driver_timeout_4101", "livekernel_141", "livekernel_117"),
}
_DIRECT = {rule for group in _FAULTS.values() for rule in group}
_CONTEXT = {"low_free_ram_pressure", "gpu_driver_kernel_module", "wrong_adapter_software_rendering",
            "vram_budget_pressure", "whea_corrected_hardware_error", "whea_fatal_hardware_error"}
_SYSTEM = set(_FAULTS["timeout"]) | {"whea_corrected_hardware_error", "whea_fatal_hardware_error"}
_SIGNALS = {
    "application_hang": "Application Hang / AppHang",
    "whea_corrected_hardware_error": "WHEA · 已纠正的硬件错误",
    "whea_fatal_hardware_error": "WHEA · 严重硬件错误",
    "low_free_ram_pressure": "可用内存低于 8%",
    "vram_budget_pressure": "显存用量超过预算",
    "wrong_adapter_software_rendering": "图形适配器或软件渲染",
    "out_of_memory_explicit": "Out of memory", "crashcontext_oom_flag": "MemoryStats OOM",
    "pak_iostore_corruption": "Pak / IoStore", "dll_not_found_or_missing_runtime": "DLL",
    "status_invalid_image_format_c000007b": "0xC000007B", "image_hash_or_checksum_error": "Image checksum",
    "login_init_failure_text": "Login initialization", "shader_compile_failure": "Shader compilation",
    "pso_creation_failure": "CreateGraphicsPipelineState", "engine_driver_blacklist_notice": "Driver support",
    "raytracing_error_signature": "Ray tracing", "dxgi_device_hung": "DXGI_ERROR_DEVICE_HUNG",
    "dxgi_device_reset": "DXGI_ERROR_DEVICE_RESET", "dxgi_driver_internal_error": "DXGI_ERROR_DRIVER_INTERNAL_ERROR",
    "dxgi_device_removed": "DXGI_ERROR_DEVICE_REMOVED", "gpu_crashed_d3d_removed_text": "D3D Device Removed",
    "ue_gpucrash_context_marker": "GPUCrash", "display_driver_timeout_4101": "Display 4101",
    "livekernel_141": "LiveKernelEvent 141", "livekernel_117": "LiveKernelEvent 117",
}
# Plain-language cause, the first discriminating check, and the limit of that claim.
_EXPLANATIONS = {
    "hang": (
        ("Windows 记录到游戏无响应。具体原因还需要进一步判断。", "Windows recorded a game hang. The cause is still unclear."),
        ("请说明卡住时的操作、持续时间，以及画面能否自行恢复。", "Describe the last action, how long the freeze lasted and whether it cleared."),
        ("单凭无响应记录无法判断游戏是否自行退出，也无法确认显卡驱动故障。",
         "A hang alone does not establish a crash or a display driver fault.")),
    "memory": (
        ("游戏申请内存或显存失败，最可能因此退出。", "The game most likely exited because a memory allocation failed."),
        ("先查看闪退时的内存和显存用量，判断哪一项空间紧张。", "Compare crash-time RAM and local graphics memory readings."),
        ("单看这条报错，无法判断不足的是内存还是显存。", "The error alone does not distinguish RAM from graphics memory.")),
    "pak": (
        ("最可能是游戏资源包读取或校验失败。", "A game resource package most likely failed to load or pass verification."),
        ("优先核对安装渠道和资源文件完整性。", "Check the install channel and verify game resources first."),
        ("读取失败也可能由下载不完整或临时读盘异常引起。", "An incomplete download or a temporary read error could also explain this.")),
    "dll": (
        ("游戏启动时找不到所需的动态链接库。", "A required library could not be found during startup."),
        ("先核对错误框中的文件名和程序位数。", "Check the reported DLL name and application architecture first."),
        ("只有文件名和位数相符，才能判断具体缺少哪个组件。", "A matching filename and architecture are needed to identify the missing component.")),
    "image": (
        ("最可能是程序或所需组件的格式、位数或校验异常，导致加载失败。", "An invalid application or library image most likely prevented loading."),
        ("先核对报错模块的来源和位数。", "Check the failing module's origin and architecture first."),
        ("单靠错误码无法确认缺少哪种运行库。", "The error code alone cannot identify a missing runtime.")),
    "login": (
        ("游戏在登录初始化阶段出错。", "The game failed while initializing sign-in."),
        ("优先核对出错时间、客户端版本与维护公告。", "Compare the time and client version with maintenance notices."),
        ("现有记录不能区分服务端和本地客户端问题。", "The record does not isolate a service or client issue.")),
    "shader": (
        ("游戏在准备画面时出错，可能与着色器编译或图形管线创建失败有关。", "Shader compilation or graphics pipeline creation most likely failed."),
        ("先保存进度并退出游戏和启动器，再查看哪些着色器缓存可以清理。", "Save your progress and close the game and launcher before checking the shader cache."),
        ("编译失败不能单独证明缓存损坏。", "A compiler error alone cannot establish cache corruption.")),
    "driver": (
        ("游戏提示当前图形驱动版本不受支持，可能阻止启动。", "The game flagged an unsupported graphics driver that may prevent startup."),
        ("核对报错时的显卡型号、驱动版本与当前版本。", "Compare the GPU and driver at the time of the error with the current versions."),
        ("需确认这条提示对应实际运行游戏的显卡。", "Check that the warning refers to the adapter running the game.")),
    "rt": (
        ("游戏在处理光线追踪效果时出错，可能触发了这次闪退。", "A ray-tracing error may have triggered the crash."),
        ("先核对报错时的光追开关和触发场景。", "Check whether ray tracing was on and which scene triggered the error."),
        ("光追相关报错仍需结合相同场景的结果验证。", "A comparable run in the same scene is needed to check the association.")),
    "gpu": (
        ("最可能是游戏处理画面时发生图形设备异常，导致渲染中断。", "A graphics device error most likely interrupted rendering."),
        ("优先核对闪退时的显存、内存与显示驱动事件。", "Check memory readings and display driver events at the crash time."),
        ("画面处理异常不能单独证明驱动损坏或显卡故障。", "A graphics error alone does not establish driver corruption or hardware failure.")),
    "timeout": (
        ("闪退时段出现显示驱动超时，可能中断了游戏画面。", "A display timeout near the crash may have interrupted rendering."),
        ("核对游戏记录与显示驱动超时的时间。", "Compare the game log with the display timeout."),
        ("这是系统级事件，仍需核对当时正在运行的程序。", "This system-wide event may also involve another application.")),
}


_SIGNALS_EN = {
    "whea_corrected_hardware_error": "WHEA · corrected hardware error",
    "whea_fatal_hardware_error": "WHEA · severe hardware error",
    "low_free_ram_pressure": "Less than 8% of RAM available",
    "vram_budget_pressure": "VRAM use above budget",
    "wrong_adapter_software_rendering": "Graphics adapter or software rendering",
}


def signal_label(rule_id: str, lang: str = "zh-CN") -> str:
    """Player-visible log notation, separate from internal rule identifiers."""
    if lang == "en" and rule_id in _SIGNALS_EN:
        return _SIGNALS_EN[rule_id]
    return _SIGNALS.get(rule_id) or (get_rule(rule_id) or {}).get("title", "")


def _d(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _rows(value: Any) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _utc(value: Any) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def _records(ce: dict) -> list[dict]:
    """Old reports may only have the short timeline and per-rule aggregates."""
    rows = _rows(ce.get("incident_records"))
    if "incident_records" not in ce:
        # Older timelines held only one rule per CrashContext. Prefer the
        # context itself, and count it once even if both views are present.
        contexts = _rows(ce.get("context_excerpts_summary"))
        context_times = {_utc(ctx.get("occurred_at_utc")) for ctx in contexts}
        rows = [r for r in _rows(ce.get("timeline"))
                if r.get("kind") != "crash_context" or _utc(r.get("time_utc")) not in context_times]
        for ctx in contexts:
            ids = list(ctx.get("matched_rule_ids") or [])
            if str(ctx.get("crash_type")).lower() == "gpucrash":
                ids.append("ue_gpucrash_context_marker")
            stats = _d(ctx.get("memory_stats"))
            if stats.get("bIsOOM") is True:
                ids.append("crashcontext_oom_flag")
            ratio = stats.get("available_ram_ratio")
            if type(ratio) in (int, float) and 0 <= ratio < .08:
                ids.append("low_free_ram_pressure")
            rows.append({"kind": "crash_context", "time_utc": ctx.get("occurred_at_utc"),
                         "matched_rule_ids": ids, "rhi": ctx.get("rhi"), "time_estimated": ctx.get("time_estimated")})
        known = {rid for row in rows for rid in (row.get("matched_rule_ids") or [row.get("signature_rule_id")])}
        for sig in _rows(ce.get("signatures")):
            rid = sig.get("rule_id")
            if rid in known or not sig.get("total_count", 1):
                continue
            sources = sig.get("source_types") or []
            rows.append({"kind": sources[0] if len(sources) == 1 else "unknown",
                         "time_utc": sig.get("last_seen_utc") or sig.get("first_seen_utc"),
                         "matched_rule_ids": [rid]})
    out = []
    for row in rows:
        ids = {rid for rid in (row.get("matched_rule_ids") or [row.get("signature_rule_id")])
               if isinstance(rid, str) and (rid in _DIRECT or rid in _CONTEXT)}
        if not ids and row.get("kind") not in ("crash_context", "wer"):
            continue
        game = row.get("game", bool(ids - _SYSTEM) or row.get("kind") == "crash_context")
        out.append({**row, "kind": row.get("kind") or "unknown", "ids": ids,
                    "game": game, "at": _utc(row.get("time_utc"))})
    return out


def _incident_groups(report, records):
    """Keep nearby corroboration together but never combine distinct launches."""
    end = _utc(report.get("generated_at_utc"))
    if not end:
        return []
    days = _d(report.get("input")).get("crash_days", 7)
    span = timedelta(days=days if type(days) is int and 1 <= days <= 90 else 7)
    candidates = [r for r in records if r["game"] and r["at"] and not r.get("time_estimated")
                  and timedelta(0) <= end - r["at"] <= span
                  and (r["ids"] & (_DIRECT - _SYSTEM) or r["kind"] in ("crash_context", "wer"))]
    groups = []
    for row in sorted(candidates, key=lambda item: item["at"]):
        last = groups[-1] if groups else []
        # A context is per crash. A second log ID is a separate launch even within seconds.
        separate = (not last or (row["at"] - last[0]["at"]).total_seconds() > 90
                    or any(("log_id" in row and "log_id" in old and old["log_id"] != row["log_id"])
                           or (row["kind"] == old["kind"] == "crash_context" and row["at"] != old["at"])
                           for old in last))
        if separate:
            groups.append([])
        groups[-1].append(row)
    return groups[::-1]


def _incident_options(groups, en):
    labels = {
        "memory": ("内存或显存分配失败", "Memory allocation failure"),
        "gpu": ("图形设备异常", "Graphics device error"), "hang": ("游戏无响应", "Game not responding"),
        "shader": ("着色器报错", "Shader error"), "pak": ("资源读取异常", "Resource error"),
        "rt": ("光线追踪报错", "Ray tracing error"), "other": ("游戏故障记录", "Game incident"),
    }
    options = []
    for group in groups[:5]:
        anchor = next((r for r in group if r["ids"] & _DIRECT), group[0])
        fault = next((key for key, ids in _FAULTS.items() if anchor["ids"].intersection(ids)), "other")
        when = anchor["at"]
        options.append({"number": len(options) + 1, "at": when.isoformat(timespec="seconds"),
                        "local_time": when.astimezone().isoformat(sep=" ", timespec="seconds"),
                        "label": labels.get(fault, labels["other"])[int(en)]})
    return options


def _select(records: list[dict], target: datetime | None, window: timedelta) -> tuple[list[dict], datetime | None]:
    """Pick a game occurrence first. Nearby machine-wide events never displace it."""
    dated = [r for r in records if r["at"] and not r.get("time_estimated")]
    if target:
        dated = [r for r in dated if abs(r["at"] - target) <= window]
    anchors = [r for r in dated if r["game"] and (r["ids"] & _DIRECT or r["kind"] in ("crash_context", "wer"))]
    if target and not anchors:
        anchors = [r for r in dated if r["ids"].intersection(_FAULTS["timeout"])]
    if not anchors:
        if target:
            return [], None
        # A file's modification time cannot support precise correlation.
        uncertain = [r for r in records if r["game"] and r["ids"] & _DIRECT
                     and (not r["at"] or r.get("time_estimated"))]
        return uncertain, None
    chosen = (min(anchors, key=lambda r: abs(r["at"] - target)) if target
              else max(anchors, key=lambda r: r["at"]))
    when = chosen["at"]
    near = sorted((r for r in dated if abs(r["at"] - when) <= window),
                  key=lambda r: abs(r["at"] - when))
    # Prefer the closest game log and context, never join two launches just
    # because their crashes occurred less than ten minutes apart.
    log_id = next((r["log_id"] for r in near if "log_id" in r), None)
    first_context = next((r for r in near if r["kind"] == "crash_context"), None)
    return [r for r in near if r.get("log_id", log_id) == log_id and
            (r["kind"] != "crash_context" or r["at"] == first_context["at"])], when


def _scope(report: dict, near: list[dict], when: datetime | None, window: timedelta) -> dict:
    ce = _d(report.get("crash_evidence"))
    rhi = next((_d(r.get("rhi")) for r in near if r.get("rhi")), {})
    log_id = next((r["log_id"] for r in near if "log_id" in r), None)
    session = next((s for s in _rows(ce.get("ue_sessions")) if s.get("log_id") == log_id), {})
    legacy = "incident_records" not in ce
    adapter = _d(ce.get("adapter_runtime_info") if legacy else session.get("adapter_info"))
    launch_gpu = gpu_model(str(adapter.get("name") or ""))[0]
    if rhi.get("adapter_name"):
        adapter = {"name": rhi["adapter_name"], "driver_version_internal": rhi.get("driver_version_internal"),
                   "driver_version_unified": rhi.get("driver_version_user"), "source": "crash_context_RHI_fields"}
    model = gpu_model(str(adapter.get("name") or ""))[0]
    physical = [c for c in _rows(_d(report.get("gpu")).get("adapters"))
                if c.get("gpu_kind") not in ("virtual_remote", "basic_display") and c.get("name")]
    matches = [c for c in physical if model and gpu_model(str(c["name"]))[0] == model]
    mismatch = bool(model and physical and not matches)
    changed = ce.get("driver_changed_since_log") if legacy else None
    if len(matches) == 1:
        comparison = compare_driver_versions(adapter.get("driver_version_internal"), adapter.get("driver_version_unified"),
                                             matches[0].get("driver_version"), vendor=matches[0].get("vendor"))
        if comparison["driver_changed_since_log"] is not None:
            changed = comparison["driver_changed_since_log"]

    # Only a measured local budget in the same session and time window can
    # justify a graphics setting change. Dedicated capacity is not a budget.
    samples = [_d(ce.get("memory_budget"))] if legacy else _rows(session.get("budget_samples"))
    q = {}
    if when and not (launch_gpu and model and launch_gpu != model):
        dated = [(_utc(s.get("captured_at_utc")), s) for s in samples if not s.get("time_estimated")]
        nearby = [(abs(t - when), s) for t, s in dated if t and abs(t - when) <= window]
        _, sample = min(nearby, key=lambda pair: pair[0], default=(None, {}))
        used, limit = sample.get("local_used_mb"), sample.get("local_budget_mb")
        if all(type(n) in (int, float) and isfinite(n) for n in (used, limit)) and used >= 0 and limit > 0:
            q = {"budget_basis": "local_budget", "peak_used_mb": used, "budget_mb": limit,
                 "over_budget_ratio": used / limit, "captured_at_utc": sample["captured_at_utc"]}
    return {"quality_budget": q, "adapter_runtime_info": dict(adapter),
            "render_api": rhi.get("rhi_name"), "driver_changed_since_log": changed,
            "adapter_mismatch": mismatch, "historical": False}


def build_analysis(report: dict, lang=None, *, incident_at=None) -> dict:
    report = _d(report)
    result = _assess(report, lang, incident_at=incident_at)
    if "incident_choices" in result:
        return result
    en = (lang or report.get("lang")) == "en"
    scene = _d(report.get("test_info")).get("scenario")
    if not scene or scene == "unknown":
        scene = _d(report.get("triage")).get("scenario")
    if scene_check(scene, en) and not (result["scope"].get("system_stop") or result["scope"].get("fatal_hardware_error")):
        result["scope"]["scene_check"] = scene_check(scene, en)
        result["factors"].append(result["scope"]["scene_check"])
    add_monitoring(add_observations(result, report, en), report, en)
    add_timing(result, report, en)
    return add_laptop(result, report, en)


def _assess(report: dict, lang=None, *, incident_at=None) -> dict:
    """Summarize the requested (or latest identifiable) game crash, before planning."""
    report = _d(report)
    en = (lang or report.get("lang")) == "en"

    def t(zh, eng):
        return eng if en else zh

    ce = _d(report.get("crash_evidence"))
    records = _records(ce)
    target = _utc(incident_at)
    window = timedelta(minutes=10)
    inputs = _d(report.get("input"))
    selected = inputs.get("incident_index")
    pool = records
    if selected is not None:
        groups = _incident_groups(report, records)
        choices = _incident_options(groups, en)
        if (type(selected) is not int or not 1 <= selected <= len(choices)
                or _utc(choices[selected - 1]["at"]) != target):
            raise ValueError("请重新核对本轮候选时间")
        pool = groups[selected - 1] + [r for r in records if not r["game"]]
    near, when = _select(pool, target, window)
    if incident_at is not None and target is None:
        near, when = [], None

    result = {
        "cause": t("还不能确定这次闪退的原因。", "The cause of this crash is still unknown."),
        "confidence": "low", "basis": [], "factors": [], "limitations": [],
        "direction": t("请补充最近一次闪退的时间、时区及报错原文。", "Provide the crash time, time zone and exact error message."),
        "incident_at": (when or target).isoformat(timespec="seconds") if when or target else None,
        "rule_ids": [], "dimension": None, "status": "insufficient",
        "scope": {"quality_budget": {}, "adapter_runtime_info": {}, "historical": False, "driver_changed_since_log": None},
    }
    basis, factors, limits = result["basis"], result["factors"], result["limitations"]
    ids = {rid for r in near for rid in r["ids"]}
    triage = _d(report.get("triage"))
    toggle = _d(triage.get("answers")).get("rt_toggle") if triage.get("branch") not in ("performance", *NETWORK_BRANCHES) else None
    if toggle == "still":
        limits.append(t("用户反馈关闭光追后仍闪退，需要核对关闭后的新记录。",
                        "The game still crashed with ray tracing off. Check records made after the change."))
    elif toggle == "fixed":
        limits.append(t("用户反馈关闭光追后好转，单次好转不能证明诱因。",
                        "The user reported improvement with ray tracing off. One successful run is inconclusive."))

    fatal = any("whea_fatal_hardware_error" in r["ids"] for r in records) or bool(
        _d(_d(report.get("stability_history")).get("whea")).get("severe"))
    system_stop = (triage.get("system_stop") is True or _d(report.get("input")).get("system_stop") is True
                   or bool(set(_d(report.get("observations")).get("stability", [])) & {"bsod", "reboot", "power_loss"}))
    corrected = any("whea_corrected_hardware_error" in r["ids"] and r["at"] and not r.get("time_estimated")
                    and (when or target) and abs(r["at"] - (when or target)) <= window for r in records)
    result["scope"]["corrected_hardware_error"] = corrected
    result["scope"].update(fatal_hardware_error=fatal, system_stop=system_stop)
    stalled = triage.get("branch") in ("loading_stall", "app_hang")
    loading = triage.get("branch") == "loading_stall"
    if system_stop:
        stops = set(_d(report.get("observations")).get("stability", [])) & {"bsod", "reboot", "power_loss"}
        answers = _d(triage.get("answers"))
        if answers.get("system_stop") in ("bsod", "reboot", "power_loss"):
            stops.add(answers["system_stop"])
        names = {"power_loss": t("突然断电", "power loss"), "bsod": t("蓝屏", "a blue screen"),
                 "reboot": t("意外重启", "an unexpected restart")}
        event = (", " if en else "、").join(names[key] for key in sorted(stops)) or t(
            "蓝屏、意外重启或断电", "a blue screen, unexpected restart or power loss")
        result.update(cause=t(f"你提到电脑出现{event}，需要先排查系统稳定性。",
                              f"You reported {event}. Check system stability first."),
                      direction=t("保存工作并暂停复测。记录出错时间，如曾蓝屏再记下停止代码，联系设备技术支持。",
                                  "Save your work and pause testing. Record the time and any blue-screen stop code for device support."))
        if fatal:
            basis.append(t("Windows 还记录了严重硬件错误（WHEA）。需要核对发生时间，不能据此确定是哪个部件出了问题。",
                           "Windows also recorded a severe WHEA event. Check the time before drawing conclusions about any component."))
        basis.append(t("整机异常可能影响其他程序，仅凭游戏日志无法确定原因。",
                       "The problem affected the entire PC. Game logs alone cannot explain it."))
        return result
    if inputs.get("choose_incident") and not fatal:
        options = [] if inputs.get("incident_declined") else _incident_options(_incident_groups(report, records), en)
        result.update(incident_choices=options, incident_at=None, status="pending_incident",
                      cause=t("先确认你遇到的是哪一次故障。", "Which incident matches your experience?") if options else
                      t("没有可确认的故障时间。", "No incident time could be confirmed."),
                      direction=t("请在对话中选择编号。都不是或记不清可选 0。", "Reply with a number, or 0 for none or unsure.") if options else
                      t("请补充大概时段、当时的操作或报错。", "Describe the approximate time, last action or error."),
                      basis=[t("按本机时区显示近期游戏记录。", "Recent game records in local time.")],
                      limitations=[t("选择前不判断本次原因。", "No cause is assigned until you choose.")])
        return result
    if triage.get("branch") in NETWORK_BRANCHES and not fatal:
        return assess_network(result, report, target, en)
    if triage.get("branch") == "performance" and not fatal:
        result.update(cause=t("你遇到了掉帧或卡顿，现有信息还不能确定原因。",
                              "You reported low FPS or stutter. More information is needed to identify the cause."),
                      incident_at=target.isoformat(timespec="seconds") if target else None,
                      direction=pattern_check(triage.get("performance_pattern"), en))
        result["scope"]["performance"] = True
        result["scope"]["corrected_hardware_error"] = bool(target and corrected)
        if records:
            limits.append(t("崩溃记录不能直接解释帧率变化，需核对卡顿时段的读数。",
                            "Crash records alone cannot explain frame drops. Check readings from the affected interval."))
        return result
    if triage.get("branch") == "update_fail":
        result.update(cause=t("下载或校验没有完成，暂时无法确定原因。", "The download or verification did not finish. The cause is unknown."),
                      direction=t("请核对启动器提示、安装盘剩余空间和下载失败的时间。", "Check the launcher message, free disk space and failure time."))
        if not target and not ids.intersection(_FAULTS["pak"]):
            basis.append(t("还没有找到对应这次更新失败的错误。", "No matching update error has been identified."))
            if not fatal:
                return result
    if stalled:
        result.update(cause=(t("加载进度停滞，暂时无法确定卡在哪一步。", "Loading stalled. The cause is still unclear.") if loading else
                             t("游戏画面卡住了，暂时没有足够信息解释原因。", "The game froze. More detail is needed to explain it.")),
                      direction=(t("请说明停在哪个界面、等了多久、进度条是否还在移动。", "Which screen stopped loading? How long did it last and did the progress bar move?") if loading else
                                 t("请说明卡住的时间、持续时长，以及能否自行恢复。", "When did the game freeze, for how long, and did it recover?")))
        if not target and "application_hang" not in ids:
            # A previous crash is not evidence of this user's hang.
            if not fatal:
                result["direction"] = t("请提供卡住的时间和时区，并说明画面停在哪里、能否恢复。",
                                        "Share the time and time zone, the screen that stalled, and whether it recovered.")
            basis.append(t("现有记录无法与这次卡住的时间对应。", "The available records cannot be tied to this stall."))
            if not fatal:
                return result
    stop = t("暂停复测并联系技术支持。", "Pause testing and seek support.")
    if fatal:
        result["direction"] = stop
        limits.append(t("系统记录了严重硬件错误。请保存工作、停止刻意复现并联系技术支持。",
                        "Windows recorded a severe hardware error. Save work, stop reproducing the crash and seek support."))

    faults = [k for k, keys in _FAULTS.items() if ids.intersection(keys)]
    if not faults:
        sources = _d(ce.get("sources_summary"))
        probes = {p.get("name"): p.get("status") for p in _rows(report.get("probes"))}
        if incident_at is not None and not target:
            basis.append(t("指定的时间缺少有效日期或时区。", "The supplied time lacks a valid date or time zone."))
        elif target and not near and any(r["ids"] & _DIRECT for r in records):
            result["status"] = "historical"
            result["scope"]["historical"] = True
            basis.append(t("指定时间前后 10 分钟内没有可关联的游戏故障记录。",
                           "No matching game incident was found within ten minutes of the supplied time."))
            limits.append(t("其他时间或时间不明的报错不能解释这次闪退。", "Other or undated errors cannot explain this incident."))
        elif probes.get("crash_correlator") in ("error", "timeout"):
            basis.append(t("崩溃记录关联失败，暂时无法核对来源和时间。", "The evidence correlation step failed. Source times could not be checked."))
        elif _d(sources.get("ue_logs")).get("obfuscated_log_observed"):
            basis.append(t("游戏日志正文采用私有编码，其他来源未提供可定位的报错。",
                           "Game log text uses a private encoding, and other sources did not identify the failure."))
        elif _d(sources.get("event_log")).get("kernel_power_41_count"):
            basis.append(t("Kernel-Power 41 只说明系统曾异常关机，不能解释游戏闪退。",
                           "Kernel-Power 41 records an unexpected shutdown. It cannot identify the game failure."))
        elif "low_free_ram_pressure" in ids:
            basis.append(t("闪退时系统可用内存低于 8%，没有明确的分配失败记录。",
                           "Less than 8% of RAM was free at failure. No allocation error was recorded."))
        elif any(r["ids"] & _SYSTEM for r in records):
            basis.append(t("只找到系统级事件，缺少能对应游戏闪退的记录。", "System events could not be tied to a game crash."))
        else:
            basis.append(t("现有记录中没有能解释此次闪退的直接错误。", "No direct error in the available records explains this incident."))
        checks = {"game_logs_and_crashes", "crash_events_query", "crash_context_parse", "wer_report_scan", "ue_log_parse"}
        if any(probes.get(k) in ("error", "timeout") for k in checks):
            limits.append(t("部分日志读取失败，不能据此排除故障。", "Some records could not be read. Their absence cannot exclude a fault."))
        if any(probes.get(k) == "skipped" for k in checks):
            limits.append(t("这次跳过了部分日志检查，仍有一些情况无法排除。", "Some sources were skipped during this check."))
        return result

    # A repeated report of the same error is not independent corroboration.
    # Do not combine undated, contradictory signatures into a single decision.
    if not when and len(faults) > 1 and len(near) > 1:
        basis.append(t("发现不同类型的故障，但时间不明，无法判断哪条对应本次闪退。",
                       "Different undated failures were found. Their order cannot be established."))
        return result

    # Resolve independent errors by their proximity to the selected occurrence.
    # Within one timestamp, prefer the more specific failure over its symptoms.
    direct = {rid for r in near if r["at"] == when and r["game"] for rid in r["ids"]}
    fault = next((k for k in faults if direct.intersection(_FAULTS[k])), faults[0])
    if fault == "rt" and toggle == "still" and "gpu" in faults:
        fault = "gpu"
    matches = [rid for rid in _FAULTS[fault] if rid in ids]
    main = next((rid for rid in matches if rid in direct), matches[0])
    cause, direction, boundary = _EXPLANATIONS[fault]
    result.update(cause=t(*cause), direction=t(*direction), dimension=get_rule(main)["category"])
    sources = {r["kind"] for r in near if main in r["ids"]}
    labels = {"ue_log": t("游戏日志", "Game log"), "wer": t("Windows 错误报告", "Windows Error Reporting"),
              "crash_context": t("游戏崩溃记录", "CrashContext"), "event_log": t("Windows 事件", "Windows events")}
    source = " / ".join(labels[k] for k in labels if k in sources) or t("崩溃记录", "Crash evidence")
    observed = next((r["at"] for r in near if main in r["ids"] and not r.get("time_estimated")), None)
    stamp = observed.strftime("%Y-%m-%d %H:%M:%S UTC") if observed else t("时间不确定", "Time uncertain")
    basis.append(t(f"{stamp}，{source}中出现 {_SIGNALS[main]}。", f"{source} recorded {_SIGNALS[main]} ({stamp})."))
    limits.append(t(*boundary))
    if not when:
        limits.append(t("缺少准确的发生时间，需核对这条记录是否对应本次闪退。",
                        "The event time is uncertain. Check whether this record matches your crash."))
    scope = _scope(report, near, when, window)
    scope.update(fatal_hardware_error=fatal, corrected_hardware_error=corrected)
    budget = scope["quality_budget"]
    graphics = fault in ("gpu", "timeout", "rt", "driver")
    history = _d(ce.get("crash_context_insights"))
    totals = _d(history.get("aggregates"))
    multi = totals.get("multi_driver_recurrence") or _d(history.get("rhi_summary")).get("multi_driver_recurrence")
    timeout = next((rid for rid in _FAULTS["timeout"] if rid in ids), None)
    if fault == "gpu" and timeout and when:
        result["cause"] = t("游戏渲染中断，最可能与同一时段的显示驱动超时有关。",
                            "A display driver timeout most likely interrupted rendering.")
        basis.append(t(f"同一时段还出现 {_SIGNALS[timeout]}。", f"The same window includes {_SIGNALS[timeout]}."))
    if graphics and multi:
        factors.append(t("更换显卡驱动前后都出现过这类错误，暂时无法归因于某个驱动版本。",
                         "Recurrence on the same GPU across driver versions makes a single-version regression less likely."))
    if graphics and "ue_gpucrash_context_marker" in ids:
        contexts = [r for r in records if r["kind"] == "crash_context" and "ue_gpucrash_context_marker" in r["ids"]]
        count = len(contexts)
        low = sum("low_free_ram_pressure" in r["ids"] for r in contexts)
        # With a legacy roll-up, only claim the intersection if every context
        # reported GPUCrash. The two aggregate counts otherwise may not overlap.
        total = history.get("context_count")
        if (type(total) is int and total > count and totals.get("gpu_crash_context_count") == total
                and type(totals.get("low_free_ram_crash_count")) is int
                and 0 <= totals["low_free_ram_crash_count"] <= total):
            count, low = total, totals["low_free_ram_crash_count"]
        if count > 1 and not target:
            text = t(f"共 {count} 份崩溃记录出现图形异常", f"{count} crash reports recorded a graphics failure")
            if low:
                text += t(f"，其中 {low} 份同时记录到可用内存低于 8%", f", including {low} with less than 8% of RAM free")
            # The first line is always visible in the player view. Prefer a
            # quantified pattern over a single technical marker.
            basis.insert(0 if main == "ue_gpucrash_context_marker" else len(basis), text + t("。", "."))
    if fault in ("memory", "gpu", "timeout", "rt", "shader"):
        if fault != "shader" and budget and budget["over_budget_ratio"] > 1:
            used, cap = budget["peak_used_mb"], budget["budget_mb"]
            # Keep the direct error visible. Budget pressure alone cannot establish the cause.
            basis[0] += t(f"同期游戏日志显示显存用量 {used:g} MB，超过本地预算 {cap:g} MB。",
                          f" The game log shows {used:g} MB of graphics memory use against a {cap:g} MB local budget.")
            factors.append(t("显存紧张时，游戏可能无法加载新的贴图。",
                             "Graphics memory pressure may have affected resource loading. Check texture usage first."))
            result["direction"] = t("在游戏的「设置 → 图像」中查看贴图质量，如果还能调低，先降低一档再试。", "Check texture settings and graphics memory in the same scene.")
            if fault == "gpu" and not timeout:
                result["cause"] = t("游戏渲染中断，显存用量超出预算可能是诱因。",
                                    "Rendering stopped. Excess graphics memory use may have contributed.")
        if "low_free_ram_pressure" in ids:
            factors.append(t("这次闪退时可用系统内存不足 8%，内存压力可能加重加载停顿。",
                             "Less than 8% of RAM was free at the crash. Memory pressure may have worsened loading stalls."))
            if not budget or budget["over_budget_ratio"] <= 1:
                result["direction"] = t("先查看哪些程序占用内存较多。", "Check system memory usage at the crash first.")
                if fault == "gpu" and not timeout:
                    result["cause"] = t("游戏渲染中断，闪退时系统内存紧张可能是诱因。",
                                        "Rendering stopped. Low free system memory may have contributed.")
        if _d(_d(report.get("system")).get("pagefile")).get("policy") == "disabled" and (
                "low_free_ram_pressure" in ids or fault == "memory"):
            factors.append(t("当前页面文件已关闭，可能限制系统可分配的内存。", "The page file is currently disabled, which may limit committed memory."))
    if fault in ("dll", "image"):
        dlls = ", ".join(missing_system_dlls(report))
        vc = ", ".join(missing_vc_arches(report))
        if dlls:
            factors.append(t(f"系统检查未找到 {dlls}，需核对报错模块。", f"The system check did not find {dlls}. Compare the reported module."))
        if vc:
            factors.append(t(f"未检测到 VC++ {vc} 运行库，需核对程序位数。", f"VC++ {vc} was not detected. Check the application's architecture."))

    if graphics and scope["driver_changed_since_log"] is True:
        limits.insert(0, t("驱动在该记录之后已更换，不能据此归咎于现用驱动。",
                           "The driver changed after this record. It cannot establish a problem with the current driver."))
    if scope["adapter_mismatch"] or (graphics and scope["driver_changed_since_log"] is True and not target):
        historical = (t("旧记录显示游戏渲染中断，当前驱动下的闪退原因仍需核实。",
                        "Earlier records show a rendering failure. The cause with the current driver is uncertain.")
                      if graphics else t("旧记录中的设备已变化，本次闪退原因仍需核实。",
                                         "The recorded GPU differs from this device. The current cause is uncertain."))
        result.update(status="historical", cause=historical, direction=stop if fatal else t(
                      "请提供当前显卡和驱动下最近一次闪退的时间与报错。",
                      "Provide the latest crash time and error on the current GPU and driver."))
        if scope["adapter_mismatch"]:
            limits.append(t("日志中的显卡与现有设备不匹配。", "The recorded adapter differs from the current device."))
        result["scope"].update(historical=True, driver_changed_since_log=scope["driver_changed_since_log"])
        return result

    if fault == "rt" and toggle in ("still", "fixed"):
        result["direction"] = (t("先核对关闭光追后出现的新报错。", "Review errors logged since ray tracing was disabled.")
                               if toggle == "still" else t("保持当前设置，观察是否复发。", "Keep the current settings and monitor for recurrence."))
    if graphics or fault == "memory":
        level = _d(_d(_d(report.get("game_config")).get("user_settings")).get("values")).get("sg.TextureQuality")
        trial = graphics_trial(fault == "rt", budget.get("over_budget_ratio", 0) > 1, toggle, level)
        if not when:
            trial = None
        scope["graphics_trial"] = trial
        if trial == "ray_tracing":
            result["direction"] = t("在「设置 → 图像」中查看光线追踪。若已开启，只关闭这一项，再试一次原场景。",
                                    "In Settings → Graphics, turn off only ray tracing if enabled. Check the same scene once.")
        elif trial == "texture":
            result["direction"] = t("在「设置 → 图像」中将贴图质量调低一档，其他设置保持不变。已是最低档时跳过。",
                                    "Lower only texture quality by one step in Settings → Graphics. Skip if already at minimum.")
        elif toggle == "fixed":
            result["direction"] = t("保持当前设置，观察是否复发。", "Keep the current settings and monitor for recurrence.")
        elif budget.get("over_budget_ratio", 0) > 1 and level in (0, "0"):
            result["direction"] = t("贴图质量已是最低档，请核对显存用量与出错时间。", "Textures are at minimum. Check the timing of the memory readings.")
        elif not when and fault == "rt":
            result["direction"] = t("请先核对光追报错的时间和当时的开关状态。", "Confirm when the ray tracing error occurred and whether it was enabled.")
    if fault == "hang":
        result.update(status="observed", confidence="medium" if when else "low", dimension=None,
                      rule_ids=["application_hang"], scope=scope)
        if loading:
            result["direction"] = t("请记下停在哪个加载界面、等待时长和进度是否有变化。",
                                    "Note which loading screen stalled, the duration and whether progress resumed.")
        if fatal:
            result["direction"] = stop
        return result
    if fatal:
        result["direction"] = stop
    confidence = "medium"
    if not when or fault == "timeout" or (fault == "rt" and toggle == "still"):
        confidence = "low"
    elif len(sources & labels.keys()) > 1 or fault == "memory":
        confidence = "high"
    # Present only the fault and its directly associated signals. An unrelated
    # failure within the window must not unlock its own repair.
    related = set(_FAULTS[fault]) | {"whea_fatal_hardware_error"}
    if graphics:
        related.update(_FAULTS["gpu"] + _FAULTS["timeout"] + ("wrong_adapter_software_rendering",))
    if graphics or fault == "memory":
        related.update(("low_free_ram_pressure", "vram_budget_pressure"))
    else:
        scope["quality_budget"] = {}
    if ids & (_DIRECT - related):
        limits.append(t("同一时段还有其他错误，优先依据能直接解释失败环节的报错判断。",
                        "Other errors occurred nearby. The most specific failure was used for this assessment."))
    result.update(status="likely", confidence=confidence, rule_ids=[main, *sorted((ids & related) - {main})], scope=scope)
    return result
