"""Hypothesis generation and scoring for the adaptive triage (M4/T1).

Scoring is deliberately simple and explainable: `prior` (how common this cause is for the
branch) plus a fixed boost per *independently observed* evidence flag. Everything that
contributes is listed in `matched_evidence`, so a user can see why a hypothesis ranked where
it did. Hypotheses whose evidence was deliberately not collected are marked
`evidence_deferred` instead of being silently scored low.

Pure functions only.
"""

from __future__ import annotations

from typing import Any

from scripts.triage_symptom_branches import branch_meta

_EVIDENCE_BOOST = 18
_COST_ORDER = {"low": 0, "medium": 1, "high": 2}


def _confidence(score: int) -> tuple[str, str]:
    if score >= 60:
        return "high", "强"
    if score >= 40:
        return "medium", "中"
    return "low", "弱"


_VERIFY = {
    "connection_path": ("核对同一时段其他应用是否断线，以及当时的连接方式。", "只比较一种网络条件，保留原线路。"),
    "service_status": ("核对对应服务器区域和维护公告时间。", "区分账号提示、网络错误和进入世界时加载停滞。"),
    "app_hang": (
        "记录画面停住的时间、持续时长，以及游戏最后是恢复、退出还是被手动关闭。",
        "查看同一时间的 Windows 应用程序挂起事件和游戏日志。仅凭未响应提示无法判断显卡是否出错。",
    ),
    "vram_over_budget": (
        "对照出错前后的显存用量和当时的预算。缺少其中一项，就无法判断是否超额。",
        "如果本次清单建议降低贴图质量，请记下原值，只调低一档，再对比同一场景的记录。",
    ),
    "user_engine_ini_conflict": (
        "对照 Engine.ini 中已读取的设置，确认它们是在首次出错之前还是之后改动的。请保留原文件。",
        "只有本次方案建议对照且游戏内有对应选项时，记下原值，只在界面恢复一项默认值并复测，之后改回原值。",
    ),
    "missing_runtime": (
        "记录报错框中的 DLL 名称和位数，对照 VC++ 各架构状态与系统 DLL 清单。仅有错误码无法锁定缺少的组件。",
        "确认缺失组件后查阅对应的微软官方说明。若用户选择修复，复查相同组件状态和启动报错。",
    ),
    "gpu_timeout": (
        "核对游戏报错和显示驱动超时事件是否发生在同一时间，单独的黑屏描述无法确认驱动异常。",
        "查看当前驱动下是否有新记录，比较同一场景中的设备移除或超时报错，不据旧日志反复换驱动。",
    ),
    "background_gpu_contention": (
        "核对闪退时是否也运行了采样中出现的程序。检测到窗口不表示该程序已干扰游戏。",
        "只核对一个相关程序或功能，已排除的项目无需重复尝试。",
    ),
    "system_memory_pressure": (
        "核对崩溃时系统内存余量、内存不足的报错和页面文件状态，当前采样不能代替崩溃时读数。",
        "若余量确实偏低，保存工作后临时关闭一个高占用应用，对比同场景的新记录，再重新打开应用。",
    ),
    "network_or_cdn": (
        "核对停在下载还是校验，记录启动器错误码，查看相同时段的官方维护公告。",
        "若下载失败，可在网络稳定时重试同一下载并记录结果，校验失败则另查空间和文件完整性。",
    ),
    "insufficient_disk": (
        "确认实际安装盘和启动器显示的本次更新所需空间，比较当前可用容量。",
        "低于官方建议余量不能证明空间不足，核对启动器是否明确报告剩余容量不足。",
    ),
    "scene_or_version_issue": (
        "记录游戏版本、地图、任务和触发步骤，核对适用同一版本的公告及修复状态。",
        "对比相同设置下其他地点是否正常，只有固定场景能复现时优先整理复现步骤供客服核查。",
    ),
    "resource_pack_incomplete": (
        "核对出错区域和启动器显示的对应资源下载状态。",
        "仅在资源未完成时考虑通过官方入口补全，再复测相同位置并比较新报错。",
    ),
    "cache_corruption": (
        "先区分着色器编译、管线创建和资源包校验错误。只凭缓存存在或体积大不能确认损坏。",
        "决定清理缓存前请先查看文件清单，再次确认后才会备份并清理。",
    ),
    "hardware_instability": (
        "核对 WHEA 纠错事件的时间与设备类型，区分已纠正事件和严重错误。",
        "记录其他应用是否也出现类似现象。若发生蓝屏或系统持续不稳定，停止反复触发并联系技术支持。",
    ),
    "engine_driver_blacklist": (
        "记录引擎提示的具体型号和驱动版本，确认是否与当前物理显卡相符。",
        "对照厂商官方支持说明。若驱动已经变化，以当前版本新增的报错为准。",
    ),
    "system_file_damage": (
        "核对缺失的系统 DLL 名称、位数及其与报错模块的关系。",
        "若初步检查提示缺失，征得同意后可做只读完整性验证，记录结果再决定后续步骤。",
    ),
    "client_corruption": (
        "核对资源包读取或校验错误的具体文件和发生时间。",
        "若对应资源反复失败，确认安装渠道后通过官方工具验证，再对比新错误记录。",
    ),
    "gpu_driver_too_old": (
        "核对崩溃时和当前的显卡驱动版本，确认日志对应同一张物理显卡。",
        "依据厂商发布说明核查版本兼容性，不凭驱动日期或核显存在判断驱动损坏。",
    ),
    "adapter_selection": (
        "比较崩溃记录中的图形适配器名称和当前系统识别的实体显卡。",
        "确认系统是否存在另一张可用独显。未设置高性能偏好不能证明游戏使用了核显。",
    ),
}
_RT_VERIFY = {
    "fixed": (
        "用户反馈关闭光追后好转。先保持当前设置，在原场景观察是否稳定。",
        "记录复测次数和是否复发。单次好转不能确定根因，无需主动重现崩溃。",
    ),
    "still": (
        "用户反馈关闭光追后仍闪退。核对关闭之后新增的日志时间和报错。",
        "优先检查同一时间的显存预算和设备移除记录，区分旧的光追报错与新的故障。",
    ),
    "untested": (
        "先在游戏内 设置 → 图像 确认光追是否开启。若已关闭，直接核对最近的闪退记录。",
        "若已开启且证据相关，仅临时关闭光线追踪，复测相同场景，记录结果后可恢复原设置。",
    ),
}


def _verification_steps(hyp_id: str, rt_toggle: str | None) -> list[str]:
    if hyp_id == "raytracing_path":
        return list(_RT_VERIFY.get(rt_toggle, _RT_VERIFY["untested"]))
    return list(_VERIFY[hyp_id])


def score_hypotheses(
    branch: str,
    flags: dict[str, bool],
    deferred: set[str] | None = None,
    *,
    rt_toggle: str | None = None,
) -> list[dict[str, Any]]:
    """Rank the branch's candidate hypotheses against observed evidence flags.

    Every returned hypothesis carries `status="pending_verification"`: the score is a
    reference ranking for the executing Agent, never a final root-cause verdict.
    """
    deferred = deferred or set()
    meta = branch_meta(branch)
    out: list[dict[str, Any]] = []

    for item in meta.get("hypotheses") or []:
        hyp_id = str(item.get("id") or "")
        evidence_keys = [str(k) for k in (item.get("evidence") or [])]
        matched = [k for k in evidence_keys if flags.get(k)]
        waiting = [k for k in evidence_keys if k in deferred and not flags.get(k)]
        score = int(item.get("prior") or 0) + _EVIDENCE_BOOST * len(matched)
        basis = ("命中证据：" + "、".join(matched) if matched else
                 ("部分证据本次未采集：" + "、".join(waiting) if waiting else "根据症状推测，尚未找到相关报错"))
        # A player's A/B result adjusts the ranking, never the collected signatures.
        if hyp_id == "raytracing_path" and rt_toggle in ("fixed", "still"):
            delta = 8 if rt_toggle == "fixed" else -_EVIDENCE_BOOST
            score += delta
            result = "好转" if rt_toggle == "fixed" else "仍闪退"
            basis += f"。用户反馈关闭光追后{result}（{delta:+d} 分），需结合时间复核"
        if hyp_id in ("gpu_driver_too_old", "engine_driver_blacklist") and flags.get("multi_driver_recurrence"):
            score -= _EVIDENCE_BOOST
            basis += "。跨驱动复现降低单一版本回归的可能性（-18 分）"
        score = max(0, min(100, score))
        conf, conf_label = _confidence(score if matched else 0)
        out.append({
            "id": hyp_id,
            "label": item.get("label"),
            "score": score,
            "confidence": conf,
            "confidence_label": conf_label,
            "cost": item.get("cost") or "medium",
            "prior": int(item.get("prior") or 0),
            "evidence_keys": evidence_keys,
            "matched_evidence": matched,
            "evidence_deferred": waiting,
            "status": "pending_verification",
            "status_label": "待验证假设",
            "verification": _verification_steps(hyp_id, rt_toggle),
            "basis_note": basis,
        })

    out.sort(key=lambda h: (-h["score"], _COST_ORDER.get(h["cost"], 1)))
    for rank, item in enumerate(out, start=1):
        item["rank"] = rank
    return out


def top_hypothesis(hypotheses: list[dict[str, Any]]) -> dict[str, Any] | None:
    return hypotheses[0] if hypotheses else None
