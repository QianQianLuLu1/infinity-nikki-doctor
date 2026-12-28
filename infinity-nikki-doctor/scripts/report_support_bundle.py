"""Support-ticket bundle planner (M4/T7).

Users rarely know what customer service needs. This module turns a diagnosis into:

* a ready-to-paste ticket body (problem description + what was already tried + key evidence),
* an attachment list with redaction status and size budget,
* packaging instructions the harness follows (the harness creates the archive; this skill
  performs no writes and no uploads).

Pure module: builds dicts from the already-collected report.
"""

from __future__ import annotations

from typing import Any

from scripts.parse_analysis import signal_label

MAX_ATTACHMENT_MB = 20


def share_summaries(report, lang="zh-CN"):
    """Project this round onto fixed labels. Never clip a ticket, log or free-form note."""
    from scripts.diagnosis_summary import build_summary, CHANGES, CHECKS, OUTCOMES
    from scripts.scene_guidance import SCENES
    from scripts.triage_symptom_branches import branch_label
    from scripts.validate import ValidationError

    try:
        row = build_summary(dict(report, prior_rounds=[]))
    except (ValidationError, ValueError, KeyError, TypeError, AttributeError):
        return {}
    en = lang == "en"
    def t(zh, english):
        return english if en else zh

    test, device = row["test"], row["device"]
    missing = t("未记录", "Not recorded")
    def field(zh, english, value):
        return t(zh, english) + "  " + (value or missing)

    symptom = branch_label(row["branch"], en)
    if row["system_stop"]:
        symptom = t("电脑异常，请先暂停复测", "System instability. Pause tests first.")
    equipment = [device["cpu"], device["gpu"]]
    if device["ram_gb"]:
        equipment.append(f'{device["ram_gb"]:g} GB RAM')
    steps = [CHANGES[k][int(en)] for k in test["changes"]]
    outcome = OUTCOMES[test["outcome"]][int(en)]
    toggle = _d(_d(report.get("triage")).get("answers")).get("rt_toggle")
    if toggle in ("fixed", "still") and not steps and test["outcome"] == "not_tested":
        steps.append(CHANGES["rt_off"][int(en)])
        outcome = OUTCOMES["no_recurrence" if toggle == "fixed" else "recurred"][int(en)]
    lines = [t("《无限暖暖》PC 端求助", "Infinity Nikki PC · Help request"),
             field("现象", "Symptom", symptom), field("场景", "Scene", SCENES[test["scenario"]][int(en)]),
             field("配置", "Hardware", " · ".join(filter(None, equipment))),
             field("错误", "Errors", ", ".join(signal_label(key, lang) for key in row["signals"][:3])),
             field("已尝试", "Tried", ", ".join(steps)), field("结果", "Outcome", outcome)]
    from scripts.error_guidance import normalize_case, ATTEMPTS, SOURCES
    from scripts.diagnosis_summary import REPAIR_STATES
    from scripts.repair_actions import CARDS
    try:
        case = normalize_case(_d(report.get("observations")).get("case", {}))
    except ValueError:
        case = {}
    if case.get("codes"):
        lines.append(SOURCES[case["source"]][int(en)] + "  " + ", ".join(case["codes"]))
    if case.get("tried"):
        lines.append(field("以往尝试", "Previously tried", ", ".join(ATTEMPTS[k][int(en)] for k in case["tried"])))
    if row["repair"]:
        repair = row["repair"]
        label = CARDS[repair["action"]][0][int(en)]
        if repair["undo"]:
            label = t("撤销", "Undo ") + label
        lines.append(field("操作状态", "Operation status", label + " · " + REPAIR_STATES[repair["state"]][int(en)]))
    # Only structured, current-round readings and known check labels can leave
    # the report. Free-form notes and support ticket drafts are not share inputs.
    checks = _completed_checks(dict(report, lang=lang))
    checks.extend(CHECKS[k][int(en)] for k in row["checks"])
    extra = [field("故障时间", "Incident time", row["incident_at"]),
             field("游戏版本", "Game version", test["game_version"]),
             field("驱动版本", "Driver", device["driver_version"]),
             field("Windows 版本号", "Windows build", device["os_build"]),
             field("已完成检查", "Completed checks", (", " if en else "、").join(checks))]
    if not row["system_stop"]:
        perf = row["performance"]
        timing = [f'{perf[key]:g} {unit}' for key, unit in (
            ("game_ping_ms", t("ms 游戏延迟", "ms in-game ping")),
            ("sample_fps", t("FPS 采样帧率", "sampled FPS")),
            ("display_fps", t("FPS 显示帧率", "displayed FPS"))) if key in perf]
        if timing:
            extra.append(field("监测均值", "Measured averages", " · ".join(timing)))
        monitor = row["monitor"]
        if monitor:
            from scripts.player_context import metric_label
            extra.append(field("单次读数", "Single reading", " · ".join(
                metric_label(k, v, en) for k, v in monitor["readings"].items())))
    if test["minutes"] or test["runs"]:
        extra.append(field("复测时长与次数", "Duration and runs", " · ".join(filter(None, (
            f'{test["minutes"]} min' if test["minutes"] else "",
            str(test["runs"]) + t(" 次", " runs") if test["runs"] else "")))))
    extra.append(t("复现步骤　[请补充当时的操作]", "Steps to reproduce  [please fill in]"))
    return {"community": "\n".join(lines), "support": "\n".join(lines + extra)}


def _d(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _l(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _first_signature(report: dict[str, Any]) -> str:
    analysis = _d(report.get("analysis"))
    target = _l(analysis.get("rule_ids"))
    if analysis:
        return signal_label(target[0], report.get("lang")) if target else ""
    for item in _l(_d(report.get("crash_evidence")).get("signatures")):
        sig = _d(item)
        rule_id = str(sig.get("rule_id") or "")
        if target and rule_id != target[0]:
            continue
        if rule_id and not rule_id.startswith("fallback_") and sig.get("total_count", 1):
            return signal_label(rule_id, report.get("lang")) or sig.get("title") or ""
    return ""


def _completed_checks(rep: dict[str, Any]) -> list[str]:
    """Report only successful probes that returned useful data, never proposed actions."""
    ok = {_d(p).get("name") for p in _l(rep.get("probes")) if _d(p).get("status") == "ok"}
    sources = _d(_d(rep.get("crash_evidence")).get("sources_summary"))
    checks = [
        ("runtime_libraries", _d(rep.get("runtime_libs")).get("available"), "运行库在位检查"),
        ("gpu_and_driver", any(_d(a).get("driver_version") and _d(a).get("gpu_kind") == "discrete"
                               for a in _l(_d(rep.get("gpu")).get("adapters"))), "读取独立显卡驱动版本"),
        ("system_policy", _d(rep.get("system_policy")).get("available"), "系统策略只读检查"),
        ("ue_log_parse", _d(sources.get("ue_logs")).get("files_scanned"), "扫描游戏日志"),
        ("crash_context_parse", _d(sources.get("crash_contexts")).get("context_count"), "读取崩溃记录"),
        ("wer_report_scan", _d(sources.get("wer")).get("reports_scanned"), "读取 Windows 错误报告"),
        ("event_log_parse", _d(sources.get("event_log")).get("query_ok"), "查询系统事件"),
    ]
    english = {
        "runtime_libraries": "runtime libraries", "gpu_and_driver": "GPU driver",
        "system_policy": "system settings", "ue_log_parse": "game logs",
        "crash_context_parse": "game crash records", "wer_report_scan": "Windows error reports",
        "event_log_parse": "Windows events",
    }
    return [english[probe] if rep.get("lang") == "en" else label for probe, observed, label in checks
            if probe in ok and observed]


def build_support_bundle(report: dict[str, Any], generated_markdown: str | None = None) -> dict[str, Any]:
    """Use the incident chosen for the plan. Never infer that advice has been tried."""
    rep = _d(report)
    ce = _d(rep.get("crash_evidence"))
    sources = _d(ce.get("sources_summary"))
    system = _d(rep.get("system"))
    en = rep.get("lang") == "en"

    def t(zh, eng):
        return eng if en else zh

    missing = t("待补充", "to fill in")
    cards = [_d(a) for a in _l(_d(rep.get("gpu")).get("adapters"))
             if _d(a).get("gpu_kind") != "virtual_remote"]
    graphics = ", ".join(f"{a['name']} ({t('驱动', 'driver')} {a.get('driver_version') or missing})"
                         for a in cards if a.get("name")) or missing
    checks = _completed_checks(rep)
    triage = _d(rep.get("triage"))
    tried = _d(rep.get("follow_up")).get("summary") or {
        "fixed": t("关闭光线追踪后暂未复现，测试时长待核实", "No crash since disabling ray tracing. Duration unknown."),
        "still": t("关闭光线追踪后仍然闪退", "The crash persisted with ray tracing disabled."),
    }.get(_d(triage.get("answers")).get("rt_toggle"), missing)
    memory = system.get("total_ram_gb")
    analysis = _d(rep.get("analysis"))
    performance = bool(_d(analysis.get("scope")).get("performance"))
    network = _d(analysis.get("scope")).get("network")
    incident = analysis.get("incident_at") or missing
    signature = _first_signature(rep)
    topic = t("游戏无响应", "Game stopped responding") if triage.get("branch") == "app_hang" else (
        t("加载停滞", "Loading stalled") if triage.get("branch") == "loading_stall" else t("运行异常", "Game issue"))
    if performance:
        topic = t("掉帧或卡顿", "Low frame rate or stutter")
        tried = _d(rep.get("follow_up")).get("summary") or missing
    if network:
        from scripts.triage_symptom_branches import NETWORK_BRANCHES
        topic = NETWORK_BRANCHES[network][int(en)]
        signature = None
        tried = _d(rep.get("follow_up")).get("summary") or missing
    ticket_title = t(f"《无限暖暖》PC 端{topic}", f"Infinity Nikki PC – {topic}") + (f" ({signature})" if signature else "")
    body_lines = [
        t("您好，我在 PC 上玩《无限暖暖》时遇到了以下问题。", "Hello, I need help with an issue in Infinity Nikki on PC."),
        t(f"发生时间　{incident}", f"Time of the incident  {incident}"),
        t("游戏版本、所在场景和复现步骤　[请填写]", "Game version, location and steps to reproduce  [please fill in]"),
        t("错误记录　", "Error  ") + (signature or t("未找到能解释本次问题的报错", "No matching error was found.")),
        *([t("初步判断　", "Preliminary assessment  ") + analysis["cause"]] if analysis.get("cause") else []),
        "", t("系统　", "System  ") + f"{system.get('os_caption') or missing} (Build {system.get('os_build') or missing})",
        t("显卡　", "Graphics  ") + graphics,
        t("内存　", "Memory  ") + (f"{memory} GB" if memory is not None else missing),
        t("已检查　", "Checked  ") + (t("、", ", ").join(checks) or missing),
        t("已尝试的操作和结果　", "Steps tried and results  ") + tried,
        *[f"- {item['title']}　{item['result']}" for item in _l(_d(rep.get("repair_plan")).get("agent"))
          if _d(item).get("status") in ("succeeded", "failed") and item.get("result")],
        t("烦请协助查明原因，并告知还需要哪些材料。谢谢！", "Please help identify the cause and let me know what else you need. Thank you."),
    ]

    if performance:
        from scripts.scene_guidance import SCENES
        scene = SCENES.get(triage.get("scenario"), SCENES["unknown"])[int(en)]
        body_lines[2:4] = [
            t(f"场景　{scene}，请补充游戏版本与具体操作", f"Scene  {scene}. Please add the game version and steps."),
            t("性能记录　", "Performance  ") + (t("。", ". ").join(analysis.get("basis") or []) or missing),
        ]
    if network:
        body_lines[3] = t("网络情况　", "Network observations  ") + (t("。", " ").join(analysis.get("basis") or []) or missing)
    attachments: list[dict[str, Any]] = []
    if _d(rep.get("redaction")).get("applied") is True:
        attachments.append({
            "label": t("诊断报告", "Diagnosis report"),
            "path_hint": t("确认隐私信息已移除后再分享", "Check for private details before sharing"),
            "redaction_applied": True,
            "why": "便于客服核对时间线与设备环境",
            "size_budget_mb": 1,
        })
    if not performance and not network and _d(sources.get("ue_logs")).get("files_scanned"):
        attachments.append({
            "label": t("游戏日志", "Game log"),
            "path_hint": "Saved/Logs/*.log",
            "redaction_applied": False,
            "why": "仅选择与闪退时间对应的日志，外发前检查个人信息",
            "size_budget_mb": MAX_ATTACHMENT_MB,
        })
    if not performance and not network and _d(sources.get("crash_contexts")).get("context_count"):
        attachments.append({
            "label": "CrashContext",
            "path_hint": "Saved/Crashes/UECC-Windows-*/CrashContext.runtime-xml",
            "redaction_applied": False,
            "why": "可核对闪退时的画面与内存状态",
            "size_budget_mb": 5,
        })
    if not performance and not network and (ce.get("dumps_present") or _d(ce.get("dumps_metadata")).get("count")):
        attachments.append({
            "label": t("崩溃转储（.dmp）", "Crash dump (.dmp)"),
            "path_hint": "Saved\\Crashes\\UECC-Windows-*\\*.dmp",
            "redaction_applied": False,
            "why": "体积大，客服明确索要时再提供",
            "size_budget_mb": MAX_ATTACHMENT_MB,
        })

    return {
        "available": True,
        "ticket_title": ticket_title,
        "ticket_body": "\n".join(body_lines),
        "attachments": attachments,
        "packaging_owner": "agent_draft_user_confirm",
        "skill_performs_no_write": True,
        "packaging_steps": [
            "请核对时间和版本，补充出错时的具体操作，再自行提交",
            "如需附件，由用户核对脱敏范围后自行选择和打包",
            "是否上传工单及上传哪些附件完全由用户决定；本 Skill 与脚本绝不打包或外发任何文件",
        ],
        "privacy_notes": [
            "只分享核对过的脱敏报告。原始日志、崩溃记录与 .dmp 未脱敏，外发前请自行确认",
            "只在客服明确索要时提供 .dmp",
        ],
    }
