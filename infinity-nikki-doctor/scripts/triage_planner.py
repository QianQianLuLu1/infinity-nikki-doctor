"""Triage planner: which probes to run, which to skip, and what the evidence means (M4/T1).

Two phases, mirroring how a human would work:

1. **plan** (before any probe): decide branch, then decide the evidence worth collecting.
   Probes the branch does not need are skipped *with a written reason*, so the report never
   looks like it silently ignored something.
2. **refine** (after collection): score hypotheses against what was actually observed,
   identify candidates with supporting evidence, and record deferred
   evidence so an uncollected signal is never mistaken for a negative one.

Pure functions; the caller owns all I/O.
"""

from __future__ import annotations

from typing import Any

from scripts.triage_evidence import build_evidence_flags, eligible_actions
from scripts.triage_hypothesis import score_hypotheses, top_hypothesis
from scripts.triage_questionnaire import MAX_QUESTIONS, after_update, decide_branch, pick_questions, system_incident
from scripts.triage_symptom_branches import ALL_PROBES, NETWORK_BRANCHES, branch_meta
from scripts.scene_guidance import denied_interactions, infer_scene, interaction_codes, performance_pattern

_DEFERRED_PROBES_BY_FLAG = {
    "whea": "crash_events_query", "tdr_4101": "crash_events_query",
    "download_failure": "game_logs_and_crashes", "driver_blacklist": "ue_log_parse",
    "bg_gpu": "background_gpu_usage", "missing_runtime": "runtime_libraries",
    "system_dll_missing": "runtime_libraries",
}


def plan(
    symptom: str | None,
    hint: str | None,
    answers: dict[str, str] | None,
    deep_enabled: bool,
    scenario: str | None = None,
) -> dict[str, Any]:
    """Phase 1: choose the branch and the probe set (runs before any collection)."""
    branch, source, matched_keywords = decide_branch(symptom, hint, answers, scenario)
    meta = branch_meta(branch)

    skip = set(str(p) for p in (meta.get("skip_probes") or []))
    if deep_enabled:
        skip.discard("deep_sampling")
    else:
        skip.add("deep_sampling")
    skipped_probes = [
        {
            "probe": name,
            "reason": (
                "本次未选择实时性能采样"
                if name == "deep_sampling"
                else f"根据症状「{meta.get('label')}」，本次暂不检查此项"
            ),
        }
        for name in ALL_PROBES
        if name in skip
    ]
    planned = [name for name in ALL_PROBES if name not in skip]

    notes: list[str] = []
    questions = pick_questions(branch, answers, hint)
    pattern = performance_pattern(hint, answers) if branch == "performance" else None
    if pattern and pattern != "unspecified":
        questions = [q for q in questions if q["key"] != "performance_pattern"]
    label = meta.get("label")
    if system_incident(hint, answers):
        label = "系统蓝屏或意外重启"
        questions = []
    if source == "default":
        notes.append("还无法确定出错阶段，已保留基础检查。")
    if branch == "update_fail" and (answers or {}).get("stage") == "after":
        notes.append("你提到已经安装完成，但游戏打不开。请先确认是否有启动报错。")
        questions = pick_questions("launch_fail", answers)
    if after_update(hint) and branch != "update_fail":
        notes.append("更新后才出现异常。先核对游戏或驱动版本、首次异常时间和发生阶段，时间相邻不能证明更新导致异常。")
        if branch == "crash_in_play" and source == "hint":
            label = "更新后闪退（需核对发生阶段）"
            questions = (pick_questions("unknown", answers) + questions)[:MAX_QUESTIONS]
    if source == "hint":
        notes.append("你的描述中提到" + "、".join(matched_keywords))
    if any(s["probe"] != "deep_sampling" for s in skipped_probes):
        notes.append("这次只检查了与症状相关的项目，跳过的项目见下方清单。")

    return {
        "enabled": True,
        "system_stop": system_incident(hint, answers),
        "branch": branch,
        "scenario": scenario or infer_scene(hint),
        "interactions": interaction_codes(hint),
        "denied_interactions": denied_interactions(hint),
        **({"performance_pattern": pattern} if pattern else {}),
        "branch_label": label,
        "branch_source": source,
        "matched_keywords": matched_keywords,
        "planned_probes": planned,
        "skipped_probes": skipped_probes,
        "questions": questions,
        "answers": dict(answers or {}),
        "notes": notes,
    }


def refine(pre: dict[str, Any], snapshot: dict[str, Any] | None) -> dict[str, Any]:
    """Phase 2: score hypotheses and attach actions once evidence exists."""
    branch = str(pre.get("branch") or "unknown")
    skipped = {str(s.get("probe")) for s in (pre.get("skipped_probes") or []) if isinstance(s, dict)}
    # Historical crash signatures do not describe a loss of frame rate.
    context = snapshot
    if branch == "performance" or branch in NETWORK_BRANCHES:
        context = {k: (snapshot or {}).get(k) for k in ("system", "gpu_usage", "processes")}
    flags = build_evidence_flags(context, skipped_probes=skipped)
    if branch in NETWORK_BRANCHES:
        flags["near_network"] = bool(((snapshot or {}).get("network") or {}).get("near"))

    deferred = {flag for flag, probe in _DEFERRED_PROBES_BY_FLAG.items() if probe in skipped}
    answers = pre.get("answers") or {}
    toggle = answers.get("rt_toggle") if branch != "performance" and branch not in NETWORK_BRANCHES else None
    # A branch prior helps order supported leads, but is not itself evidence.
    hypotheses = [row for row in score_hypotheses(branch, flags, deferred, rt_toggle=toggle)
                  if row["matched_evidence"]]
    for rank, row in enumerate(hypotheses, 1):
        row["rank"] = rank
    actions = eligible_actions(snapshot or {}, flags, answers, triage_enabled=True)
    if branch == "performance" or branch in NETWORK_BRANCHES:
        actions = []

    leading = top_hypothesis(hypotheses)
    notes = list(pre.get("notes") or [])
    if flags["multi_driver_recurrence"]:
        notes.append("多个驱动版本下都发生过类似问题。请比较当时的场景、内存和后台占用。")
    if toggle == "fixed":
        notes.append("用户反馈关闭光追后好转。保持当前设置观察同一场景，记录是否复发，暂不叠加其他调整。")
    elif toggle == "still":
        notes.append("用户反馈关闭光追后仍闪退。先核对关闭后的新记录和场景，不重复测试同一开关。")
    elif toggle == "untested":
        notes.append("光追开关尚未对照。如已开启且记录相关，可仅改变这一项，在同一场景复测后恢复原设置。")
    if (not leading or leading["confidence"] == "low") and pre.get("questions"):
        notes.append("目前记录有限，回答上面的问题可以帮助缩小排查范围。")

    out = dict(pre)
    out["hypotheses"] = hypotheses
    out["leading_hypothesis"] = (leading or {}).get("id")
    out["leading_hypothesis_label"] = (leading or {}).get("label")
    out["leading_confidence"] = (leading or {}).get("confidence")
    out["evidence_flags"] = flags
    out["actions_planned"] = actions
    out["notes"] = notes
    return out
