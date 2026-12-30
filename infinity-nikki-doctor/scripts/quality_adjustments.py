"""Explain the eight menu choices in a safe order. No predicted FPS or game edits."""

from scripts.quality_advice import LABELS, LEVELS

TEXTURE, SHADOW, REFLECTION, EFFECTS, DISTANCE = LABELS
RT, CAP, SIZE = "ray_tracing", "FrameRateLimit", "resolution"
OPTIONS = {**LABELS, RT: ("光线追踪", "Ray tracing"), CAP: ("帧率上限", "Frame cap"),
           SIZE: ("分辨率", "Resolution")}
TRADEOFFS = {
    TEXTURE: ("贴图决定刺绣和布料的清晰度。显存紧张时先降一档，同一套衣服看近景。",
              "Textures retain fabric and embroidery detail. If VRAM is tight, try one step lower on the same outfit."),
    SHADOW: ("阴影让人物和家具更有立体感。调低可减轻渲染负担，留意脚边阴影。",
             "Shadows give figures and furniture depth. Lowering them can ease rendering work. Check contact shadows."),
    REFLECTION: ("水面和亮面材质会随反射档位变化。调低可减少复杂场景的渲染开销。",
                 "Reflections affect water and glossy materials. A lower level can reduce rendering work in busy scenes."),
    EFFECTS: ("特效影响服装光效和技能粒子。降低后观察动作时的流畅度和细节。",
              "Effects change dress glows and ability particles. Compare motion and detail after lowering this setting."),
    DISTANCE: ("缩短视距可以减少远处物件的绘制。沿同一路线查看远景出现的距离。",
               "A shorter view distance reduces distant objects. Follow the same route to check when scenery appears."),
    RT: ("光追会改变光照与反射，也会增加显卡负担。先关闭对照，游戏没有该选项时跳过。",
         "Ray tracing changes light and reflections at extra GPU cost. Start with it off. Skip it if unavailable."),
    CAP: ("较低的上限可减少功耗和发热，也会限制流畅度。选择游戏支持且不超过目标的最近档。",
          "A lower cap can reduce heat and power but limits smoothness. Choose the closest supported cap at or below target."),
    SIZE: ("分辨率越高，边缘越清晰，渲染像素越多。优先保留原生分辨率，再考虑调低。",
           "Higher resolution sharpens edges but renders more pixels. Keep native resolution first, lower it only if needed."),
}
PRIORITIES = {
    "photo": (DISTANCE, EFFECTS, REFLECTION, SHADOW, TEXTURE),
    "wardrobe": (REFLECTION, DISTANCE, EFFECTS, SHADOW, TEXTURE),
    "world": (REFLECTION, DISTANCE, SHADOW, EFFECTS, TEXTURE),
    "home": (SHADOW, EFFECTS, DISTANCE, REFLECTION, TEXTURE),
    "stable": (TEXTURE, EFFECTS, SHADOW, REFLECTION, DISTANCE),
    "visuals": (DISTANCE, REFLECTION, SHADOW, EFFECTS, TEXTURE),
    "smooth": (SHADOW, REFLECTION, EFFECTS, DISTANCE, TEXTURE),
    "balanced": (SHADOW, REFLECTION, EFFECTS, DISTANCE, TEXTURE),
}


def adjustments(report, targets, en):
    pref = report["input"]
    vals = report["game_config"]["user_settings"]["values"]
    fps, size = pref["target_fps"], pref["resolution"]
    current = {k: LEVELS[en][int(vals[k])] for k in LABELS if k in vals}
    cap = float(vals.get(CAP, 0))
    if CAP in vals:
        current[CAP] = f"{cap:g} FPS" if cap else ("Check in game (0)" if en else "游戏内核对（0）")
    if "ResolutionSizeX" in vals and "ResolutionSizeY" in vals:
        current[SIZE] = f"{vals['ResolutionSizeX']}×{vals['ResolutionSizeY']}"
    target = {k: LEVELS[en][v] for k, v in targets.items()}
    target[RT] = "Off" if en else "关闭"
    keep = "Keep current" if en else "保持原值"
    target[CAP] = f"{fps} FPS" if fps else keep
    target[SIZE] = f"{size[0]}×{size[1]}" if size else keep
    goal = pref["quality_goal"]
    order = list(PRIORITIES["stable"] if goal == "stable" else PRIORITIES.get(pref["scenario"], PRIORITIES[goal]))
    vram = report["quality_budget"].get("vram_mb")
    if vram and vram < 6144 and ("sg.TextureQuality" not in vals or int(vals[TEXTURE]) > targets[TEXTURE]):
        order.remove(TEXTURE)
        order.insert(0, TEXTURE)
    order += [RT, SIZE]
    order.insert(0 if fps and 0 < cap < fps else len(order), CAP)
    # Keep unchanged settings last and prioritize confirmed reductions over increases.
    def rank(key):
        if target[key] == keep or target[key] == current.get(key):
            return 3
        if key in LABELS and key in vals:
            return 0 if int(vals[key]) > targets[key] else 2
        return 0 if key == CAP and fps and 0 < cap < fps else 1

    result = []
    for key in sorted(order, key=rank):
        before = current.get(key)
        restore = (("Restore " if en else "改回") + before if before else
                   ("Note and restore the original value" if en else "记下原值，按原值恢复"))
        result.append(dict(key=key, label=OPTIONS[key][en], current=before, target=target[key],
                           reason=TRADEOFFS[key][en], restore=restore, keep=rank(key) == 3))
    return result
