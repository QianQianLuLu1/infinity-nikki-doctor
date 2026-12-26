"""Device summary card + official-tier spec comparison for the report first screen.

Facts only: no "good/bad/weak" judgements, no root-cause presumption ("must be software"),
and no hardcoded tier label. The official baseline tier comes from `quality_budget`
(GPU mapped to official 平衡/精致/极致 config tiers), and current local settings are
reported separately via `current_reading` (never a bare "未确认" label).

Numbers come from already-collected read-only probes; this module performs no writes.
"""

from __future__ import annotations

from typing import Any

from scripts.parse_quality_budget import build_quality_budget, compare_requirements, primary_gpu_adapter

VERDICT_OK = "满足"
VERDICT_PARTIAL = "部分满足"
VERDICT_REFERENCE = "参考"
VERDICT_UNKNOWN = "未获取"


def _d(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _gib(mb: int | None) -> str | None:
    if not mb:
        return None
    return f"{round(mb / 1024, 1):g}GB"


def _kind_label(kind: str | None) -> str:
    return {
        "discrete": "独立显卡",
        "integrated": "集成显卡",
        "basic_display": "基本显示适配器",
        "virtual_remote": "虚拟/远控显示适配器",
    }.get(str(kind or ""), "显示适配器")


def _os_text(system: dict) -> str:
    caption = str(system.get("os_caption") or "").replace("Microsoft ", "").strip()
    build = system.get("os_build")
    if not caption:
        return "未获取"
    return f"{caption}（Build {build}）" if build else caption


def _reference_text(tiers: list[dict], field: str) -> str:
    grouped: dict[str, list[str]] = {}
    for row in tiers:
        value = row.get(field)
        if value:
            text = f"{value}GB" if field == "ram_gb" else str(value)
            grouped.setdefault(text, []).append(str(row.get("label") or row.get("key")))
    return "；".join(f"{'/'.join(labels)} {text}" for text, labels in grouped.items()) or "未获取"


def _spec_rows(report: dict, tiers: list[dict], budget: dict) -> list[dict[str, str]]:
    gpu = _d(report.get("gpu"))
    system = _d(report.get("system"))
    storage = _d(report.get("storage"))
    adapter = primary_gpu_adapter(report)
    gpu_ref = _d(budget.get("gpu_tier_match"))
    vram_mb = budget.get("vram_mb")
    rows: list[dict[str, str]] = []

    gpu_name = adapter.get("name")
    if gpu_name:
        kind = adapter.get("gpu_kind")
        if kind == "discrete" and gpu_ref.get("key"):
            verdict = VERDICT_OK
            source = "官方列名" if gpu_ref.get("evidence_level") == "官方确认" else "按官方参考卡推算"
            tier_note = f"，{source}：{gpu_ref['label']}"
        elif kind == "discrete":
            verdict = VERDICT_REFERENCE
            tier_note = "，" + (gpu_ref.get("basis") or "独显型号未在参考表内，请核对型号")
        elif kind == "integrated":
            verdict = VERDICT_PARTIAL
            tier_note = "（官方帮助页建议切换至独立显卡）"
        else:
            verdict = VERDICT_REFERENCE
            tier_note = ""
        actual = f"{gpu_name}（{_kind_label(kind)}）{tier_note}"
        if vram_mb:
            actual += f"，显存约 {_gib(vram_mb)}"
    else:
        verdict, actual = VERDICT_UNKNOWN, "未获取"
    rows.append({"item": "显卡", "official": _reference_text(tiers, "gpu"), "actual": actual, "verdict": verdict})

    # Show all thresholds but evaluate RAM and OS against the GPU's target tier.
    # When no model matched, only a result common to every tier is meaningful.
    target = next((t for t in tiers if t.get("key") == gpu_ref.get("key")), None)
    comparisons = [compare_requirements(system, t) for t in ([target] if target else tiers)]
    ram = _num(system.get("total_ram_gb"))
    for label, field, value in (("内存", "ram_gb", f"{ram:g}GB" if ram else "未获取"),
                                ("操作系统", "os", _os_text(system))):
        results = {c[field] for c in comparisons}
        if results == {True}:
            verdict = VERDICT_OK
        elif results == {False}:
            verdict = VERDICT_PARTIAL
            reference = target["label"] if target else "各档"
            value += f"（低于{reference}参考值）"
        elif results and None not in results:
            verdict = VERDICT_REFERENCE
        else:
            verdict = VERDICT_UNKNOWN
            if field == "os" and value != "未获取":
                value += "（缺少可比的系统构建号）"
        rows.append({"item": label, "official": _reference_text(tiers, field), "actual": value, "verdict": verdict})

    cpu_name = _d(report.get("cpu")).get("name")
    rows.append({"item": "处理器", "official": _reference_text(tiers, "cpu"),
                 "actual": str(cpu_name or "未获取"), "verdict": VERDICT_REFERENCE if cpu_name else VERDICT_UNKNOWN})

    # --- Free disk space row ---
    free_gb = _num(storage.get("free_gb"))
    meets = storage.get("meets_60gb_recommendation")
    if free_gb is None:
        space_verdict, space_actual = VERDICT_UNKNOWN, "未获取"
    else:
        space_verdict = VERDICT_OK if meets is True else VERDICT_PARTIAL
        media = storage.get("media_type")
        media_text = f"，{media}" if media in ("SSD", "HDD") else ""
        space_actual = f"剩余 {free_gb:g}GB{media_text}"
    rows.append({"item": "预留空间", "official": "60GB 以上（SSD 为佳）", "actual": space_actual, "verdict": space_verdict})

    # --- Discrete GPU mode row ---
    if gpu.get("has_discrete_gpu"):
        dgpu_verdict = VERDICT_OK
    elif gpu.get("only_integrated"):
        dgpu_verdict = VERDICT_PARTIAL
    else:
        dgpu_verdict = VERDICT_UNKNOWN
    pref = _d(gpu.get("user_gpu_preference"))
    pref_note = "，已设置按应用高性能偏好" if pref.get("explicit_high_performance_found") else ""
    rows.append({
        "item": "独显模式",
        "official": "建议使用独立显卡运行（官方帮助中心排查指引）",
        "actual": ("检测到独立显卡" + pref_note) if gpu.get("has_discrete_gpu") else (
            "仅检测到集成显卡" if gpu.get("only_integrated") else "未获取"
        ),
        "verdict": dgpu_verdict,
    })
    return rows


def build_device_card(report: dict | None, budget: dict | None = None, tier_map: dict | None = None) -> dict[str, Any]:
    """Assemble the first-screen card: device facts, official-tier comparison, tier advice."""
    from scripts.collect_tier_map import load_tier_map

    report = report if isinstance(report, dict) else {}
    tmap = tier_map if isinstance(tier_map, dict) else load_tier_map()
    budget = budget if isinstance(budget, dict) else build_quality_budget(report, tmap)

    cpu = _d(report.get("cpu"))
    gpu = _d(report.get("gpu"))
    system = _d(report.get("system"))
    storage = _d(report.get("storage"))
    discovery = _d(report.get("game_discovery"))
    adapter = primary_gpu_adapter(report)
    ov = _d(report.get("official_verification"))
    ram = _num(system.get("total_ram_gb"))
    effective_tiers = ov.get("effective_tiers") if isinstance(ov.get("effective_tiers"), list) else None

    vram_mb = budget.get("vram_mb") if isinstance(budget.get("vram_mb"), int) else None

    device_rows: list[dict[str, str]] = []
    cpu_name = cpu.get("name")
    if cpu_name:
        cores = cpu.get("cores")
        logical = cpu.get("logical")
        core_text = f"（{cores} 核 / {logical} 线程）" if cores and logical else ""
        device_rows.append({"item": "处理器", "value": f"{cpu_name}{core_text}"})
    else:
        device_rows.append({"item": "处理器", "value": "未获取"})

    if adapter.get("name"):
        gpu_value = f"{adapter['name']}（{_kind_label(adapter.get('gpu_kind'))}）"
        if adapter.get("driver_version"):
            gpu_value += f"，驱动 {adapter['driver_version']}"
        if adapter.get("driver_date"):
            gpu_value += f"（{adapter['driver_date']} 构建）"
        device_rows.append({"item": "显卡", "value": gpu_value})
    else:
        device_rows.append({"item": "显卡", "value": "未获取"})

    device_rows.append({
        "item": "显存",
        "value": (f"约 {_gib(vram_mb)}" if vram_mb else "容量待核对"),
    })
    device_rows.append({
        "item": "内存",
        "value": f"{ram:g}GB" if ram is not None else "未获取",
    })
    device_rows.append({"item": "系统", "value": _os_text(system)})

    if discovery.get("install_dir"):
        location = str(discovery.get("install_dir"))
        media = storage.get("media_type")
        free_gb = _num(storage.get("free_gb"))
        extra = []
        if media in ("SSD", "HDD"):
            extra.append(media)
        if free_gb is not None:
            extra.append(f"剩余 {free_gb:g}GB")
        device_rows.append({"item": "游戏位置", "value": location + ("（" + "，".join(extra) + "）" if extra else "")})
    else:
        device_rows.append({"item": "游戏位置", "value": "未自动定位到安装目录"})

    tiers = [t for t in (effective_tiers or tmap.get("tiers") or []) if isinstance(t, dict)]
    spec_rows = _spec_rows(report, tiers, budget)
    if report.get("mode") == "quality":
        spec_rows = [r for r in spec_rows if r["item"] not in ("预留空间", "独显模式")]
        device_rows = [r for r in device_rows if r["item"] != "游戏位置"]
    partial = [r["item"] for r in spec_rows if r["verdict"] == VERDICT_PARTIAL]
    unknown = [r["item"] for r in spec_rows if r["verdict"] == VERDICT_UNKNOWN]
    reference = [r["item"] for r in spec_rows if r["verdict"] == VERDICT_REFERENCE]
    gpu_ref = _d(budget.get("gpu_tier_match"))
    if gpu_ref.get("label"):
        basis = "官方列名" if gpu_ref.get("evidence_level") == "官方确认" else "按官方参考卡推算"
        verdict_text = f"显卡对照结果为{gpu_ref['label']}（{basis}）。"
    else:
        verdict_text = "暂不能按显卡确定官方配置档位。"
    if partial:
        verdict_level = "partial"
        verdict_text += f"对照中存在差异的项目有{'、'.join(partial)}。"
    elif unknown or not gpu_ref.get("key"):
        verdict_level = "insufficient"
    else:
        verdict_level = "ok"
    if unknown:
        verdict_text += f"{'、'.join(unknown)}缺少可比较的数据。"
    if reference:
        verdict_text += f"{'、'.join(reference)}仅列出参考信息。"
    verdict_text += ("实际帧率还取决于场景和设置。" if report.get("mode") == "quality" else "配置对照不能单独确定闪退原因。")

    summary_bits = []
    if cpu_name:
        summary_bits.append(cpu_name)
    if adapter.get("name"):
        gpu_bit = str(adapter["name"])
        if vram_mb:
            gpu_bit += f" {_gib(vram_mb)}"
        summary_bits.append(gpu_bit)
    if ram is not None:
        summary_bits.append(f"{ram:g}GB 内存")
    if system.get("os_caption"):
        summary_bits.append(_os_text(system))

    current_reading = budget.get("current_reading") if isinstance(budget.get("current_reading"), dict) else {}
    current_summary = str(current_reading.get("summary") or "本地设置读取详情见配置解析节")

    return {
        "available": bool(summary_bits),
        "summary_line": " / ".join(summary_bits) if summary_bits else "未获取到设备信息",
        "device_rows": device_rows,
        "spec_rows": spec_rows,
        "verdict_level": verdict_level,
        "verdict": verdict_text,
        "tier": {
            "official_tier": budget.get("official_tier"),
            "official_tier_label": budget.get("official_tier_label") or budget.get("recommended_tier_label"),
            "recommended": budget.get("recommended_tier"),
            "recommended_label": budget.get("recommended_tier_label"),
            "confirmation_label": budget.get("confirmation_label") or "参考对照",
            "current": budget.get("current_tier"),
            "current_label": current_summary,
            "current_reading": current_reading,
            "anchor": budget.get("recommended_anchor"),
            "reason": budget.get("reason"),
            "basis": budget.get("tier_basis"),
            "source": budget.get("tier_source") or ov.get("tier_source") or {},
            "adjustments": budget.get("suggested_downgrade") or [],
            "stability_candidates": budget.get("candidate_stability_options") or [],
            "tier_gaps": budget.get("tier_gaps") or [],
            "advisory": budget.get("recommended_advisory") or [],
            "expected_peak_mb": budget.get("expected_peak_mb"),
            "over_budget_ratio": budget.get("over_budget_ratio"),
            "status": budget.get("status"),
            "notes": budget.get("notes") or [],
            "evidence_level": budget.get("evidence_level"),
        },
        "optional_advice": budget.get("low_end_advice"),
        "tier_map_note": str(tmap.get("source_note") or ""),
        "note": "硬件档位根据显卡型号对照。处理器、内存和操作系统需分别核对。",
    }
