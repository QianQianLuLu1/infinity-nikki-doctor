"""Official-baseline quality-tier mapping and VRAM budget comparison (pure functions).

Two concepts are strictly separated here:
1. **Official baseline tier (`official_tier` / `official_tier_label`)** — derived from the
   machine's GPU matched against the official configuration tiers (平衡 / 精致 / 极致),
   using official-listed reference GPUs plus explicitly labelled model-reference rules.
   For example, RTX 5070 sits above the official 极致配置 reference GPU (RTX 3060), so the
   official baseline tier is **极致档**. It is never silently rewritten by missing local
   ini values, missing VRAM budget lines, or VRAM pressure.
2. **Candidate stability adjustments (`candidate_stability_options` / `suggested_downgrade`)**
   — optional A/B trial ideas grounded in *measured* evidence (e.g. Local Used / Budget > 1).
   They are labelled as 待验证 / 技术推断 and are left for the executing AI Agent to adopt,
   adapt, reject or supplement.

No I/O, no subprocess, no globals mutated: `tier_map` is injected by the caller.
"""

from __future__ import annotations

import re
from typing import Any

from scripts.parse_official_snapshot import TIER_ORDER, builtin_tier_source, os_min_from_text

STATUS_OK = "ok"
STATUS_INSUFFICIENT = "insufficient"

_EVIDENCE_LEVEL = "技术推断"
_FALLBACK_TIER_LABELS = {"balanced": "平衡档", "refined": "精致档", "ultra": "极致档"}


def _to_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError, OverflowError):
        return None


def _tier_by_key(tmap: dict, key: str | None) -> dict[str, Any] | None:
    if not key:
        return None
    for tier in tmap.get("tiers") or []:
        if isinstance(tier, dict) and tier.get("key") == key:
            return tier
    return None


def _level_label(tmap: dict, level: int | None) -> str:
    if level is None:
        return "未读取"
    labels = tmap.get("level_labels") or {}
    return str(labels.get(str(level), f"档位 {level}"))


def _official_label_for_key(key: str | None, tmap: dict, effective_tiers: list[dict] | None = None) -> str | None:
    if not key:
        return None
    for src in (effective_tiers or [], tmap.get("tiers") or []):
        for t in src:
            if isinstance(t, dict) and t.get("key") == key and t.get("label"):
                return str(t["label"])
    return _FALLBACK_TIER_LABELS.get(key)


def _official_config_name_for_key(key: str | None, effective_tiers: list[dict] | None = None) -> str:
    for t in effective_tiers or []:
        if isinstance(t, dict) and t.get("key") == key and t.get("official_config_name"):
            return str(t["official_config_name"])
    return {"balanced": "平衡配置", "refined": "精致配置", "ultra": "极致配置"}.get(key or "", "")


def gpu_model(raw: str) -> tuple[str, int | None]:
    """Strip vendor decorations while retaining Ti, Super, XT, Laptop and capacity."""
    text = re.sub(r"\((?:R|TM)\)|[®™]", " ", raw.upper())
    memory = re.search(r"(?<!\d)(\d{1,3})\s*G(?:I?B)?\b", text)
    if memory:
        text = text[:memory.start()] + text[memory.end():]
    text = re.sub(r"\b(?:NVIDIA|GEFORCE|AMD|RADEON|INTEL|GRAPHICS|GPU)\b", "", text)
    return re.sub(r"[\s()_-]", "", text), int(memory[1]) * 1024 if memory else None


def _reference_models(tiers: list[dict]) -> dict[tuple[str, str, int | None], str]:
    result = {}
    for row in tiers:
        if not isinstance(row, dict) or row.get("key") not in TIER_ORDER:
            continue
        for model in re.split(r"[/、,，;；]|\s+or\s+|或", str(row.get("gpu") or ""), flags=re.I):
            name, mb = gpu_model(model)
            if name:
                result[row["key"], name, mb] = model.strip()
    return result


def resolve_gpu_reference_tier(
    gpu_name: str | None,
    tmap: dict,
    effective_tiers: list[dict] | None = None,
    vram_mb: int | None = None,
) -> dict[str, Any]:
    """Match active listed models first. Inference rules are tied to the bundled GPU table."""
    result = {"key": None, "label": None, "matched_rule": None, "basis": "", "evidence_level": _EVIDENCE_LEVEL}
    name = str(gpu_name or "").strip()
    if not name:
        return result
    tiers = effective_tiers if effective_tiers is not None else tmap.get("tiers") or []
    table = _reference_models(tiers)
    model, stated_mb = gpu_model(name)
    capacities = [mb for mb in (stated_mb, vram_mb) if mb]
    matches = []
    for (key, listed, minimum_mb), label in table.items():
        if model != listed:
            continue
        if minimum_mb and (not capacities or min(capacities) < minimum_mb * 0.95):
            detail = f"本机记录的显存约 {min(capacities)/1024:g}GB，低于参考容量" if capacities else "缺少本机显存容量"
            result["basis"] = f"公告列名 {label}，{detail}，请核对具体版本"
            continue
        matches.append((key, label))
    if len(matches) == 1:
        key, label = matches[0]
        return {
            "key": key, "label": _official_label_for_key(key, tmap, tiers),
            "matched_rule": label, "evidence_level": "官方资料",
            "basis": f"显卡型号与官方{_official_config_name_for_key(key, tiers)}参考显卡 {label} 一致",
        }
    if matches:
        return dict(result, basis="显卡同时对应多个配置项，需核对具体版本和显存")
    if result["basis"]:
        return result
    if table.keys() != _reference_models(tmap.get("tiers") or []).keys():
        return dict(result, basis="公告参考型号已变更，无法沿用内置的型号推算规则")
    if any(token in model for token in ("LAPTOP", "MOBILE", "MAXQ", "笔记本")):
        return dict(result, basis="公告未列出该移动版型号，请核对移动版显存与功耗范围")
    for rule in (tmap.get("gpu_reference") or {}).get("reference_rules") or []:
        if not isinstance(rule, dict) or not rule.get("pattern") or rule.get("tier") not in TIER_ORDER:
            continue
        try:
            if not re.search(str(rule["pattern"]), name, flags=re.IGNORECASE):
                continue
        except re.error:
            continue
        basis = str(rule.get("basis") or "按同系列参考型号推算")
        if rule.get("comparison_only"):
            return dict(result, matched_rule=basis, basis=basis)
        key = rule["tier"]
        return dict(result, key=key, label=_official_label_for_key(key, tmap, tiers), matched_rule=basis, basis=basis)
    return result


def compare_requirements(system: dict, tier: dict) -> dict[str, bool | None]:
    """Compare only readable numbers for this tier, allowing RAM reserved by the OS."""
    ram = system.get("total_ram_gb")
    minimum = tier.get("ram_gb")
    ram_ok = None
    if type(ram) in (int, float) and ram > 0 and type(minimum) is int and minimum > 0:
        ram_ok = ram >= minimum * 0.95
    os_ok = None
    caption = str(system.get("os_caption") or "")
    actual = _to_int(system.get("os_build"))
    target = tier.get("os_min") or os_min_from_text(str(tier.get("os") or ""))
    required = _to_int(target.get("build")) if isinstance(target, dict) else None
    if actual and actual > 0 and required and os_min_from_text(caption)["family"]:
        os_ok = actual >= required
    return {"ram_gb": ram_ok, "os": os_ok}


def tier_from_settings(
    values: dict[str, Any] | None,
    tmap: dict,
) -> tuple[str | None, dict[str, int], float | None]:
    """Infer the closest reference tier from allowlisted `sg.*` values (>=3 keys required)."""
    levels: dict[str, int] = {}
    for entry in tmap.get("scale_keys") or []:
        if not isinstance(entry, dict):
            continue
        key = entry.get("key")
        if not key:
            continue
        value = _to_int((values or {}).get(key))
        if value is not None:
            levels[key] = value
    if len(levels) < 3:
        return None, levels, None

    best_key: str | None = None
    best_dist: float | None = None
    for tier in tmap.get("tiers") or []:
        if not isinstance(tier, dict):
            continue
        settings = tier.get("settings") or {}
        dist = sum(abs(levels[k] - int(settings.get(k, 0) or 0)) for k in levels) / len(levels)
        if best_dist is None or dist < best_dist:
            best_key, best_dist = tier.get("key"), dist
    return best_key, levels, (round(best_dist, 2) if best_dist is not None else None)


def tier_by_vram(vram_mb: int | None, tmap: dict) -> str | None:
    """Highest reference tier whose mechanism-estimated VRAM ceiling fits dedicated VRAM."""
    if vram_mb is None:
        return None
    chosen: str | None = None
    for tier in tmap.get("tiers") or []:
        if not isinstance(tier, dict):
            continue
        ceiling = tier.get("vram_ceiling_mb")
        if isinstance(ceiling, (int, float)) and vram_mb >= ceiling:
            chosen = tier.get("key")
    return chosen


def _resolve_vram(report: dict) -> tuple[int | None, str | None]:
    if report.get("mode") == "quality":
        capacity = (report.get("input") or {}).get("vram_mb")
        if type(capacity) is int and 128 <= capacity <= 524288:
            return capacity, "player"
    ce = report.get("crash_evidence") if isinstance(report.get("crash_evidence"), dict) else {}
    adapter = ce.get("adapter_runtime_info") if isinstance(ce.get("adapter_runtime_info"), dict) else {}
    vram = _to_int((adapter or {}).get("dedicated_vram_mb"))
    if vram and vram > 0:
        return vram, "ue_log_LogD3D12RHI"
    return None, None


def _crashes_support_hardware_boundary(report: dict) -> int:
    ce = report.get("crash_evidence") if isinstance(report.get("crash_evidence"), dict) else {}
    count = 0
    for sig in ce.get("signatures") or []:
        if not isinstance(sig, dict):
            continue
        category = str(sig.get("category") or "")
        if category in ("gpu_crash", "resource_exhaustion"):
            try:
                count += int(sig.get("count") or 1)
            except (TypeError, ValueError):
                count += 1
    return count


def primary_gpu_adapter(report: dict) -> dict[str, Any]:
    gpu = report.get("gpu") if isinstance(report.get("gpu"), dict) else {}
    adapters = [a for a in (gpu.get("adapters") or []) if isinstance(a, dict)]
    for kind in ("discrete", "integrated", "basic_display", "unknown", "virtual_remote"):
        for a in adapters:
            if a.get("gpu_kind") == kind:
                return a
    return adapters[0] if adapters else {}


def _build_current_reading(
    values: dict[str, Any],
    levels: dict[str, int],
    current_key: str | None,
    user_settings: dict[str, Any],
    tmap: dict,
) -> dict[str, Any]:
    labels = {
        e.get("key"): str(e.get("label") or e.get("key"))
        for e in (tmap.get("scale_keys") or [])
        if isinstance(e, dict)
    }
    check_steps = ["打开游戏「设置 → 图像」，核对当前预设和各项画质设置。"]
    if len(levels) >= 3:
        detail = "、".join(f"{labels.get(k, k)} {_level_label(tmap, v)}" for k, v in list(levels.items())[:10])
        distinct = set(levels.values())
        summary = (f"已读取 {len(levels)} 项画质设置，均为{_level_label(tmap, next(iter(distinct)))}。"
                   if len(distinct) == 1 else f"已读取 {len(levels)} 项画质设置，各项等级不同。")
        return {"available": True, "summary": summary, "detail": detail, "preset_hint": current_key, "check_steps": []}

    status = str(user_settings.get("status") or "")
    diag = user_settings.get("diagnostics") or {}
    if diag.get("format") == "xyp_private_encoded" or status == "private_encoded":
        summary = "GameUserSettings.ini 使用 _XYP_ 私有编码，无法直接读取画质设置。"
        detail = "请在游戏内查看当前选项。显卡型号仍可与官方配置表对照。"
    elif not user_settings.get("exists") and not levels or status == "not_found":
        summary = "未找到画质设置文件 GameUserSettings.ini。"
        detail = "首次保存画质设置前，游戏可能还没有生成这个文件。"
    elif status in ("skipped_oversize", "skipped_link", "read_error"):
        summary = "未读取 GameUserSettings.ini。"
        detail = {"skipped_oversize": "文件过大。", "skipped_link": "为避免误读其他文件，已跳过链接。",
                  "read_error": "读取文件时出错。"}[status]
    else:
        summary = f"只读到 {len(levels)} 项画质设置，无法据此判断预设。"
        detail = "、".join(f"{labels.get(k, k)} {_level_label(tmap, v)}" for k, v in levels.items())

    return {
        "available": False,
        "summary": summary,
        "detail": detail,
        "preset_hint": None,
        "check_steps": check_steps,
    }


def graphics_trial(rt, over_budget, toggle, texture_level=None):
    """Select a single reversible change. Never mix it with a hardware-tier decision."""
    if toggle == "fixed":
        return None
    if rt and toggle != "still":
        return "ray_tracing"
    if over_budget and texture_level not in (0, "0"):
        return "texture"
    return None


def build_quality_budget(report: dict | None, tier_map: dict | None = None) -> dict[str, Any]:
    """Build official-baseline tier + measured VRAM budget comparison block."""
    report = report if isinstance(report, dict) else {}
    tmap = tier_map if isinstance(tier_map, dict) else {}

    ov = report.get("official_verification") if isinstance(report.get("official_verification"), dict) else {}
    effective_tiers = ov.get("effective_tiers") if isinstance(ov.get("effective_tiers"), list) and ov.get("effective_tiers") else (tmap.get("tiers") or [])
    tier_source = ov.get("tier_source") if isinstance(ov.get("tier_source"), dict) else builtin_tier_source(tmap)

    vram_mb, vram_source = _resolve_vram(report)
    ce = report.get("crash_evidence") if isinstance(report.get("crash_evidence"), dict) else {}
    budget = ce.get("memory_budget") if isinstance(ce.get("memory_budget"), dict) else {}
    peak_used_mb = _to_int(budget.get("local_used_mb"))
    budget_mb = _to_int(budget.get("local_budget_mb"))

    game_config = report.get("game_config") if isinstance(report.get("game_config"), dict) else {}
    user_settings = game_config.get("user_settings") if isinstance(game_config.get("user_settings"), dict) else {}
    values = user_settings.get("values") if isinstance(user_settings.get("values"), dict) else {}

    current_key, levels, cur_dist = tier_from_settings(values, tmap)
    current_tier = _tier_by_key(tmap, current_key)
    vram_key = tier_by_vram(vram_mb, tmap)
    current_reading = _build_current_reading(values, levels, current_key, user_settings, tmap)

    over_ratio: float | None = None
    budget_basis = "insufficient"
    if peak_used_mb is not None and peak_used_mb >= 0 and budget_mb and budget_mb > 0:
        ratio = peak_used_mb / budget_mb
        # Do not round a real overrun down to an apparently normal 1.0.
        over_ratio = ratio if 1 < ratio <= 1.005 else round(ratio, 2)
        budget_basis = "local_budget"

    adapter = primary_gpu_adapter(report)
    gpu_name = str(adapter.get("name") or "")
    physical = adapter.get("gpu_kind") == "discrete"
    runtime = ce.get("adapter_runtime_info")
    logged_gpu = str(runtime.get("name") or "") if isinstance(runtime, dict) else ""
    notes: list[str] = []
    if logged_gpu and gpu_name and gpu_model(logged_gpu)[0] != gpu_model(gpu_name)[0]:
        notes.append(f"日志记录的显卡为 {logged_gpu}，与本机选取的 {gpu_name} 不同。历史显存信息仅作原始证据，不用于本机档位或稳定性建议。")
        vram_mb, vram_source, vram_key = None, None, None
        over_ratio, budget_basis = None, "insufficient"
    gpu_ref = resolve_gpu_reference_tier(gpu_name if physical else None, tmap, effective_tiers, vram_mb)

    source_bits = []
    if tier_source.get("title"):
        source_bits.append(str(tier_source["title"]))
    if tier_source.get("published_at"):
        source_bits.append(str(tier_source["published_at"]))
    if tier_source.get("applicable_version"):
        source_bits.append(f"适用 {tier_source['applicable_version']}")

    tier_gaps: list[str] = []
    official_key: str | None = None
    if gpu_ref.get("key"):
        official_key = gpu_ref["key"]
        tier_basis = "official_gpu_match"
        matched = next(t for t in effective_tiers if isinstance(t, dict) and t.get("key") == official_key)
        official_label = gpu_ref["label"]
        reason = (
            f"对照官方配置表，{gpu_name} 对应{official_label}。"
            f"{gpu_ref['basis']}【{gpu_ref['evidence_level']}】。"
            f"参考资料　{' / '.join(source_bits)}（{tier_source.get('url') or ''}）。"
        )
        system = report.get("system") if isinstance(report.get("system"), dict) else {}
        checks = compare_requirements(system, matched)
        if checks["ram_gb"] is False:
            tier_gaps.append(f"本机内存约 {system['total_ram_gb']:g}GB，{official_label}参考值为 {matched['ram_gb']}GB")
        if checks["os"] is False:
            tier_gaps.append(f"本机 {system['os_caption']} Build {system['os_build']} 低于{official_label}系统参考 {matched['os']}")
    elif gpu_ref["basis"]:
        tier_basis = "unresolved"
        official_label = None
        reason = f"{gpu_name}：{gpu_ref['basis']}。暂不指定官方配置档位。"
    elif current_key and report.get("mode") != "quality":
        official_key = current_key
        tier_basis = "settings_reference"
        official_label = _official_label_for_key(official_key, tmap, effective_tiers)
        reason = (
            f"显卡型号未匹配到官方配置表。根据当前画质设置估计，最接近 {official_label}"
            "，请在游戏中核对实际预设。"
        )
    elif vram_key and report.get("mode") != "quality":
        official_key = vram_key
        tier_basis = "vram_reference"
        official_label = _official_label_for_key(official_key, tmap, effective_tiers)
        reason = (
            f"显卡型号未匹配参考表。游戏日志显示专用显存约 {vram_mb} MB，据此估计接近 {official_label}"
            "【技术推断】，需结合实机游戏内设置复核。"
        )
    else:
        tier_basis = "unresolved"
        official_label = None
        detail = f"已识别 {gpu_name}，未匹配到参考型号" if physical and gpu_name else "未获取可对照的独立显卡型号"
        reason = f"{detail}。请核对显卡完整型号、显存和官方三档配置表（{tier_source.get('url') or ''}）。"

    # Candidate stability adjustments ONLY from measured evidence — never rewrite official_key.
    downgrades: list[dict[str, Any]] = []
    candidate_options: list[dict[str, Any]] = []
    expected_peak_mb: int | None = None
    answers = (report.get("triage") or {}).get("answers") or {}
    rt_toggle = answers.get("rt_toggle")
    if over_ratio is not None and over_ratio > 1.0:
        have = levels.get("sg.TextureQuality")
        trial = graphics_trial(False, True, rt_toggle, have)
        if trial == "texture":
            if have in (1, 2, 3):
                downgrades = [{"key": "sg.TextureQuality", "label": "贴图质量",
                               "from": _level_label(tmap, have), "to": _level_label(tmap, have - 1)}]
            detail = "若这条读数对应本次故障，请记下原值，只将贴图质量降低一档。已是最低档时跳过。"
        elif rt_toggle == "fixed":
            detail = "你反馈关闭光追后好转，先保持当前设置。"
        else:
            detail = "贴图质量已是最低档，请核对产生这条读数的时间和场景。"
        candidate_options.append({
            "kind": trial or "review", "title": "核对显存用量",
            "detail": f"显存用量为 {peak_used_mb} MB，当时可用的预算为 {budget_mb} MB。{detail}",
            "verify": "如有同一场景的新记录，可比较显存用量和预算。",
            "rollback": "如果调整过贴图质量，可在「设置 → 图像」改回原值。" if trial else "没有新改动。",
            "status": "待验证假设", "evidence_level": _EVIDENCE_LEVEL,
        })

    status = STATUS_OK if official_key is not None else STATUS_INSUFFICIENT
    if report.get("mode") != "quality" and vram_mb is None and not notes:
        notes.append("未读到 UE 日志中的专用显存字段。如公告对同型号有容量要求，请另行核对显存版本。")
    if report.get("mode") != "quality" and over_ratio is None:
        notes.append("缺少同一时刻的显存用量或预算，无法判断是否超额。")
    if tier_basis != "official_gpu_match":
        notes.append("当前画质设置不能用来确定设备的官方档位。")
    notes.extend(tier_gaps)
    notes.append("显卡参考型号来自官方《机型配置说明》。具体画质设置属于技术建议。")

    low_end_advice: str | None = None
    crash_hits = _crashes_support_hardware_boundary(report)
    if (
        vram_mb is not None
        and vram_mb < 6144
        and over_ratio is not None
        and over_ratio > 1.0
        and crash_hits >= 2
    ):
        low_end_advice = (
            "如后续希望在该画质档下获得更稳定的体验，可考虑在更换设备或加装显卡时参考官方推荐配置；"
            "这不是当前问题的前提，先完成上面的设置调整再看"
        )

    target_tier_for_meta = _tier_by_key(tmap, official_key) or {}
    target = next((t for t in effective_tiers if isinstance(t, dict) and t.get("key") == official_key), {})
    anchor = (f"官方{_official_config_name_for_key(official_key, effective_tiers)}参考：{target['gpu']}"
              if target else "官方三档参考门槛（待显卡型号确认）")
    confirmation_label = "参考对照（需结合现场复核）"
    if tier_basis == "official_gpu_match":
        confirmation_label = "官方列名型号" if gpu_ref["evidence_level"] == "官方资料" else "按官方参考卡推算"

    return {
        "status": status,
        "evidence_level": gpu_ref["evidence_level"],
        "vram_mb": vram_mb,
        "vram_source": vram_source,
        "peak_used_mb": peak_used_mb,
        "budget_mb": budget_mb,
        "over_budget_ratio": over_ratio,
        "budget_basis": budget_basis,
        "current_tier": current_key,
        "current_tier_label": (current_tier or {}).get("label") if current_key else None,
        "current_levels": levels,
        "current_tier_distance": cur_dist,
        "current_reading": current_reading,
        "official_tier": official_key,
        "official_tier_label": official_label,
        "recommended_tier": official_key,
        "recommended_tier_label": official_label,
        "confirmation_label": confirmation_label,
        "tier_basis": tier_basis,
        "gpu_tier_match": gpu_ref,
        "tier_gaps": tier_gaps,
        "recommended_anchor": anchor,
        "recommended_advisory": [],
        "recommended_settings": dict(target_tier_for_meta.get("settings") or {}),
        "suggested_downgrade": downgrades,
        "candidate_stability_options": candidate_options,
        "expected_peak_mb": expected_peak_mb,
        "tier_source": tier_source,
        "reason": reason,
        "low_end_advice": low_end_advice,
        "notes": notes,
    }
