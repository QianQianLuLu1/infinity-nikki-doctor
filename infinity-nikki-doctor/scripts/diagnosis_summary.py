"""Explicit, structured history. Only categorical data and bounded measurements cross sessions."""

from __future__ import annotations

import re
from datetime import timedelta

from scripts.parse_analysis import signal_label
from scripts.parse_quality_budget import gpu_model, primary_gpu_adapter
from scripts.parse_signature_rules import RULES
from scripts.player_context import metric_label, readings, timestamp
from scripts.scene_guidance import SCENES
from scripts.triage_symptom_branches import BRANCHES, branch_label
from scripts.validate import ValidationError

SCHEMA = "diagnosis_summary.v3"
V2_SCHEMA = "diagnosis_summary.v2"
REPAIR_STATES = {"blocked": ("前提变化，未执行", "Preconditions changed. Not run."), "verified": ("操作已核验", "Operation verified"), "restored": ("已恢复原设置", "Restored"),
                 "reboot_pending": ("待重启核验", "Verify after restart"), "unverified": ("结果待核实", "Unverified"),
                 "failed": ("操作失败", "Failed"), "cancelled": ("操作取消", "Cancelled")}
LEGACY_SCHEMA = "diagnosis_summary.v1"
MAX_PRIOR = 9
CHANGES = {"rt_off": ("关闭光追", "Ray tracing off"), "texture_down": ("降低贴图质量", "Lower textures"),
           "cache_clean": ("清理缓存", "Cache cleared"), "cache_restore": ("恢复缓存", "Cache restored"),
           "driver": ("更换驱动", "Driver changed"), "verify_files": ("验证游戏文件", "Game files verified"),
           "overlay_off": ("关闭悬浮窗", "Overlay off"), "recording_off": ("停止录制", "Recording off"),
           "close_app": ("退出后台程序", "Background app closed"), "runtime": ("更改运行库", "Runtime changed"),
           "power_plan": ("临时切换电源计划", "Power plan trial"), "gpu_preference": ("更改游戏显卡偏好", "Changed GPU preference"),
           "graphics_reset": ("重置画面配置", "Reset display settings"), "pagefile_auto": ("自动管理虚拟内存", "Automatic paging"),
           "dism": ("修复组件存储", "Component store repair"), "sfc": ("修复系统文件", "System file repair"),
           "restore": ("恢复原设置", "Restored settings"),
           "shadow_down": ("降低阴影质量", "Lower shadows"), "other": ("其他改动", "Other change")}
OUTCOMES = {"not_tested": ("尚未复测", "Not retested"), "recurred": ("仍然复现", "Recurred"),
            "no_recurrence": ("暂未复现", "No recurrence so far"), "inconclusive": ("结果不明", "Inconclusive")}
CHECKS = {"network_check": ("检查官网连接", "Website connection check"), "monitor_check": ("限时监测", "Timed monitoring"),
          "deep_check": ("检查资源占用", "Resource sample"), "diagnostics_compare": ("检查新记录", "Checked new logs"),
          "sfc_scan": ("验证系统文件", "System file check"), "cache_preview": ("查看缓存清单", "Cache listing")}
_VERSION = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,4}")
_GPU = re.compile(r"(?:(?:RTX|GTX|RX|GT)\d{3,4}(?:TI|SUPER|TISUPER|XT|XTX|GRE|M)?(?:LAPTOP|MOBILE|MAXQ)?|ARC[AB]\d{3}M?)")
_CPU = re.compile(r"(?:I[3579]-\d{4,5}[A-Z]{0,3}|RYZEN[3579]-\d{4,5}(?:X3D|[A-Z]{0,3})|ULTRA[579]-\d{3}[A-Z]{0,3})")
_RULES = {r["rule_id"] for r in RULES}
_TEST_KEYS = {"scenario", "game_version", "test_at", "minutes", "runs", "outcome", "changes", "same_scene"}
_KEYS = {"diagnosed_at", "incident_at", "branch", "device", "signals", "performance",
         "budget", "monitor", "checks", "test", "system_stop", "repair"}
_DEVICE = {"cpu", "gpu", "ram_gb", "driver_version", "os_build"}


def _require(ok):
    if not ok:
        raise ValidationError("脱敏摘要或复测信息的字段、时间或数值有误，请核对记录")


def _time(value):
    dt = timestamp(value)
    _require(dt is not None and len(value) >= 16 and value[10] == "T")
    return dt.isoformat(timespec="seconds")


def _codes(values, options):
    _require(isinstance(values, list) and len(values) <= len(options) and
             all(isinstance(v, str) and v in options for v in values) and len(values) == len(set(values)))
    return list(values)


def _number(n, high):
    return type(n) in (int, float) and 0 < n <= high


def _validate_test(data):
    _require(isinstance(data, dict) and data.keys() == _TEST_KEYS)
    _require(isinstance(data["scenario"], str) and data["scenario"] in SCENES)
    _require(data["game_version"] is None or (isinstance(data["game_version"], str) and _VERSION.fullmatch(data["game_version"])))
    _require(isinstance(data["outcome"], str) and data["outcome"] in OUTCOMES)
    _require(data["same_scene"] is None or type(data["same_scene"]) is bool)
    for k, high in (("minutes", 10080), ("runs", 500)):
        _require(data[k] is None or (type(data[k]) is int and _number(data[k], high)))
    return dict(data, test_at=_time(data["test_at"]) if data["test_at"] is not None else None,
                changes=_codes(data["changes"], CHANGES))


def test_info(*, scenario="unknown", game_version=None, test_at=None, minutes=None, runs=None,
              outcome="not_tested", changes=(), same_scene=None):
    """Use actual player reports only. The host must not infer a successful test from missing errors."""
    _require(isinstance(changes, (list, tuple)))
    return _validate_test(dict(scenario=scenario, game_version=game_version, test_at=test_at, minutes=minutes,
                               runs=runs, outcome=outcome, changes=list(changes), same_scene=same_scene))


def _validate_round(data):
    _require(isinstance(data, dict) and data.keys() == _KEYS)
    from scripts.actions_approval import REPAIRS
    repair = data["repair"]
    _require(isinstance(repair, dict) and (not repair or (
        repair.keys() == {"action", "state", "undo"} and isinstance(repair["action"], str)
        and repair["action"] in REPAIRS and isinstance(repair["state"], str)
        and repair["state"] in REPAIR_STATES and type(repair["undo"]) is bool)))
    if repair:
        from scripts.repair_actions import REVERSIBLE
        _require((not repair["undo"] or repair["action"] in REVERSIBLE)
                 and (repair["state"] != "restored" or repair["undo"] or repair["action"] == "power_plan")
                 and (repair["state"] != "reboot_pending" or repair["action"] in
                      ("pagefile_auto", "vc_setup", "gpu_setup", "dism_repair", "sfc_repair")))
    perf = data["performance"]
    _require(isinstance(perf, dict) and perf.keys() <= {"target_fps", "resolution", "display_fps", "low_1", "p99_ms",
                                                        "sample_fps", "game_ping_ms", "vram_mb", "packet_loss_pct", "ping_step_ms"})
    for key, value in perf.items():
        if key == "resolution":
            _require(isinstance(value, list) and len(value) == 2 and
                     all(type(v) is int and 320 <= v <= 16384 for v in value))
        elif key == "target_fps":
            _require(type(value) is int and 15 <= value <= 1000)
        else:
            high = {"game_ping_ms": 60000, "packet_loss_pct": 100, "ping_step_ms": 60000,
                    "vram_mb": 524288, "p99_ms": 600000}.get(key, 5000)
            _require(type(value) in (float, int) and 0 <= value <= high)
    device = data["device"]
    _require(isinstance(device, dict) and device.keys() == _DEVICE)
    for key, pattern in (("cpu", _CPU), ("gpu", _GPU), ("driver_version", _VERSION), ("os_build", re.compile(r"[0-9]{4,6}"))):
        value = device[key]
        _require(value is None or (isinstance(value, str) and pattern.fullmatch(value)))
    _require(device["ram_gb"] is None or _number(device["ram_gb"], 4096))
    _require(isinstance(data["branch"], str) and data["branch"] in BRANCHES)
    _require(type(data["system_stop"]) is bool)
    budget = data["budget"]
    _require(isinstance(budget, dict) and (not budget or
             (budget.keys() == {"used_mb", "limit_mb"} and _number(budget["limit_mb"], 1048576)
              and (_number(budget["used_mb"], 1048576) or (type(budget["used_mb"]) in (int, float) and budget["used_mb"] == 0)))))
    monitor = data["monitor"]
    _require(isinstance(monitor, dict) and (not monitor or monitor.keys() == {"at", "readings"}))
    if monitor:
        try:
            monitor = {"at": _time(monitor["at"]), "readings": readings(monitor["readings"])}
        except ValueError:
            raise ValidationError("监测读数不符合摘要要求") from None
    return dict(data, diagnosed_at=_time(data["diagnosed_at"]),
                incident_at=_time(data["incident_at"]) if data["incident_at"] is not None else None,
                device=dict(device), budget=dict(budget), monitor=monitor, test=_validate_test(data["test"]),
                signals=_codes(data["signals"], _RULES), checks=_codes(data["checks"], CHECKS))


def validate_summary(data):
    """Upgrade one legacy observation in memory. History is flat, chronological and inert."""
    _require(isinstance(data, dict))
    current = dict(data)
    schema = current.pop("schema_version", None)
    if schema == LEGACY_SCHEMA:
        _require(current.keys() == _KEYS - {"performance", "repair"})
        current["performance"], history = {}, []
    else:
        _require(schema in (V2_SCHEMA, SCHEMA))
        history = current.pop("history", None)
    _require(isinstance(history, list) and len(history) <= MAX_PRIOR)
    if schema != SCHEMA:
        _require(all(isinstance(row, dict) and "repair" not in row for row in [*history, current]))
        history = [dict(row, repair={}) for row in history]
        current["repair"] = {}
    earlier = [_validate_round(entry) for entry in history]
    latest = _validate_round(current)
    dates = [timestamp(row["diagnosed_at"]) for row in [*earlier, latest]]
    _require(all(x < y for x, y in zip(dates, dates[1:])))
    return dict(latest, schema_version=SCHEMA, history=earlier)


def _performance(report):
    values = {key: v for key, v in (report.get("performance_goal") or {}).items()
              if key in {"target_fps", "resolution"} and v is not None}
    analysis = report.get("analysis") or {}
    offsets = analysis.get("scope", {}).get("trace_offsets", [])
    test = report.get("test_info") or {}
    since = timestamp(test.get("test_at"))
    traces = report.get("monitoring", [])
    # When a single combined file is available, keep both averages from that
    # file. Never pair one of its values with the first unrelated import.
    combined = [i for i, trace in enumerate(traces) if trace.get("game_timing")
                and not trace["game_timing"].get("cross_file")]
    for index, trace in enumerate(traces):
        if since:
            origin = timestamp(trace.get("start_utc"))
            if not origin or not test.get("minutes"):
                continue
            distance = (origin - since).total_seconds()
            if distance + trace.get("first_s", 0) < 0 or distance + trace["duration_s"] > test["minutes"] * 60:
                continue
        if analysis.get("incident_at") and (index >= len(offsets) or offsets[index] is None):
            continue
        if analysis.get("incident_at"):
            window = trace.get("window") or {}
            if timestamp(window.get("at_utc")) != timestamp(analysis["incident_at"]):
                continue
            trace = window["before"]
        display = trace.get("frames", {}).get("display", {})
        if display.get("count", 0) >= 20 and "display_fps" not in values:
            for key, field in (("display_fps", "avg_fps"), ("low_1", "low_1"), ("p99_ms", "p99_ms")):
                value = display.get(field)
                if value is not None and value <= (600000 if key == "p99_ms" else 5000):
                    values[key] = value
        for key, target in (("fps", "sample_fps"), ("game_ping_ms", "game_ping_ms"),
                            ("packet_loss_pct", "packet_loss_pct"), ("vram_mb", "vram_mb")):
            if key in ("fps", "game_ping_ms", "packet_loss_pct") and combined and combined != [index]:
                continue
            metric = trace.get("metrics", {}).get(key)
            if key in ("game_ping_ms", "packet_loss_pct") and metric:
                if analysis.get("incident_at") and "last_s" in metric and offsets[index] - metric["last_s"] > 5:
                    continue
                if not combined and sum(key in t.get("metrics", {}) for t in traces) > 1:
                    continue
                if key == "game_ping_ms" and "mean_step_ms" in metric:
                    values.setdefault("ping_step_ms", metric["mean_step_ms"])
            if metric and not (key == "vram_mb" and {"ambiguous", "mixed_gpu"}.intersection(trace.get("warnings", []))):
                values.setdefault(target, metric["avg"])
    return values


def device_facts(report):
    adapter = primary_gpu_adapter(report)
    # A summary has room for one adapter. Enumeration order is not proof of which GPU was used.
    if adapter.get("gpu_kind") == "discrete" and sum(
            isinstance(card, dict) and card.get("gpu_kind") == "discrete" for card in report["gpu"]["adapters"]) > 1:
        adapter = {}
    gpu = gpu_model(str(adapter.get("name") or ""))[0]
    cpu_raw = str((report.get("cpu") or {}).get("name") or "").upper()
    cpu = re.search(r"\b(I[3579]|RYZEN\s*[3579]|ULTRA\s*[579])[ -]+([0-9]{3,5}(?:X3D|[A-Z]{0,3}))\b", cpu_raw)
    model = (cpu[1].replace(" ", "") + "-" + cpu[2]) if cpu else ""
    system = report.get("system") or {}
    ram = system.get("total_ram_gb")
    build = str(system.get("os_build") or "")
    driver = str(adapter.get("driver_version") or "")
    return {"gpu": gpu if _GPU.fullmatch(gpu) else None, "cpu": model if _CPU.fullmatch(model) else None,
            "driver_version": driver if _VERSION.fullmatch(driver) else None,
            "ram_gb": round(ram, 2) if _number(ram, 4096) else None,
            "os_build": build if re.fullmatch("[0-9]{4,6}", build) else None}


def build_summary(report):
    """Build from an allowlist rather than deleting known secrets from an entire report."""
    if ((report.get("redaction") or {}).get("applied") is not True or report.get("schema_version") != "m2.v1"
            or "incident_choices" in (report.get("analysis") or {})
            or (report.get("repair_plan") or {}).get("purpose") not in ("diagnosis", "windows_repair")):
        raise ValidationError("仅支持为本次已脱敏的故障诊断生成摘要")
    analysis = report["analysis"]
    scope = analysis.get("scope") or {}
    test = _validate_test(report.get("test_info", test_info()))
    if test["scenario"] == "unknown":
        test["scenario"] = (report.get("triage") or {}).get("scenario", "unknown")
    checks, repair = [], {}
    for item in report["repair_plan"].get("agent", []):
        if item.get("repair_state") in REPAIR_STATES:
            repair = {"action": item["id"], "state": item["repair_state"], "undo": item.get("undo", False)}
        if item.get("status") != "succeeded":
            continue
        key = item.get("id")
        if key in CHECKS:
            checks.append(key)
        elif item.get("repair_state") in ("verified", "restored"):
            from scripts.repair_actions import CHANGES as REPAIR_CHANGES
            change = "restore" if item.get("undo") else REPAIR_CHANGES.get(key)
            if change and change not in test["changes"]:
                test["changes"].append(change)
        elif key == "cache_clean":
            if item.get("files_changed") is True:
                if key not in test["changes"]:
                    test["changes"].append(key)
            else:
                checks.append("cache_preview")
    budget = scope.get("quality_budget") or {}
    measure = {}
    if budget.get("budget_basis") == "local_budget" and budget.get("captured_at_utc"):
        measure = {"used_mb": budget["peak_used_mb"], "limit_mb": budget["budget_mb"]}
    monitor = (report.get("observations") or {}).get("monitor")
    if not monitor or not scope.get("monitor_near_incident"):
        monitor = {}
    else:
        monitor = {"at": monitor["at"], "readings": monitor["readings"]}
    signals = [k for k in analysis.get("rule_ids", []) if k in _RULES]
    if scope.get("corrected_hardware_error") and "whea_corrected_hardware_error" not in signals:
        signals.append("whea_corrected_hardware_error")
    return validate_summary({"schema_version": SCHEMA, "repair": repair, "diagnosed_at": report.get("generated_at_utc"),
        "history": report.get("prior_rounds", []), "performance": _performance(report),
        "incident_at": analysis.get("incident_at"), "branch": (report.get("triage") or {}).get("branch", "unknown"),
        "device": device_facts(report), "signals": signals, "checks": checks, "budget": measure, "monitor": monitor,
        "system_stop": bool(scope.get("system_stop") or scope.get("fatal_hardware_error")), "test": test})


def _stamp(value, en):
    dt = timestamp(value)
    return dt.strftime("%Y-%m-%d %H:%M:%S UTC") if dt else ("Unknown" if en else "未知")


def _fps_context(performance):
    return {key for key in ("sample_fps", "display_fps") if key in performance}


def _performance_line(performance, en):
    parts = []
    for code, name, unit in (("display_fps", ("显示", "Displayed"), " FPS"),
                             ("sample_fps", ("采样", "Sampled"), " FPS"),
                             ("low_1", ("1% Low", "1% Low"), " FPS"),
                             ("p99_ms", ("P99", "P99"), " ms"),
                             ("game_ping_ms", ("平均延迟", "Mean ping"), " ms"),
                             ("ping_step_ms", ("延迟相邻平均差值", "Mean absolute ping step"), " ms"),
                             ("packet_loss_pct", ("丢包率均值", "Mean reported loss"), "%")):
        if code in performance:
            parts.append(f"{name[int(en)]} {performance[code]:g}{unit}")
    return " · ".join(parts)


def _test_line(summary, en):
    data = summary["test"]
    def t(zh, eng):
        return eng if en else zh

    def names(table, codes):
        return (", " if en else "、").join(table[key][int(en)] for key in codes)
    parts = [SCENES[data["scenario"]][int(en)], OUTCOMES[data["outcome"]][int(en)]]
    if data.get("test_at"):
        parts.append(t("复测于 ", "Tested ") + _stamp(data["test_at"], en))
    if data["minutes"]:
        parts.append(str(data["minutes"]) + t(" 分钟", " min"))
    if data["runs"]:
        parts.append(str(data["runs"]) + t(" 次", " runs"))
    if data["changes"]:
        parts.append(names(CHANGES, data["changes"]))
    if summary["checks"]:
        parts.append(names(CHECKS, summary["checks"]))
    if readings_line := _performance_line(summary["performance"], en):
        parts.append(readings_line)
    return " · ".join(parts)


def _check_windows(old, new, limitations, t):
    """Apply the same test window rules in a live retest and a saved comparison."""
    a, b = old["test"], new["test"]
    earlier, later = timestamp(old["incident_at"]), timestamp(new["incident_at"])
    test_time = timestamp(b["test_at"])
    if not test_time or test_time <= timestamp(old["diagnosed_at"]):
        limitations.append(t("未确认复测发生在上次诊断之后。", "The test could not be placed after the earlier diagnosis."))
    # Do not treat a log from before the test (or a later unrelated run) as a
    # recurrence within it. Comparing differences avoids overflow near year 9999.
    outside = set()
    for name, record, start, incident, zh, eng in (
            ("old", a, timestamp(a["test_at"]), earlier, "上次", "previous"),
            ("new", b, test_time, later, "本次", "current")):
        if not start:
            if name == "old":
                limitations.append(t("上次测试的开始时间不明。", "The previous test start time is unknown."))
            continue
        elapsed = incident - start if incident else None
        duration = timedelta(minutes=record["minutes"]) if record["minutes"] else None
        if duration and timestamp((old if name == "old" else new)["diagnosed_at"]) - start < duration:
            limitations.append(t(f"{zh}记录的复测结束时间晚于诊断时间，请核对时长。",
                                 f"The {eng} test would finish after its report. Check its duration."))
        if elapsed is not None and (elapsed < timedelta(0) or (duration and elapsed > duration)):
            outside.add(name)
            limitations.append(t(f"{zh}所选故障记录不在复测时段内，不能算作这次复测的新错误。",
                                 f"The {eng} incident is outside its test window. Do not count it as a new test error."))
            if name == "new" and duration and elapsed > duration:
                limitations.append(t("复测结束后还有故障记录，请单独核对后续情况。", "A later incident occurred after the test. Check it separately."))
        elif elapsed is not None and record["outcome"] == "no_recurrence":
            limitations.append(t(f"{zh}复测时段仍有故障记录，请核对时间及记录来源。",
                                 f"An incident falls in the {eng} test window. Verify the time and source."))
    if a["outcome"] in ("not_tested", "inconclusive"):
        limitations.append(t("上次没有明确的测试结果。", "The previous test result is unknown."))
    if b["outcome"] in ("not_tested", "inconclusive"):
        limitations.append(t("还没有明确的复测结果。", "No definite retest result is available."))
    return outside


def version_view(old, new, lang):
    """Compare only the selected rounds. A version change is never an attribution."""
    en = lang == "en"
    def t(zh, english):
        return english if en else zh

    pair = (old, new)
    tests = [s["test"] for s in pair]
    versions = [s["game_version"] for s in tests]
    changed = all(versions) and versions[0] != versions[1]
    unknown = t("未知", "Unknown")
    rows, limits = [], []

    def add(label, values, unit="", check=False):
        a, b = values
        def show(v):
            if v is None:
                return unknown
            if isinstance(v, list):
                return " × ".join(map(str, v))
            return (f"{v:g}" if type(v) in (int, float) else str(v)) + unit
        rows.append([label, show(a), show(b)])
        if check and (a is None or a != b):
            limits.append(t(f"{label}不同或信息不全。", f"{label} differs or is unknown."))

    add(t("游戏版本", "Game version"), versions)
    add(t("诊断时间", "Report time"), [_stamp(s["diagnosed_at"], en) for s in pair])
    add(t("现象", "Symptom"), [branch_label(s["branch"], en) for s in pair])
    add(t("场景", "Scene"), [SCENES[s["scenario"]][int(en)] for s in tests])
    if not changed:
        limits.append(t("未确认两个不同的游戏版本。", "Two different game versions were not confirmed."))
    if (tests[1]["same_scene"] is not True or tests[0]["scenario"] == "unknown"
            or tests[0]["scenario"] != tests[1]["scenario"]):
        limits.append(t("两次场景不同或尚未确认相同。", "The scenes differ or have not been confirmed."))
    if old["branch"] != new["branch"]:
        limits.append(t("两次问题类型不同。", "The symptoms differ."))
    if timestamp(old["diagnosed_at"]) >= timestamp(new["diagnosed_at"]):
        limits.append(t("请核对诊断先后顺序。", "Check the order of the reports."))
    add(t("复测开始", "Test start"), [_stamp(s["test_at"], en) for s in tests])
    if any(s["incident_at"] for s in pair):
        add(t("故障时间", "Incident time"), [_stamp(s["incident_at"], en) for s in pair])
    excluded = _check_windows(old, new, limits, t)
    repeated = bool(old["incident_at"] and old["incident_at"] == new["incident_at"])
    if repeated:
        limits.append(t("两次指向同一条故障记录，较晚一栏不重复计入。", "Same incident in both reports. Counted only once."))
        excluded.add("new")
    elif old["incident_at"] and new["incident_at"] and timestamp(new["incident_at"]) < timestamp(old["incident_at"]):
        limits.append(t("较晚的摘要引用了更早的故障，不能算作更新后的新记录。",
                        "The later summary refers to an older incident. It cannot count as a new failure."))
        excluded.add("new")
    for field, label in (("gpu", "GPU"), ("cpu", "CPU"), ("ram_gb", t("内存 GB", "RAM GB")),
                         ("driver_version", t("驱动版本", "Driver")), ("os_build", "Windows Build")):
        add(label, [s["device"][field] for s in pair], check=True)
    for field, label in (("minutes", t("时长（分钟）", "Duration (min)")), ("runs", t("测试次数", "Runs"))):
        add(label, [s[field] for s in tests], check=True)
    if any(s["changes"] for s in tests):
        add(t("改动", "Changes"), [", ".join(CHANGES[k][int(en)] for k in s["changes"]) or None for s in tests])
        limits.append(t("有额外改动，请核实测试条件。", "Other changes were recorded. Review the test conditions."))
    for key, label, unit in (("resolution", t("分辨率", "Resolution"), ""),
                             ("target_fps", t("目标帧率", "Target"), " FPS"),
                             ("display_fps", t("平均显示帧率", "Mean displayed FPS"), " FPS"),
                             ("sample_fps", t("平均采样帧率", "Mean sampled FPS"), " FPS"),
                             ("low_1", "1% Low", " FPS"), ("p99_ms", "P99", " ms"),
                             ("game_ping_ms", t("平均游戏延迟", "Mean game ping"), " ms"),
                             ("ping_step_ms", t("延迟相邻平均差值", "Mean absolute ping step"), " ms"),
                             ("packet_loss_pct", t("丢包率读数均值", "Mean reported packet loss"), "%"),
                             ("vram_mb", t("平均显存占用", "Mean VRAM used"), " MB")):
        values = [s["performance"].get(key) for s in pair]
        check = key in ("resolution", "target_fps")
        if check or any(v is not None for v in values):
            add(label, values, unit, check)
            if not check and None in values:
                limits.append(t(f"{label}只有一次记录，无法比较。", f"{label} was measured only once."))
    errors, usage = [], []
    for name, row in zip(("old", "new"), pair):
        if name in excluded:
            errors.append(t("重复记录，未计入", "Duplicate, excluded") if repeated and name == "new" else
                          t("非本次记录，未计入", "Outside test, excluded"))
            usage.append(None)
        else:
            errors.append(", ".join(signal_label(k, lang) for k in row["signals"]) or
                          t("无对应记录", "No matching record"))
            usage.append(row["budget"].get("used_mb"))
    if any(v is not None for v in usage):
        add(t("故障时显存占用", "VRAM at incident"), usage, " MB")
    add(t("错误记录", "Error records"), errors)
    add(t("复测结果", "Test outcome"), [OUTCOMES[s["outcome"]][int(en)] for s in tests])
    if any(s["system_stop"] for s in pair):
        limits.insert(0, t("曾有系统异常，请暂停复测并联系设备支持。", "System instability recorded. Pause tests and contact device support."))
    summary = (t("两份记录仅供参考。", "For reference only. ") if limits else
               t("所记录的测试条件相近。", "Recorded conditions are similar. "))
    summary += t("仅凭两份记录不能认定更新导致了问题。" if changed else "无法判断更新影响。",
                 "A change between versions cannot establish the cause." if changed else "Update impact is unknown.")
    return {"changed": changed, "summary": summary, "rows": rows, "comparable": not limits, "limitations": limits}


def compare_saved(previous, current, lang="zh-CN"):
    old, new = validate_summary(previous), validate_summary(current)
    if timestamp(old["diagnosed_at"]) >= timestamp(new["diagnosed_at"]):
        raise ValidationError("请按诊断时间从早到晚选择两份不同的脱敏摘要")
    return {"schema_version": "summary_comparison.v1", "mode": "summary_comparison", "lang": lang,
            "redaction": {"applied": True}, "comparison": {"versions": version_view(old, new, lang)}}


def compare_summaries(previous, current, lang="zh-CN"):
    """Compare like-for-like observations only. No permission or action state is returned."""
    old, new = validate_summary(previous), validate_summary(current)
    en = lang == "en"

    def t(zh, eng):
        return eng if en else zh

    a, b = old["test"], new["test"]
    unknown = t("未知", "Unknown")
    earlier, later = timestamp(old["incident_at"]), timestamp(new["incident_at"])
    repeated = bool(earlier and earlier == later)
    limitations = []
    details = []
    if timestamp(new["diagnosed_at"]) <= timestamp(old["diagnosed_at"]):
        limitations.append(t("所选摘要的诊断时间不早于本次，无法判断先后变化。",
                             "The selected summary is not older than this run. The sequence is unclear."))
    if repeated:
        limitations.append(t("两份记录指向同一次故障，不重复计数。", "Both records refer to the same incident. Count it once."))
    elif (not earlier or not later or later < earlier) and not (
            b["outcome"] == "no_recurrence" and not later or
            old["branch"] == new["branch"] == "performance" and not later and not earlier):
        limitations.append(t("缺少更晚的故障记录，不能据此判断问题是否解决。", "No later incident was identified. This cannot establish recovery."))
    if b["same_scene"] is not True or (a["scenario"] != b["scenario"] and "unknown" not in (a["scenario"], b["scenario"])):
        limitations.append(t("尚未确认两次测试场景相同。", "The two scenes have not been confirmed to match."))
    if not a["minutes"] or not b["minutes"] or not b["runs"] or not a["runs"]:
        limitations.append(t("缺少测试时长或次数。", "Duration or run count is missing."))
    elif a["minutes"] != b["minutes"] or a["runs"] != b["runs"]:
        limitations.append(t("两次测试的时长或次数不同。", "Test durations or run counts differ."))
    outside = _check_windows(old, new, limitations, t)
    if len(b["changes"]) > 1:
        limitations.append(t("本次改变了多项设置，不能把变化归功于其中一项。", "Several changes prevent attribution to any single one."))
    if old["branch"] != new["branch"]:
        limitations.append(t("两次报告的故障类型不同。", "The symptoms differ."))
    if not later and b["outcome"] == "no_recurrence":
        details.append(t("本次结果来自玩家反馈。缺少新错误不能单独证明问题已解决。",
                         "The outcome is player-reported. Missing events alone cannot establish recovery."))
    for key, label in (("resolution", t("分辨率", "Resolution")), ("target_fps", t("目标帧率", "Target FPS"))):
        if old["performance"].get(key) != new["performance"].get(key):
            limitations.append(t(f"{label}不同或未核实。", f"{label} differs or is unconfirmed."))
    if _fps_context(old["performance"]) != _fps_context(new["performance"]):
        limitations.append(t("帧率统计口径不同或缺少一轮数据。显示帧与采样帧率不能直接比较。",
                             "Frame-rate measurements differ or are missing. Compare displayed and sampled FPS separately."))
    if old["system_stop"] or new["system_stop"]:
        limitations.append(t("曾有系统异常，请先确认电脑稳定，避免刻意复现。", "Check system stability first. Avoid forced reproductions."))

    for item, before, after in ((t("诊断时间", "Diagnosis time"), _stamp(old["diagnosed_at"], en), _stamp(new["diagnosed_at"], en)),
                               (t("故障时间", "Incident time"), _stamp(old["incident_at"], en), _stamp(new["incident_at"], en)),
                               (t("游戏版本", "Game version"), a["game_version"], b["game_version"])):
        details.append(f"{item} · {before or unknown} → {after or unknown}")
    if not a["game_version"] or not b["game_version"] or a["game_version"] != b["game_version"]:
        limitations.append(t("游戏版本不同或未核实。", "Game versions differ or are unknown."))
    for key, label in (("gpu", "GPU"), ("cpu", "CPU"), ("ram_gb", t("内存 GB", "RAM GB")),
                       ("driver_version", t("驱动版本", "Driver version")), ("os_build", "Windows Build")):
        x, y = old["device"][key], new["device"][key]
        if x is not None or y is not None:
            details.append(f"{label} · {x or unknown} → {y or unknown}")
        if x is not None and y is not None and x != y:
            limitations.append(t(f"{label}有变化。", f"{label} changed."))
        elif key in ("gpu", "driver_version") and (not x or not y):
            limitations.append(t(f"{label}信息不全。", f"Incomplete {label} information."))
    for name, summary, prefix in (("old", old, t("上次", "Previous")), ("new", new, t("本次", "Current"))):
        details.append(prefix + " · " + _test_line(summary, en))
        if summary["repair"]:
            from scripts.repair_actions import CARDS
            repair = summary["repair"]
            details.append(" · ".join((prefix, CARDS[repair["action"]][0][int(en)], REPAIR_STATES[repair["state"]][int(en)])))
        if name in outside or (name == "new" and repeated):
            details.append(prefix + t("沿用了其他时段或重复的记录，未计入复测。", " incident excluded from the test (duplicate or outside the test window)."))
            continue
        errors = (", " if en else "、").join(signal_label(key, lang) for key in summary["signals"]) or t("没有可对应的错误", "No matching errors")
        details.append(prefix + t("记录 · ", " records · ") + errors)
        q = summary["budget"]
        if q:
            details.append(prefix + t("显存用量 / 预算", " VRAM used / budget") + f" · {q['used_mb']:g} / {q['limit_mb']:g} MB")
        monitor = summary["monitor"]
        if monitor:
            details.append(prefix + " · " + _stamp(monitor["at"], en) + " · " + ", ".join(
                           metric_label(k, v, en) for k, v in monitor["readings"].items()))
    conclusion = {
        "not_tested": t("本次尚未复测", "Not retested yet"),
        "recurred": t("这次仍然出现了同样的问题", "The issue recurred during this test"),
        "no_recurrence": t("本次复测暂未复现", "No recurrence was reported during this test"),
        "inconclusive": t("本次复测结果还不明确", "The test result is inconclusive"),
    }[b["outcome"]]
    if limitations:
        conclusion += t("。两次记录只能作为参考，无法判断哪项操作有效。", ". The records are for reference only and cannot establish which change helped.")
    else:
        conclusion += t("。两次记录可以对照，仍不能凭一次结果确定原因。", ". Conditions are comparable. One result cannot establish the cause.")
    window = [*old["history"], old]
    window = [window[0], *window[1:][-(MAX_PRIOR - 1):], new]
    if len(window) > 2:
        details.append(t("更早的记录（首次诊断和保留的复测）", "Earlier records (baseline and retained tests)"))
        for row in window[:-2]:
            details.append(_stamp(row["diagnosed_at"], en) + " · " + _test_line(row, en))
    rounds = []
    for record in window:
        test = record["test"]
        meta = [SCENES[test["scenario"]][int(en)], test["game_version"]]
        if test["minutes"]:
            meta.append(str(test["minutes"]) + t(" 分钟", " min"))
        if test["runs"]:
            meta.append(str(test["runs"]) + t(" 次", " runs"))
        meta.append(_performance_line(record["performance"], en))
        if record["repair"]:
            meta.append(REPAIR_STATES[record["repair"]["state"]][int(en)])
        changes = (", " if en else "、").join(CHANGES[k][int(en)] for k in test["changes"])
        rounds.append({"when": _stamp(test["test_at"] or record["diagnosed_at"], en),
                       "context": " · ".join(filter(None, meta)),
                       "changes": changes or t("未记录改动", "No change recorded"),
                       "outcome": OUTCOMES[test["outcome"]][int(en)]})
    result = {"summary": conclusion, "comparable": not limitations, "details": details, "limitations": limitations,
              "rounds": rounds}
    if a["game_version"] != b["game_version"]:
        result["versions"] = version_view(old, new, lang)
    return result


def retest_priorities(report):
    """Previously tried single changes are hints, never commands. Stop at any change in context."""
    prior = report.get("prior_rounds")
    if not prior:
        return set(), False
    current = build_summary(report)
    current_test = current["test"]
    if current["system_stop"] or prior[-1]["system_stop"]:
        return set(), False
    if current_test["outcome"] == "no_recurrence":
        # Recording what the player saw needs no version inference. A later event still takes precedence.
        start = timestamp(current_test["test_at"])
        event = timestamp(current["incident_at"])
        minutes = current_test["minutes"]
        other = prior[-1]["test"]["scenario"]
        observed = bool(current_test["same_scene"] is True and current_test["runs"] and minutes and start
                        and (other == current_test["scenario"] or "unknown" in (other, current_test["scenario"]))
                        and start > timestamp(prior[-1]["diagnosed_at"])
                        and timestamp(current["diagnosed_at"]) - start >= timedelta(minutes=minutes)
                        and (not event or event < start))
        return set(), observed
    if not current_test["game_version"] or current_test["scenario"] == "unknown":
        return set(), False
    suppressed = set()
    for before, row in reversed(list(zip(prior, [*prior[1:], current]))):
        now, prev = row["test"], before["test"]
        if (before["system_stop"] or row["system_stop"] or now["same_scene"] is not True or
                prev["scenario"] != now["scenario"] or prev["game_version"] != now["game_version"]
                or row["branch"] != before["branch"] or before["device"] != row["device"]
                or _fps_context(before["performance"]) != _fps_context(row["performance"])
                or any(before["performance"].get(k) != row["performance"].get(k) for k in ("resolution", "target_fps"))
                or (row["signals"] and before["signals"] and set(row["signals"]) != set(before["signals"]))):
            break
        start, event = timestamp(now["test_at"]), timestamp(row["incident_at"])
        if (not start or not now["minutes"] or not now["runs"] or start <= timestamp(before["diagnosed_at"])
                or start > timestamp(row["diagnosed_at"])):
            break
        in_window = event and timedelta(0) <= event - start <= timedelta(minutes=now["minutes"])
        if now["outcome"] == "recurred" and len(now["changes"]) == 1 and (not event or in_window):
            change = now["changes"][0]
            if change != "other":
                suppressed.add(change)
    return suppressed, False


def attach_comparison(report, previous):
    """Return a new report, leaving this round's plan, facts and consent untouched."""
    old = validate_summary(previous)
    data = dict(report)
    data.pop("prior_rounds", None)
    current = build_summary(data)
    comparison = compare_summaries(old, current, data.get("lang"))
    if old["branch"] == current["branch"] and timestamp(old["diagnosed_at"]) < timestamp(current["diagnosed_at"]):
        prior = [*old["history"], {k: old[k] for k in _KEYS}]
        data["prior_rounds"] = [prior[0], *prior[1:][-(MAX_PRIOR - 1):]]
    else:
        comparison["rounds"] = []
    return dict(data, comparison=comparison)
