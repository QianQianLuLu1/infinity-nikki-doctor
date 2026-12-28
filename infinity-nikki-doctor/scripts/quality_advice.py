"""Independent, offline graphics advice. No crash scans, permission prompts or game edits."""

from __future__ import annotations

from datetime import datetime, timezone
import re

from scripts import SKILL_VERSION
from scripts.actions_approval import new_plan
from scripts.actions_plan import _item
from scripts.collect_cpu_info import build_cpu_info
from scripts.collect_gpu_driver import build_gpu_info
from scripts.collect_system_info import build_system_info
from scripts.collect_tier_map import load_tier_map
from scripts.parse_official_snapshot import build_official_verification
from scripts.parse_quality_budget import build_quality_budget, gpu_model, primary_gpu_adapter
from scripts.report_device_card import build_device_card
from scripts.report_i18n import normalize_lang
from scripts.report_redact import Redactor
from scripts.scene_guidance import SCENES
from scripts.validate import ValidationError

GOALS = {"visuals": ("画面优先", "Visual quality"), "smooth": ("流畅优先", "Smoothness"),
         "balanced": ("兼顾两者", "Balanced"), "stable": ("稳定性优先", "Stability")}
PROFILES = {
    "photo": ("拍照时保留光影层次，先减远景负载。用相同机位和景深对照裙摆边缘。",
              "Preserve lighting for photos. Trim distant detail first and compare the same shot and depth of field."),
    "wardrobe": ("换装时优先保留服装纹理，先减少背景反射。用同一套衣服对照刺绣细节。",
                 "Preserve garment textures and reduce background reflections. Compare embroidery on the same outfit."),
    "world": ("跑图时先减少反射与远景负载。沿同一路线对比转动镜头时的流畅度。",
              "Trim reflections and distant detail while exploring. Compare camera turns along the same route."),
    "home": ("家园建造时先减少物件阴影和特效。在同一处家具密集区对比摆放时的帧率。",
             "Reduce object shadows and effects. Compare frame rate while placing furniture in the same busy area."),
    "stable": ("为加载新资源留出余量。先限制贴图和特效，按相同时长观察是否仍卡顿或闪退。",
               "Leave room for streaming. Limit textures and effects and compare stutters or crashes over equal play times."),
}
LEVELS = (("低", "中", "高", "极致"), ("Low", "Medium", "High", "Ultra"))
LABELS = {"sg.TextureQuality": ("贴图质量", "Texture quality"),
          "sg.ShadowQuality": ("阴影质量", "Shadow quality"),
          "sg.ReflectionQuality": ("反射质量", "Reflection quality"),
          "sg.EffectsQuality": ("特效质量", "Effects quality"),
          "sg.ViewDistanceQuality": ("视距", "View distance")}


def _integer(value, low, high, name):
    if value is None:
        return None
    if not re.fullmatch(r"[0-9]{1,6}", str(value)) or not low <= int(value) <= high:
        raise ValidationError(f"{name}需为 {low}–{high} 之间的整数")
    return int(value)


def quality_preferences(goal, resolution=None, target_fps=None, vram_mb=None, scenario=None):
    goal = next((k for k, label in GOALS.items() if goal in (k, label[0])), None)
    if not goal:
        raise ValidationError("请选画面优先、流畅优先、兼顾两者或稳定性优先")
    if scenario is not None and (not isinstance(scenario, str) or scenario not in SCENES):
        raise ValidationError("请使用已知游戏场景，如 photo、wardrobe、world 或 home")
    size = None
    if resolution is not None:
        match = re.fullmatch(r"(\d{3,5})[xX×](\d{3,5})", str(resolution))
        if not match or not all(320 <= int(x) <= 16384 for x in match.groups()):
            raise ValidationError("分辨率请使用宽x高，例如 2560x1440")
        size = [int(x) for x in match.groups()]
    return {"quality_goal": goal, "resolution": size, "scenario": scenario or "unknown",
            "target_fps": _integer(target_fps, 15, 1000, "目标帧率"),
            "vram_mb": _integer(vram_mb, 128, 524288, "独立显存容量（MB）")}


def _settings(user):
    # Do not pass through arbitrary INI text or fields from a screenshot.
    values = (user or {}).get("values") or {}
    status = (user or {}).get("status")
    if status not in ("ok", "private_encoded", "skipped_link", "skipped_oversize", "read_error", "not_found"):
        status = "ok" if values else "not_found"
    kept = {}
    if status == "ok":
        for key, value in values.items():
            if key in LABELS and re.fullmatch("[0-3]", str(value)):
                kept[key] = str(value)
            elif key in ("ResolutionSizeX", "ResolutionSizeY") and re.fullmatch("[0-9]{3,5}", str(value)) and 320 <= int(value) <= 16384:
                kept[key] = str(value)
            elif key == "FrameRateLimit" and re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]+)?", str(value)) and 0 <= float(value) <= 1000:
                kept[key] = str(float(value))
    return {"status": status, "exists": status != "not_found", "values": kept}


def _suggest(data):
    """Conservative starting points. The equipment tier itself is never changed."""
    budget, pref = data["quality_budget"], data["input"]
    cpu, ram = data["cpu"], data["system"].get("total_ram_gb")
    vram = budget.get("vram_mb")
    goal = pref["quality_goal"]
    tier = budget.get("official_tier")
    width, height = pref["resolution"] or (0, 0)
    high_pixels = width * height > 2560 * 1440
    high_fps = (pref["target_fps"] or 0) > 60
    base = {"ultra": 3, "refined": 2, "balanced": 1}.get(tier, 1)
    limited_ram = ram is not None and ram < 15.5
    cpu_limited = cpu.get("cores") is not None and cpu["cores"] < 6 and high_fps
    texture = min(base, 1 if (vram and vram < 6144) or limited_ram else 2 if not vram or vram < 10240 else 3)
    if high_pixels and (not vram or vram < 8192):
        texture = min(texture, 1)
    scene = max(0, base - int(high_pixels) - int(high_fps))
    if goal == "visuals":
        scene = max(1, scene)
        shadows, reflections, effects = min(2, scene), min(2, scene), scene
    elif goal == "smooth":
        texture = min(texture, 2)
        shadows, reflections, effects = 0, 0, min(1, scene)
    else:
        texture = min(texture, 2)
        shadows, reflections, effects = min(1, scene), min(1, scene), min(2, scene)
    distance = max(0, min(scene, 2) - int(cpu_limited or limited_ram or goal == "smooth"))
    # Preserve the capacity limits above. Scene preferences never raise the official tier.
    profile = pref.get("scenario")
    if goal == "stable":
        texture, shadows, reflections, effects, distance = min(1, texture), 0, 0, min(1, effects), min(1, distance)
    elif profile == "photo":
        distance = max(0, distance - 1)
        if goal == "balanced" and not limited_ram and (vram or 0) >= 8192:
            shadows = min(2, scene)
    elif profile == "wardrobe":
        distance, reflections, effects = 0, 0, min(1, effects)
    elif profile == "world":
        shadows, reflections, distance = min(shadows, 1), 0, min(distance, 1)
    elif profile == "home":
        shadows, effects, distance = 0, min(effects, 1), min(distance, 1)
    return dict(zip(LABELS, (texture, shadows, reflections, effects, distance)))


def _describe(data, en):
    def t(zh, eng):
        return eng if en else zh
    budget, pref = data["quality_budget"], data["input"]
    settings = data["game_config"]["user_settings"]
    goal = pref["quality_goal"]
    gpu = primary_gpu_adapter(data).get("name")
    ram = data["system"].get("total_ram_gb")
    cpu = data["cpu"].get("name")
    vram = budget.get("vram_mb")
    size, fps = pref["resolution"], pref["target_fps"]
    label = GOALS[goal][int(en)]
    levels = LEVELS[int(en)]
    target = _suggest(data)
    current = budget.get("current_levels") or {}
    hardware = [gpu, f"{vram/1024:g} GB " + t("显存", "VRAM") if vram else "", cpu,
                f"{ram:g} GB " + t("内存", "RAM") if ram else ""]
    values = [f"{size[0]}×{size[1]}" if size else "", t(f"目标 {fps} FPS", f"Target {fps} FPS") if fps else ""]
    basis = [" · ".join(filter(None, hardware + values)) or t("尚未取得设备信息。", "No device information available.")]
    missing = [t(z, e) for v, z, e in ((gpu, "显卡型号", "GPU"), (vram, "独立显存", "dedicated VRAM"),
                (cpu, "处理器", "CPU"), (ram, "内存", "RAM"), (size, "分辨率", "resolution"), (fps, "目标帧率", "target FPS")) if not v]
    limits = [t("可以先试这组设置。实际帧率会随场景和设备状态变化。", "These are starting points. Frame rate depends on the scene and device state.")]
    if missing:
        limits.append(t("还缺少" + "、".join(missing) + "，补充后可以进一步调整。", "Share the missing details for a closer fit – " + ", ".join(missing) + "."))
    if budget.get("gpu_tier_match", {}).get("evidence_level") == "技术推断" and budget.get("official_tier_label"):
        basis.append(t("型号未在官方表中直接列出，以上档位按同系列显卡推算。", "The GPU is not directly listed. This tier is an estimate based on related models."))
    if settings["status"] == "private_encoded":
        limits.append(t("图像设置使用 _XYP_ 私有编码，当前选项请在游戏中查看。", "The settings use private _XYP_ encoding. Check current values in the game."))
    elif not current:
        limits.append(t("没有读到当前画质设置，请在游戏中核对原值。", "Current graphics settings were unavailable. Check them in game."))
    if budget["official_tier_label"]:
        tier = {"balanced": "Balanced", "refined": "Refined", "ultra": "Ultra"}.get(budget["official_tier"]) if en else budget["official_tier_label"]
        basis.append(t(f"这张显卡对应{tier}。各项画质可以按你的偏好单独调整。",
                       f"GPU reference tier – {tier}. Personalizing the settings leaves this tier unchanged."))
    if fps and fps > 60:
        basis.append(t("目标超过 60 FPS，先确认游戏和显示器支持对应帧率，再看复杂场景中的帧率波动。",
                       "For a target above 60 FPS, check game and display support, then compare frame pacing in busy scenes."))
    if size and size[0] * size[1] > 2560 * 1440:
        basis.append(t("分辨率较高，先保留原生分辨率，减少阴影和反射的开销。",
                       "At this resolution, start at native resolution and reduce the cost of shadows and reflections."))
    if (ram and ram < 15.5) or (vram and vram < 6144):
        basis.append(t("为加载场景留出内存和显存，贴图质量先从中或更低开始。", "Start at medium or lower textures to leave memory for scene loading."))
    if (data["cpu"].get("cores") or 99) < 6 and (fps or 0) > 60:
        basis.append(t("高帧率下，先缩短视距，观察人多时的帧率变化。", "Try a shorter view distance and watch frame rate in crowds."))
    limit = float(settings["values"].get("FrameRateLimit", 0))
    if fps and 0 < limit < fps:
        basis.append(t(f"当前帧率上限为 {limit:g} FPS，低于目标。先核对游戏内可选的帧率上限。",
                       f"The current {limit:g} FPS cap is below your target. Check available in-game caps first."))
    profile = "stable" if goal == "stable" else pref["scenario"]
    focus = PROFILES[profile][int(en)] if profile in PROFILES else {
             "visuals": t("保留服装贴图和场景细节。", "Preserve outfit textures and scene detail."),
             "smooth": t("调低阴影和反射，缩短视距。", "Reduce the cost of shadows, reflections and distant detail first."),
             "balanced": t("保留服装细节，适当降低阴影和反射。", "Keep outfit detail while reducing shadows and reflections.")}[goal]
    if pref["scenario"] != "unknown":
        label = SCENES[pref["scenario"]][int(en)] + " · " + label
    suggestion = (", " if en else "，").join(
        f"{LABELS[k][1]} {levels[v]}" if en else f"{LABELS[k][0]}选{levels[v]}" for k, v in target.items()
    )
    direction = t("先在「设置 → 图像」里记下原值。", "Note the original values in Settings → Graphics. Try these starting points.")
    steps = []
    for k, v in target.items():
        now = current.get(k)
        text = LABELS[k][int(en)] + "  "
        if now == v:
            text += t(f"保持{levels[v]}", f"Keep {levels[v]}")
        elif now is not None:
            text += f"{levels[now]} → {levels[v]}"
        else:
            text += levels[v]
        steps.append(text)
    steps.append(t("光线追踪先选关闭。没有这个选项时跳过。", "Start with ray tracing off. Skip options unavailable in your version."))
    if fps:
        steps.append(t(f"帧率上限优先选 {fps} FPS。若没有这一档，选游戏支持且不高于目标的最接近值。",
                       f"Choose the {fps} FPS cap if available, or the closest supported cap below it."))
    manual = [_item("quality_settings", t("设置画质和帧率", "Set graphics quality and frame rate"), focus,
                    steps, t("画面细节、功耗和帧率可能变化。", "Visual detail, power use and frame rate may change."),
                    t("在常玩的场景对比画面和帧率。若仍不流畅，先将阴影或特效中可调的一项降低一档。", "Compare detail and frame rate in a familiar scene. If needed, lower shadows or effects one step at a time."),
                    t("按记录逐项改回原值。", "Restore the values you recorded."),
                    manual_reason=t("请在游戏内调整，AI 不会改动配置文件。", "Use the game menu. AI will not edit configuration files."))]
    analysis = {"status": "quality", "cause": f"{label} · {focus}", "basis": basis, "limitations": limits,
                "direction": direction + (" " if en else "") + suggestion + t("。", "."), "rule_ids": []}
    return {"analysis": analysis, "quality_advice": {"goal": goal, "scenario": pref["scenario"],
            "settings": target, "ray_tracing": False},
            "repair_plan": new_plan([], manual, data["lang"], [pref, data["generated_at_utc"]], purpose="quality")}


def quality_delivery(goal, *, resolution=None, target_fps=None, vram_mb=None, hardware=None, scenario=None,
                     settings=None, lang="zh-CN", official_snapshot=None):
    """Build a report from a reduced CIM dictionary or equivalent player-provided facts."""
    pref = quality_preferences(goal, resolution, target_fps, vram_mb, scenario)
    lang = normalize_lang(lang)
    hardware = hardware or {}
    gpu = build_gpu_info({"gpus": hardware.get("gpus")})
    system = build_system_info(hardware)
    cpu = build_cpu_info(hardware)
    user = _settings(settings)
    values = user["values"]
    if not pref["resolution"] and all(k in values for k in ("ResolutionSizeX", "ResolutionSizeY")):
        pref.update(resolution=[int(values[k]) for k in ("ResolutionSizeX", "ResolutionSizeY")], resolution_source="settings")
    if not pref["vram_mb"]:
        model = primary_gpu_adapter({"gpu": gpu}).get("name") or ""
        pref["vram_mb"] = gpu_model(model)[1]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    tier_map = load_tier_map()
    data = {"schema_version": "quality.v1", "mode": "quality", "skill_version": SKILL_VERSION, "generated_at_utc": now,
            "lang": lang, "input": pref, "redaction": {"applied": True},
            "cpu": cpu, "system": {k: system[k] for k in ("total_ram_gb", "os_caption", "os_build")},
            "gpu": {"adapters": [{k: a.get(k) for k in ("name", "vendor", "gpu_kind")} for a in gpu["adapters"]]},
            "game_config": {"user_settings": user},
            "official_verification": build_official_verification(official_snapshot, tier_map, generated_at=now)}
    data["quality_budget"] = build_quality_budget(data, tier_map)
    data["device_card"] = build_device_card(data, data["quality_budget"], tier_map)
    data.update(_describe(data, lang == "en"))
    return Redactor().redact_data(data)
