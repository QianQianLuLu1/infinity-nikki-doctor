"""One incident assessment and one actionable plan shared by all delivery formats.

The host owns consent and execution. Nothing in this module dispatches commands or
reads state from an old report. Agent additions are plain text, never operation IDs.
"""

from __future__ import annotations

import re
from threading import Lock
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from scripts import SKILL_VERSION
from scripts.actions_approval import finished_snapshot, new_plan
from scripts.diagnosis_summary import CHANGES, attach_comparison, retest_priorities, test_info as validated_test
from scripts.actions_plan import build_cache_plan, build_repair_plan
from scripts.knowledge import filter_legacy_references
from scripts.parse_analysis import build_analysis
from scripts.report_redact import Redactor
from scripts.player_context import normalize_observations
from scripts.report_support_bundle import build_support_bundle


def ensure_decision(report: dict, lang: str | None = None) -> dict:
    """Also render pre-0.5 snapshots without inventing a completed operation."""
    data = filter_legacy_references(report)
    code = lang or data.get("lang") or "zh-CN"
    plan = data.get("repair_plan")
    if isinstance(plan, dict) and plan.get("purpose") == "quality":
        return data
    if isinstance(plan, dict) and plan.get("purpose") in ("cache_clean", "cache_restore", "cache_verify"):
        data["analysis"] = _cache_assessment(plan, code)
        return data
    if not isinstance(data.get("analysis"), dict) or not data["analysis"].get("cause"):
        incident = data.get("input")
        data["analysis"] = build_analysis(
            data, code, incident_at=incident.get("incident_at") if isinstance(incident, dict) else None
        )
    if not isinstance(plan, dict) or not all(isinstance(plan.get(k), list) for k in ("agent", "manual")):
        data["repair_plan"] = build_repair_plan(data, code)
    return safety_context(data)


_GUIDE_ACTIONS = {
    "official_repair_integrity": "launcher_repair",
    "raytracing_toggle_check": "quality_tier_adjust",
    "dedicated_gpu_settings": "gpu_preference_high_performance",
    "pagefile_auto_manage": "pagefile_enable",
    "driver_tiered_guidance": "driver_install",
    "vc_redist_repair": "runtime_install",
    "m1_safe_cache_clean_guide": "cache_clean",
}


def safety_context(data):
    """A system stop also overrides generic testing instructions in the technical view."""
    scope = data["analysis"].get("scope") or {}
    if data["analysis"].get("status") == "pending_incident":
        for key in ("support_bundle", "actions", "restart_gate", "knowledge", "comparison", "prior_rounds"):
            data.pop(key, None)
        data.update(top_reasons=[], guide_cards=[], advice_summary={})
        if data.get("triage"):
            data["triage"] = dict(data["triage"], hypotheses=[], actions_planned=[])
        return data
    if not (scope.get("system_stop") or scope.get("fatal_hardware_error")):
        if scope.get("performance") or scope.get("network"):
            data["top_reasons"] = []
            data["guide_cards"] = []
            data["advice_summary"] = {"immediate": [data["analysis"]["direction"]],
                                      "needs_confirmation": [], "official": []}
        elif data.get("guide_cards"):
            # Historical signatures are useful for lookup, but do not promote a
            # change that the incident review ruled out or the player excluded.
            plan = data["repair_plan"]
            current = {row["id"] for row in plan["agent"] + plan["manual"]}
            cards = []
            for card in data["guide_cards"]:
                key = card.get("card_id")
                if key in _GUIDE_ACTIONS and (_GUIDE_ACTIONS[key] not in current
                        or key == "raytracing_toggle_check" and scope.get("graphics_trial") != "ray_tracing"):
                    card = dict(card, emphasized=False, relevance="baseline")
                cards.append(card)
            data["guide_cards"] = sorted(cards, key=lambda row: not row.get("emphasized"))
        return data
    data.pop("knowledge", None)
    notice = ("Pause game tests. Contact device support and review existing records only."
              if data.get("lang") == "en" else "请暂停游戏测试，联系设备技术支持。目前只需核对已有记录。")
    en = data.get("lang") == "en"
    data["top_reasons"] = [dict(row, actions=[], advice_tier="needs_confirmation") for row in data.get("top_reasons") or []]
    data["advice_summary"] = {"immediate": [notice], "needs_confirmation": [], "official": []}
    # Keep the reference section, with a single relevant guide instead of repeated
    # warnings under tasks that should not be attempted while Windows is unstable.
    data["guide_cards"] = [{
        "card_id": "system_support", "emphasized": True, "links": [], "safety_note": "",
        "title": "What to bring to device support" if en else "联系设备技术支持时需要哪些记录",
        "summary": notice,
        "steps": [
            "Keep the incident time, stop code and related Windows event IDs." if en else
            "保留出错时间、蓝屏停止代码和相关 Windows 事件编号。",
            "Remove names, paths and account identifiers before sharing." if en else
            "分享前请隐去姓名、文件路径和账号等个人信息。",
        ],
    }]
    if data.get("official_verification"):
        data["official_verification"] = dict(data["official_verification"], user_confirmation_steps=[
            "Check the version from existing records. Keep the game closed." if en else
            "如需核对版本，请查看已有记录，不要为此启动游戏。"])
    if scope.get("graphics_trial"):
        data["analysis"] = dict(data["analysis"], scope=dict(scope, graphics_trial=None))
    if data.get("triage"):
        triage = data["triage"]
        data["triage"] = dict(triage, questions=[], notes=[notice], actions_planned=[],
                              hypotheses=[dict(row, verification=[]) for row in triage.get("hypotheses") or []])
    if data.get("actions"):
        data["actions"] = dict(data["actions"], items=[], count=0, restart_required_actions=[])
        data.pop("restart_gate", None)
        data["actions"].pop("restart_gate", None)
    return data


def align_graphics_advice(data):
    """The plan controls all active graphics suggestions, never older aggregate samples."""
    plan = data.get("repair_plan") or {}
    if plan.get("purpose") != "diagnosis" or not data.get("quality_budget"):
        return data
    scope = data["analysis"].get("scope") or {}
    trial = scope.get("graphics_trial")
    item = next((row for row in plan["manual"] if row["id"] == "quality_tier_adjust"), None)
    options = []
    adjustments = []
    budget = data["quality_budget"]
    if item and trial:
        options.append({"kind": trial, "title": item["title"], "detail": item["why"] + " " + item["steps"][-1],
                        "verify": item["verify"][0], "rollback": item["rollback"][0],
                        "status": "待验证假设", "evidence_level": "技术推断"})
        if trial == "texture":
            adjustments = [r for r in budget.get("suggested_downgrade", []) if r.get("key") == "sg.TextureQuality"][:1]
    data["quality_budget"] = dict(budget, suggested_downgrade=adjustments, candidate_stability_options=options,
                                  expected_peak_mb=None, recommended_advisory=[])
    card = data.get("device_card") or {}
    if card.get("tier"):
        data["device_card"] = dict(card, tier=dict(card["tier"], adjustments=adjustments, stability_candidates=options,
                                                   expected_peak_mb=None, advisory=[]))
    return data


def _cache_assessment(plan: dict, lang: str) -> dict:
    def t(zh, en):
        return en if lang == "en" else zh

    item = plan["agent"][0]
    restore = plan["purpose"] == "cache_restore"
    scope = (", " if lang == "en" else "、").join(item.get("targets") or item.get("groups") or [])
    why = (t("只恢复缺失的文件，保留已经存在的文件。", "Only missing files can be restored. Existing files are kept.")
           if restore else t(f"本次只涉及 {scope} 的通用缓存，不会修改游戏文件。",
                            f"Only the shared {scope} caches are in scope. Game files are untouched."))
    if not item.get("allow_write"):
        why = t("当前只能查看缓存信息，不会改动文件。", "Only a read-only check is available. No files will change.")
    state = item.get("status")
    code = item["code"]
    if plan["purpose"] == "cache_verify":
        message = (t(f"选定自己的备份清单，回到对话发送「执行 {code}」。",
                     f'Select your own manifest and send “Run {code}” in chat.') if state == "pending" else
                   t("请查看下方校验结果。", "Review the verification result below."))
        return {"status": "task", "cause": item["title"], "basis": [item["why"]], "direction": message, "rule_ids": []}
    if state == "pending":
        direction = t(f"回到对话发送「执行 {code}」，先查看文件清单。", f"Send “Run {code}” in chat to see the file list.")
        if item.get("allow_write"):
            direction += t("写入前请保存进度，退出游戏和启动器。", " Before making changes, save your progress and close the game and launcher.")
    elif state == "waiting_confirmation":
        direction = t("请检查文件清单和备份位置，再决定是否继续。", "Review the list and backup location before continuing.")
    elif state in ("approved", "running"):
        direction = t("请等待本次操作的结果。", "Wait for the result of this step.")
    else:
        direction = t("请查看下方结果。", "Review the result below.")
    return {"status": "task", "cause": item["title"], "basis": [why], "rule_ids": [], "direction": direction}


def cache_delivery(request_id, *, groups=None, targets=None, restore=False, verify=False, lang="zh-CN", allow_write=True):
    """Build a standalone request. Never read cache files or launch diagnostics."""
    plan = build_cache_plan(request_id, groups=groups, targets=targets, restore=restore, verify=verify, lang=lang, allow_write=allow_write)
    return ensure_decision({"lang": plan["lang"], "repair_plan": plan, "redaction": {"applied": True},
                            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                            "schema_version": "cache_task.v1", "mode": "cache", "skill_version": SKILL_VERSION})


def _note(value: str) -> str:
    """Do not carry raw console output, local manifests or tokens into the report."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("复核说明和回报须使用非空的脱敏短句")
    text = re.sub(r"(?i)(?:CLEAN|RESTORE)-[a-z0-9_-]+", "<TOKEN>", value)
    text = re.sub(r"(?i)https?://[^\s，。]+", "<URL>", text)
    text = re.sub(r"(?:[a-zA-Z]:[\\/]|\\\\)[^\n，。]+", "<PATH>", text)
    return Redactor().redact(" ".join(text.split()))


def _check_input(report: dict) -> None:
    if (report.get("mode") in ("summary_comparison", "quality_comparison", "health_history", "quality_trial", "update_check")
            or report.get("schema_version") in ("summary_comparison.v1", "quality_comparison.v1", "health_view.v1",
                                                 "health_history.v1", "quality_trial.v1", "update_check.v1")):
        raise ValueError("档案、体检和对比结果仅供查看，不能作为新诊断或操作依据")
    if (report.get("redaction") or {}).get("applied") is not True:
        raise ValueError("只允许使用已脱敏的诊断结果")


# A host must pin the latest round. Also reject replay and races inside a running
# process. No player details, replies, report text or permissions are persisted.
_DISPATCH_LOCK = Lock()
_DISPATCHED: set[str] = set()


def _claim_dispatch(plan_id):
    from scripts.actions_approval import ApprovalError
    with _DISPATCH_LOCK:
        if plan_id in _DISPATCHED:
            raise ApprovalError("这次授权已使用。再次检查需要新的清单和确认。")
        _DISPATCHED.add(plan_id)


def network_delivery(report, running, *, current_plan_id):
    """Only a pinned proposal and a fresh, separately approved action can call the helper."""
    from scripts import actions_approval as gate
    from scripts.collect_win_cim import check_official_connection
    from scripts.network_advice import public_check, check_text

    _check_input(report)
    item = gate.active_network(running, presented=report["repair_plan"], current_plan_id=current_plan_id)
    incident = (report.get("input") or {}).get("incident_at")
    scope = build_analysis(report, incident_at=incident)["scope"]
    region = (report.get("network") or {}).get("region")
    if (scope.get("system_stop") or scope.get("fatal_hardware_error") or not scope.get("network")
            or item["region"] != region or report["network"].get("check")):
        raise gate.ApprovalError("检查范围变化，请重新列出本轮网络检查")
    _claim_dispatch(current_plan_id)
    public = public_check(check_official_connection(region), region)
    status = "succeeded" if public["tcp"] == "ok" else "failed"
    finished = gate.record_result(running, item["code"], status, check_text(public, report.get("lang") == "en"),
                                  current_plan_id=current_plan_id)
    result = result_delivery(report, finished)
    result["network"] = dict(report["network"], check=public)
    result["analysis"] = build_analysis(result, incident_at=incident)
    if result.get("support_bundle"):
        result["support_bundle"] = build_support_bundle(result)
    return result


def monitor_delivery(report, running, *, current_plan_id):
    """The host passes its current, pinned in-memory round after approval and start_next."""
    from scripts import actions_approval as gate
    from scripts.collect_monitor import collect_live, collect_sensors

    _check_input(report)
    item = gate.active_monitor(running, presented=report["repair_plan"], current_plan_id=current_plan_id)
    analysis = build_analysis(report, incident_at=(report.get("input") or {}).get("incident_at"))
    scope = analysis["scope"]
    if scope.get("system_stop") or scope.get("fatal_hardware_error") or not scope.get("performance"):
        raise gate.ApprovalError("暂停采样，重新核对当前情况")
    source = item.get("sensor_source")
    _claim_dispatch(current_plan_id)
    trace = (collect_sensors(source, item["seconds"], incident_at=(report.get("input") or {}).get("incident_at"))
             if source else collect_live(item["seconds"]))
    count = trace["sample_count"]
    message = (f"Received {count} system samples." if report.get("lang") == "en" else f"获得 {count} 组系统读数。")
    if source:
        message = (f"Received {count} sensor samples." if report.get("lang") == "en" else f"获得 {count} 组传感器读数。")
    finished = gate.record_result(running, item["code"], "succeeded" if count else "failed",
                                  message, current_plan_id=current_plan_id)
    result = result_delivery(report, finished)
    result["monitoring"] = [trace]
    result["analysis"] = build_analysis(result, incident_at=(report.get("input") or {}).get("incident_at"))
    return result


def prioritize_retest(report, previous=None):
    """Filter only a newly proposed plan. Never edit an approved plan or replay any action."""
    data = attach_comparison(report, previous) if previous is not None else report
    plan = data["repair_plan"]
    if plan["status"] not in ("pending", "unavailable") or plan["purpose"] != "diagnosis":
        return data
    skipped, observe = (retest_priorities(data) if data.get("prior_rounds") and data.get("comparison")
                        else (set(), False))
    tried = set(((data.get("observations") or {}).get("case") or {}).get("tried", ()))
    if not (tried or skipped or observe):
        return data
    en = plan["lang"] == "en"
    mapping = {"cache_clean": "cache_clean", "prepare_cache": "cache_clean", "launcher_repair": "verify_files",
               "driver_install": "driver", "runtime_install": "runtime"}
    def keep(row):
        return not observe and (row.get("change") or mapping.get(row["id"])) not in (tried | set(skipped))
    actions = [row for row in plan["agent"] if keep(row)]
    tasks = [row for row in plan["manual"] if keep(row)]
    if not skipped and not observe and len(actions) == len(plan["agent"]) and len(tasks) == len(plan["manual"]):
        return data
    names = (", " if en else "、").join(CHANGES[k][int(en)] for k in sorted(skipped))
    if observe:
        direction = ("No recurrence so far. Keep the settings unchanged and note any new symptoms."
                     if en else "本次暂未复现。保持当前设置，正常游玩时留意是否再次出现。")
    elif not skipped:
        direction = ("Skip the steps you already tried. Check what changed and whether the same issue returned."
                     if en else "先跳过已经试过的步骤，核对当时改了什么、同一问题是否再出现。")
    else:
        direction = (f"The problem recurred after these trials ({names}). Skip repeating them and check new evidence."
                     if en else f"尝试过的改动包括{names}，之后问题仍出现。先跳过这些步骤，核对新记录。")
    analysis = dict(data["analysis"], direction=direction,
                    scope=dict(data["analysis"]["scope"], retest_adjusted=True, observe_only=observe))
    if observe:
        analysis["cause"] = ("The player reported no recurrence during this test. Longer-term stability is unknown."
                             if en else "本次复测期间，玩家反馈暂未复现。长期稳定性还需要观察。")
        test = data["test_info"]
        analysis["basis"] = [(f"You reported {test['runs']} run(s) over {test['minutes']} minutes in the same scene."
                              if en else f"玩家确认在同一场景测试了 {test['runs']} 次，共 {test['minutes']} 分钟。")]
        analysis["factors"] = []
        analysis.update(incident_at=None, rule_ids=[], dimension=None, confidence="low", status="reported")
        analysis["scope"] = dict(analysis["scope"], monitor_near_incident=False, corrected_hardware_error=False,
                                 quality_budget={}, trace_offsets=[])
    if not any(row["id"] == "quality_tier_adjust" for row in tasks):
        analysis["scope"] = dict(analysis["scope"], graphics_trial=None)
    if not any(row.get("change") == "shadow_down" for row in tasks) and analysis["scope"].get("performance_step") == "shadow_down":
        if not observe:
            analysis["cause"] = ("High GPU load was recorded. The retest takes precedence."
                                 if en else "记录显示显卡负载较高，请结合复测结果判断。")
        analysis["scope"] = dict(analysis["scope"], performance_step="observe")
    fresh = new_plan(actions, tasks, plan["lang"], [plan["plan_id"], sorted(skipped), observe])
    data = dict(data, analysis=analysis, repair_plan=fresh)
    data["advice_summary"] = {"immediate": [direction], "needs_confirmation": [], "official": []}
    data["guide_cards"] = []
    data["top_reasons"] = [dict(row, actions=[]) for row in data.get("top_reasons") or []]
    data["triage"] = dict(data.get("triage") or {}, actions_planned=[row["id"] for row in actions + tasks])
    data.pop("actions", None)
    data.pop("restart_gate", None)
    return data


def retest_delivery(report, *, test, observations=None, monitor_samples=None):
    """Summarize a later player update in this chat. Never reuse evidence or collect anything."""
    from scripts.diagnosis_summary import build_summary
    return retest_from_summary(build_summary(report), test=test, lang=report.get("lang") or "zh-CN",
                               observations=observations, monitor_samples=monitor_samples)


def retest_from_summary(previous, *, test, lang="zh-CN", observations=None, monitor_samples=None):
    """Compare feedback to a selected summary without probing or inheriting any approvals."""
    from scripts.diagnosis_summary import validate_summary
    from scripts.player_context import timestamp
    from scripts.validate import ValidationError, validate_lang

    old = validate_summary(previous)
    info = validated_test(**test)
    now = datetime.now(timezone.utc)
    start = timestamp(info["test_at"])
    if old["system_stop"]:
        raise ValidationError("上次有系统异常，请暂停复测并优先检查系统稳定性")
    if old["repair"] and old["repair"]["state"] not in ("verified", "restored"):
        raise ValidationError("所选操作未完成核验，请先核对实际状态，或选择一份已确认的诊断摘要")
    if not start or not timestamp(old["diagnosed_at"]) < start <= now or info["outcome"] == "not_tested":
        raise ValidationError("请核实上次诊断后实际复测的开始时间和结果")
    if info["minutes"] and now - start < timedelta(minutes=info["minutes"]):
        raise ValidationError("所填复测时段尚未结束，请核对开始时间和时长")
    en = validate_lang(lang) == "en"
    data = {"schema_version": "m2.v1", "skill_version": SKILL_VERSION, "mode": "feedback",
            "redaction": {"applied": True}, "lang": "en" if en else "zh-CN",
            "generated_at_utc": now.isoformat(timespec="seconds"),
            "triage": {"branch": old["branch"], "scenario": info["scenario"]}, "input": {}}
    result = prepare_delivery(data, previous=old, test=info, observations=observations,
                              monitor_samples=monitor_samples, capabilities={})
    analysis = result["analysis"]
    note = ("Player feedback only. This update did not read the device or logs again." if en else
            "本轮依据玩家反馈，未重新读取设备或日志。")
    analysis["limitations"].insert(0, note)
    if not (analysis["scope"].get("system_stop") or analysis["scope"].get("fatal_hardware_error")):
        if info["outcome"] == "no_recurrence":
            analysis["cause"] = ("No recurrence was reported during this test." if en else "玩家反馈本次复测暂未复现。")
            analysis["direction"] = ("Keep the current settings and watch for recurrence." if en else
                                     "保留当前设置，正常游玩时留意是否复发。")
            result["repair_plan"] = new_plan([], [], result["lang"], uuid4().hex)
        elif not analysis["scope"].get("performance"):
            analysis["cause"] = ("The issue recurred according to the player. The cause remains unknown." if en else
                                 "玩家反馈同样的问题再次出现，原因仍待核实。") if info["outcome"] == "recurred" else (
                                 "The test result is unclear." if en else "复测结果还不明确。")
            analysis["direction"] = ("Check the time and any new error in this test." if en else
                                     "请核对这次复测的时间和新出现的报错。")
    return result


def _update_references(data, previous):
    if "knowledge" not in data:
        return
    from scripts.knowledge import knowledge_for
    current, prior = data.get("test_info") or {}, previous.get("test_info") or {}
    if current.get("game_version") != prior.get("game_version"):
        # A match on a previous build is no longer applicable.
        from scripts.parse_references import review_references
        review = review_references(None, data.get("official_verification") or {},
                                   branch=(data.get("triage") or {}).get("branch"),
                                   game_version=current.get("game_version"))
        review["sources"] = [row for row in (data.get("reference_review") or {}).get("sources", [])
                             if not row.get("game_version")]
        data["reference_review"] = review
    elif current.get("scenario") == prior.get("scenario"):
        return
    data["knowledge"] = knowledge_for(data)


def prepare_delivery(report: dict, *, review: dict | None = None, capabilities: dict | None = None,
                     exclude_ids=(), follow_up: dict | None = None, observations: dict | None = None,
                     test: dict | None = None, previous: dict | None = None,
                     monitor_samples: list | None = None, monitor_source: str = "windows",
                     incident_choice: int | None = None) -> dict:
    """Review a redacted CLI snapshot before presenting it. Rebuild, never inherit approval."""
    if monitor_source not in ("windows", "lhm", "ohm"):
        raise ValueError("未知的监测来源")
    if capabilities is not None:
        capabilities = dict(capabilities, monitor_source=monitor_source)
    if monitor_source != "windows" and ((capabilities or {}).get("sensor_read") is not True
                                        or capabilities.get("diagnostics") is not True):
        raise ValueError("宿主缺少本机传感器读取权限")
    _check_input(report)
    data = filter_legacy_references(report)
    # A new assessment only gets a history note at its own final delivery.
    data.pop("recurrence", None)
    if data.get("mode") == "quality" or (data.get("repair_plan") or {}).get("purpose") == "quality":
        raise ValueError("请用 quality_delivery 更新画质建议，独立咨询不提供故障操作授权")
    if (data.get("repair_plan") or {}).get("purpose") == "windows_repair":
        raise ValueError("修复卡不能转回诊断或恢复授权，请用本次诊断原件")
    if (data.get("repair_plan") or {}).get("purpose") in ("cache_clean", "cache_restore", "cache_verify"):
        raise ValueError("请用 cache_delivery 创建本轮缓存清单，不能从旧报告恢复授权")
    if incident_choice is not None:
        options = (report.get("analysis") or {}).get("incident_choices")
        if (not isinstance(options, list) or not (report.get("input") or {}).get("choose_incident")
                or type(incident_choice) is not int or not 0 <= incident_choice <= len(options)):
            raise ValueError("请使用本轮显示的故障编号或 0")
        if incident_choice:
            data["input"] = dict(data["input"], choose_incident=False, incident_index=incident_choice,
                                 incident_at=options[incident_choice-1]["at"])
        else:
            data["input"] = dict(data["input"], incident_declined=True)
    if observations is not None or "observations" in data:
        data["observations"] = normalize_observations(observations if observations is not None else data["observations"])
        if (report.get("analysis") or {}).get("scope", {}).get("system_stop"):
            data["input"] = dict(data.get("input") or {}, system_stop=True)
    if monitor_samples is not None:
        from scripts.collect_monitor import summarize_observations
        from scripts.player_context import SOURCES
        trace = summarize_observations(monitor_samples, incident_at=(data.get("input") or {}).get("incident_at"))
        data["monitoring"] = [row for row in data.get("monitoring", []) if row.get("source") not in SOURCES] + [trace]
    if test is not None:
        data["test_info"] = validated_test(**test)
    assessment = build_analysis(data, incident_at=(data.get("input") or {}).get("incident_at"))
    if "incident_choices" in assessment and (review or follow_up or previous):
        raise ValueError("请先确认故障时间，再进行复核或对比")
    stop = assessment["scope"].get("system_stop") or assessment["scope"].get("fatal_hardware_error")
    if stop and (review or follow_up):
        raise ValueError("发现系统异常，保留暂停复测的安全提示。请先确认电脑稳定。")
    if review:
        if not review.get("basis") or not set(review) <= {
            "cause", "confidence", "basis", "factors", "limitations", "direction"
        }:
            raise ValueError("修订判断需列出依据，不能覆盖原始证据或新增执行权限")
        for key, value in review.items():
            if key in {"basis", "factors", "limitations"}:
                if not isinstance(value, list):
                    raise ValueError(f"{key} 应为文字列表")
                assessment[key] = [_note(item) for item in value]
            elif key == "confidence":
                if value not in ("high", "medium", "low"):
                    raise ValueError("confidence 必须为 high、medium 或 low")
                assessment[key] = value
            else:
                assessment[key] = _note(value)
        assessment["reviewed"] = True
    data["analysis"] = assessment
    if follow_up:
        data["follow_up"] = {key: _note(follow_up[key]) for key in ("summary", "next_step")}
    data["repair_plan"] = build_repair_plan(data, capabilities=capabilities, exclude_ids=exclude_ids,
                                            round_id=uuid4().hex)
    if previous is None and (test is not None or observations is not None or monitor_samples is not None):
        data.pop("comparison", None)
        data.pop("prior_rounds", None)
    data = prioritize_retest(data, previous)
    _update_references(data, report)
    if data.get("support_bundle"):
        data["support_bundle"] = build_support_bundle(data)
    return safety_context(align_graphics_advice(data))


def result_delivery(report: dict, finished_plan: dict, *, follow_up: dict | None = None,
                    test: dict | None = None, previous: dict | None = None) -> dict:
    """Overlay only public results on the exact plan presented to the player."""
    _check_input(report)
    source = report["repair_plan"]
    finished_plan = finished_snapshot(finished_plan, presented=source)
    items = []
    for original, outcome in zip(source["agent"], finished_plan["agent"]):
        status = outcome["status"]
        if status not in ("succeeded", "skipped", "blocked", "cancelled", "failed"):
            raise ValueError("仍有未结束的操作")
        if "repair_state" in outcome:
            original = dict(original, repair_state=outcome["repair_state"])
        if outcome.get("files_changed") is True:
            original = dict(original, files_changed=True)
        items.append(dict(original, status=status,
                          result=_note(outcome["result"]) if outcome.get("result") else ""))
    display = dict(source, status=finished_plan["status"], agent=items, approval_prompt="", approval_example="")
    display.pop("state_id", None)
    data = dict(report, repair_plan=display)
    # An earlier retest on the proposal is not the outcome of this round.
    data.pop("recurrence", None)
    data.pop("follow_up", None)
    data.pop("comparison", None)
    data.pop("prior_rounds", None)
    prior = data.pop("test_info", None)
    if test is not None:
        data["test_info"] = validated_test(**test)
    elif prior:
        data["test_info"] = validated_test(scenario=prior["scenario"], game_version=prior["game_version"])
    if previous is not None:
        data = attach_comparison(data, previous)
    if follow_up:
        data["follow_up"] = {key: _note(follow_up[key]) for key in ("summary", "next_step")}
    if data.get("support_bundle"):
        data["support_bundle"] = build_support_bundle(data)
    _update_references(data, report)
    return ensure_decision(data)
