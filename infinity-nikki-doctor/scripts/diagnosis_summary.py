"""Explicit, structured history. Only categorical data and bounded measurements cross sessions."""

from __future__ import annotations

import re
from datetime import timedelta

from scripts.parse_analysis import signal_label
from scripts.parse_quality_budget import gpu_model, primary_gpu_adapter
from scripts.parse_signature_rules import RULES
from scripts.player_context import metric_label, readings, timestamp
from scripts.triage_symptom_branches import BRANCHES
from scripts.validate import ValidationError

SCHEMA = "diagnosis_summary.v1"
SCENES = {"unknown": ("场景未说明", "Scene unknown"), "launcher": ("启动器", "Launcher"),
          "login": ("登录", "Sign-in"), "loading": ("加载", "Loading"), "teleport": ("传送", "Teleport"),
          "world": ("地图探索", "World exploration"), "cutscene": ("过场动画", "Cutscene"),
          "wardrobe": ("换装", "Wardrobe"), "photo": ("拍照", "Photo mode"), "exit": ("退出游戏", "Exit")}
CHANGES = {"rt_off": ("关闭光追", "Ray tracing off"), "texture_down": ("降低贴图质量", "Lower textures"),
           "cache_clean": ("清理缓存", "Cache cleared"), "cache_restore": ("恢复缓存", "Cache restored"),
           "driver": ("更换驱动", "Driver changed"), "verify_files": ("验证游戏文件", "Game files verified"),
           "overlay_off": ("关闭悬浮窗", "Overlay off"), "recording_off": ("停止录制", "Recording off"),
           "close_app": ("退出后台程序", "Background app closed"), "runtime": ("更改运行库", "Runtime changed"),
           "other": ("其他改动", "Other change")}
OUTCOMES = {"not_tested": ("尚未复测", "Not retested"), "recurred": ("仍然复现", "Recurred"),
            "no_recurrence": ("暂未复现", "No recurrence so far"), "inconclusive": ("结果不明", "Inconclusive")}
CHECKS = {"deep_check": ("检查资源占用", "Resource sample"), "diagnostics_compare": ("检查新记录", "Checked new logs"),
          "sfc_scan": ("验证系统文件", "System file check"), "cache_preview": ("查看缓存清单", "Cache listing")}
_VERSION = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,4}")
_GPU = re.compile(r"(?:(?:RTX|GTX|RX|GT)\d{3,4}(?:TI|SUPER|TISUPER|XT|XTX|GRE|M)?(?:LAPTOP|MOBILE|MAXQ)?|ARC[AB]\d{3}M?)")
_CPU = re.compile(r"(?:I[3579]-\d{4,5}[A-Z]{0,3}|RYZEN[3579]-\d{4,5}(?:X3D|[A-Z]{0,3})|ULTRA[579]-\d{3}[A-Z]{0,3})")
_RULES = {r["rule_id"] for r in RULES}
_TEST_KEYS = {"scenario", "game_version", "test_at", "minutes", "runs", "outcome", "changes", "same_scene"}
_KEYS = {"schema_version", "diagnosed_at", "incident_at", "branch", "device", "signals",
         "budget", "monitor", "checks", "test", "system_stop"}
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


def validate_summary(data):
    """Reject extra keys, nonfinite readings, custom labels, free text and unknown schemas."""
    _require(isinstance(data, dict) and data.keys() == _KEYS and data["schema_version"] == SCHEMA)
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


def _device(report):
    adapter = primary_gpu_adapter(report)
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
            or (report.get("repair_plan") or {}).get("purpose") != "diagnosis"):
        raise ValidationError("仅支持为本次已脱敏的故障诊断生成摘要")
    analysis = report["analysis"]
    scope = analysis.get("scope") or {}
    test = _validate_test(report.get("test_info", test_info()))
    checks = []
    for item in report["repair_plan"].get("agent", []):
        if item.get("status") != "succeeded":
            continue
        key = item.get("id")
        if key in CHECKS:
            checks.append(key)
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
    return validate_summary({"schema_version": SCHEMA, "diagnosed_at": report.get("generated_at_utc"),
        "incident_at": analysis.get("incident_at"), "branch": (report.get("triage") or {}).get("branch", "unknown"),
        "device": _device(report), "signals": signals, "checks": checks, "budget": measure, "monitor": monitor,
        "system_stop": bool(scope.get("system_stop") or scope.get("fatal_hardware_error")), "test": test})


def _stamp(value, en):
    dt = timestamp(value)
    return dt.strftime("%Y-%m-%d %H:%M:%S UTC") if dt else ("Unknown" if en else "未知")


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
    return " · ".join(parts)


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
    elif not earlier or not later or later < earlier:
        limitations.append(t("缺少更晚的故障记录，不能据此判断问题是否解决。", "No later incident was identified. This cannot establish recovery."))
    if b["same_scene"] is not True or (a["scenario"] != b["scenario"] and "unknown" not in (a["scenario"], b["scenario"])):
        limitations.append(t("尚未确认两次测试场景相同。", "The two scenes have not been confirmed to match."))
    if not a["minutes"] or not b["minutes"] or not b["runs"] or not a["runs"]:
        limitations.append(t("缺少测试时长或次数。", "Duration or run count is missing."))
    elif a["minutes"] != b["minutes"] or a["runs"] != b["runs"]:
        limitations.append(t("两次测试的时长或次数不同。", "Test durations or run counts differ."))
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
        if elapsed is not None and (elapsed < timedelta(0) or (duration and elapsed > duration)):
            outside.add(name)
            limitations.append(t(f"{zh}所选故障记录不在复测时段内，不能算作这次复测的新错误。",
                                 f"The {eng} incident is outside its test window. Do not count it as a new test error."))
        elif elapsed is not None and record["outcome"] == "no_recurrence":
            limitations.append(t(f"{zh}复测时段仍有故障记录，请核对时间及记录来源。",
                                 f"An incident falls in the {eng} test window. Verify the time and source."))
    if a["outcome"] in ("not_tested", "inconclusive"):
        limitations.append(t("上次没有明确的测试结果。", "The previous test result is unknown."))
    if b["outcome"] in ("not_tested", "inconclusive"):
        limitations.append(t("还没有明确的复测结果。", "No definite retest result is available."))
    if len(b["changes"]) > 1:
        limitations.append(t("本次改变了多项设置，不能把变化归功于其中一项。", "Several changes prevent attribution to any single one."))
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
    return {"summary": conclusion, "comparable": not limitations, "details": details, "limitations": limitations}


def attach_comparison(report, previous):
    """Return a new report, leaving this round's plan, facts and consent untouched."""
    return dict(report, comparison=compare_summaries(previous, build_summary(report), report.get("lang")))
