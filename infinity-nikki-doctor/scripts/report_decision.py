"""One incident assessment and one actionable plan shared by all delivery formats.

The host owns consent and execution. Nothing in this module dispatches commands or
reads state from an old report. Agent additions are plain text, never operation IDs.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from uuid import uuid4

from scripts import SKILL_VERSION
from scripts.actions_approval import finished_snapshot
from scripts.diagnosis_summary import attach_comparison, test_info as validated_test
from scripts.actions_plan import build_cache_plan, build_repair_plan
from scripts.parse_analysis import build_analysis
from scripts.report_redact import Redactor
from scripts.player_context import normalize_observations
from scripts.report_support_bundle import build_support_bundle


def ensure_decision(report: dict, lang: str | None = None) -> dict:
    """Also render pre-0.5 snapshots without inventing a completed operation."""
    data = dict(report)
    code = lang or data.get("lang") or "zh-CN"
    plan = data.get("repair_plan")
    if isinstance(plan, dict) and plan.get("purpose") == "quality":
        return data
    if isinstance(plan, dict) and plan.get("purpose") in ("cache_clean", "cache_restore"):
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


def safety_context(data):
    """A system stop also overrides generic testing instructions in the technical view."""
    scope = data["analysis"].get("scope") or {}
    if not (scope.get("system_stop") or scope.get("fatal_hardware_error")):
        return data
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
    scope = (", " if lang == "en" else "、").join(item.get("groups") or [])
    why = (t("只恢复缺失的文件，保留已经存在的文件。", "Only missing files can be restored. Existing files are kept.")
           if restore else t(f"本次只涉及 {scope} 的通用缓存，不会修改游戏文件。",
                            f"Only the shared {scope} caches are in scope. Game files are untouched."))
    if not item.get("allow_write"):
        why = t("当前只能查看缓存信息，不会改动文件。", "Only a read-only check is available. No files will change.")
    state = item.get("status")
    code = item["code"]
    direction = t(f"请保存进度，退出游戏和启动器。回到对话发送「执行 {code}」，先查看文件清单。",
                  f"Save your progress and close the game and launcher. Send “Run {code}” in chat to see the file list.")
    if state == "waiting_confirmation":
        direction = t("请检查文件清单和备份位置，再决定是否继续。", "Review the list and backup location before continuing.")
    elif state in ("succeeded", "failed", "blocked", "skipped", "cancelled"):
        direction = t("请查看下方结果。", "Review the result below.")
    elif not item.get("allow_write"):
        direction = t(f"回到对话发送「执行 {code}」，查看文件清单。", f"Send “Run {code}” in chat to see the file list.")
    return {"status": "task", "cause": item["title"], "basis": [why], "rule_ids": [], "direction": direction}


def cache_delivery(request_id, *, groups=("DirectX",), restore=False, lang="zh-CN", allow_write=True):
    """Build a standalone request. Never read cache files or launch diagnostics."""
    plan = build_cache_plan(request_id, groups=groups, restore=restore, lang=lang, allow_write=allow_write)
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
    if (report.get("redaction") or {}).get("applied") is not True:
        raise ValueError("只允许使用已脱敏的诊断结果")


def prepare_delivery(report: dict, *, review: dict | None = None, capabilities: dict | None = None,
                     exclude_ids=(), follow_up: dict | None = None, observations: dict | None = None,
                     test: dict | None = None, previous: dict | None = None) -> dict:
    """Review a redacted CLI snapshot before presenting it. Rebuild, never inherit approval."""
    _check_input(report)
    data = dict(report)
    if data.get("mode") == "quality" or (data.get("repair_plan") or {}).get("purpose") == "quality":
        raise ValueError("请用 quality_delivery 更新画质建议，独立咨询不提供故障操作授权")
    if (data.get("repair_plan") or {}).get("purpose") in ("cache_clean", "cache_restore"):
        raise ValueError("请用 cache_delivery 创建本轮缓存清单，不能从旧报告恢复授权")
    if observations is not None or "observations" in data:
        data["observations"] = normalize_observations(observations if observations is not None else data["observations"])
    assessment = build_analysis(data, incident_at=(data.get("input") or {}).get("incident_at"))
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
    if data.get("support_bundle"):
        data["support_bundle"] = build_support_bundle(data)
    if test is not None:
        data["test_info"] = validated_test(**test)
    if previous is not None:
        data = attach_comparison(data, previous)
    elif test is not None or observations is not None:
        data.pop("comparison", None)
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
        if outcome.get("files_changed") is True:
            original = dict(original, files_changed=True)
        items.append(dict(original, status=status,
                          result=_note(outcome["result"]) if outcome.get("result") else ""))
    display = dict(source, status=finished_plan["status"], agent=items, approval_prompt="", approval_example="")
    display.pop("state_id", None)
    data = dict(report, repair_plan=display)
    # An earlier retest on the proposal is not the outcome of this round.
    data.pop("follow_up", None)
    data.pop("comparison", None)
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
    return ensure_decision(data)
