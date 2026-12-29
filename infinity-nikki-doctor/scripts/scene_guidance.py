"""A scene is context, independent of the outcome. Never retain the player's place names."""

import re

# Specific interactions beat generic stages when both appear. An explicit --scenario wins.
_SCENES = {
    "wardrobe": ("换装与染色", "Wardrobe and dyes", r"换装|衣柜|换衣|换裙|试穿|染色|点染|wardrobe|dress.up",
                 "区分打开衣柜、载入某套服装和确认染色，核对当时的贴图与显存读数。",
                 "Distinguish opening the wardrobe, loading an outfit and applying a dye. Check textures and VRAM at that time."),
    "photo": ("拍照", "Photo mode", r"拍照|摄影|相机|拍摄|photo mode",
              "区分进入相机、开启景深和按下快门，核对光追与特效设置。", "Note whether it happened on entry, with depth of field or at the shutter. Check ray tracing and effects."),
    "teleport": ("传送", "Teleport", r"传送|傳送|切图|切换地图|teleport",
                 "区分开始传送、读条和落地，核对目的地资源下载、读盘与着色器编译记录。",
                 "Distinguish departure, loading and arrival. Check area downloads, disk activity and shader compilation."),
    "home": ("家园", "Home", r"家园|家具|建造模式|housing|home build",
             "区分进入家园和摆放家具，比较空旷区域与物件密集区域的负载。", "Distinguish entry from placing furniture. Compare sparse and furnished areas."),
    "cutscene": ("剧情与过场", "Cutscene", r"剧情|过场|cutscene",
                 "记下是否总在同一段剧情切换时发生，核对该版本公告和资源读取记录。", "Check the story transition, version notes and resource reads."),
    "event": ("限时活动", "Event", r"限时活动|活动地图|活动界面|活动关卡|活动副本|限时挑战|活动中|进活动|time.limited event",
              "核对活动阶段、具体交互、开放时间和当前版本公告。", "Check the event phase, interaction, availability and release notes."),
    "dungeon": ("副本与关卡", "Dungeon", r"副本|关卡|秘境|dungeon",
                "区分进入副本和触发特定机关，核对该区域资源与版本。", "Check dungeon entry versus a specific interaction, area resources and version."),
    "map": ("特定地图", "Specific map", r"特定地图|特定场景|某个地图|同一张?地图|同一位置|固定地点|特定区域|specific map",
            "核对是否只在同一位置出现，以及对应区域的资源下载进度。", "Check whether only one location is affected and whether its area resources finished downloading."),
    "world": ("大世界探索", "World exploration", r"大世界|跑图|地图探索|野外|open world",
              "对照移动与静止、刚进入与长时间游玩时的视距、资源加载和内存变化。", "Compare movement with standing still and early with later play. Check view distance, streaming and RAM."),
    "exit": ("退出游戏", "Exit", r"退游戏|退出游戏|关游戏|关闭游戏|on exit",
             "核对退出前是否已保存、退出后才弹出的错误及录制状态。", "Check saves, errors after closing the game and recording status."),
    "login": ("登录", "Sign-in", r"登录|登陆|sign.in|log.in",
              "区分账号登录和进入世界，保留登录错误码并隐去账号。", "Distinguish sign-in from entering the world. Keep the error code without the account."),
    "launcher": ("启动器与启动", "Launch", r"启动器|启动时|启动就|点开始|打开游戏|launcher|on launch",
                 "核对启动器提示、运行库与驱动兼容性，区分黑屏和直接退出。", "Check launcher messages, runtimes and driver compatibility. Distinguish a black screen from an exit."),
    "loading": ("加载", "Loading", r"进图|读条|加载|loading",
                "核对停留的界面、进度变化和已等待时长。", "Check the loading screen, progress and time spent waiting."),
}
SCENES = {"unknown": ("场景未说明", "Scene unknown"), **{k: v[:2] for k, v in _SCENES.items()}}

# Only canonical interaction IDs leave the input layer. An interaction describes
# what the player did, not a diagnosis. Multiple required details must co-occur.
INTERACTIONS = {
    "recommend": ("wardrobe", (r"推荐搭配|推薦搭配|recommended outfit",)),
    "whimstar": ("world", (r"奇想星|whimstar", r"拾取|拿到|获得|获取|收集|collect|pick(?:ed)? up")),
    "blackout": ("dungeon", (r"停电大抢救|停電大搶救|power outage rescue",)),
    "camera_model": ("photo", (r"定格瞬[间間]|大喵相[机機]|momo camera|snapshot",
                               r"模型|显示异常|顯示異常|model|visual glitch")),
    "ride_catch": ("world", (r"金鬃逐[晓曉]|独角誓约|獨角誓約", r"捕[虫蟲]|bug catch")),
    "furniture_save": ("home", (r"家[园園]|家具|傢俱|furniture", r"染色|dy(?:e|ing)", r"保存|存档|sav(?:e|ing)")),
    "customize": ("wardrobe", (r"[定订訂][制製]工坊|customization workshop",)),
    "bird_gift": ("event", (r"[赠贈][礼禮]候[鸟鳥]", r"互[动動]|交互|收集|距[离離]")),
}

_NEGATION = r"(?:并非|並非|不是|没(?:有)?(?:在|用|点|开|使用)?|未(?:使用|点击|进入)|不在|\bnot |\bwithout )[^，。！？,.;\n]{0,6}"


def denied_interactions(hint):
    """Keep an explicit denial distinct from an unanswered trigger question."""
    return [key for key, (_, rules) in INTERACTIONS.items()
            if re.search(_NEGATION + "(?:" + rules[0] + ")", hint or "", re.I)]


def interaction_codes(hint):
    text = corrected_hint(hint)
    return [key for key, (_, rules) in INTERACTIONS.items()
            if all(re.search(pattern, text, re.I) for pattern in rules)
            and not any(re.search(_NEGATION + "(?:" + rule + ")", text, re.I) for rule in rules)]

# Discard only the retracted part of an explicit correction, preserving any
# preceding context. Safety checks always inspect the original player message.
_CORRECTION = re.compile(r"(?:并非|不是|没(?:有)?在|不在)[^，,。！？!?；;]{1,36}?"
                         r"(?:[，,]\s*(?:而|其实)?是|而是)(?=\s*[^，,。！？!?；;\s])")
_UNAFFECTED = re.compile(r"(?:里|中|时|的时候)?(?:很顺畅|很流畅|没问题|不卡(?:顿)?|不掉帧)(?=[，,。；;]|$)")


def corrected_hint(hint):
    return _CORRECTION.sub("", hint or "")


def infer_scene(hint):
    text = corrected_hint(hint)
    interactions = interaction_codes(text)
    if len(interactions) == 1 and not re.search(r"传送|傳送|teleport", text, re.I):
        return INTERACTIONS[interactions[0]][0]
    for code, row in _SCENES.items():
        if any(not _UNAFFECTED.match(text, match.end()) for match in re.finditer(row[2], text, re.I)):
            return code
    if re.search(r"花愿镇|花願鎮|祈愿树林|祈願樹林|西西亚|西西亞|伊赞之土|心愿原野|Florawish|Wishfield|Itzaland|Cicia", text, re.I):
        return "map"
    return "unknown"


def scene_check(code, en=False):
    row = _SCENES.get(code)
    return f"{row[int(en)]} · {row[3 + int(en)]}" if row else ""


def performance_pattern(hint, answers):
    reported = (answers or {}).get("performance_pattern")
    if reported in ("first", "later", "spikes", "steady"):
        return reported
    hint = corrected_hint(hint)
    for name, pattern in (
            ("first", "首次|第一次|初次|first (entry|load)"),
            ("later", "越玩|久了|分钟后|小时后|over time"),
            ("spikes", "偶尔|间歇|一下|突然|每隔|波动|骤降|不稳|尖峰|stutter|spike"),
            ("steady", "持续|一直|很低|低帧|低于|low fps")):
        if re.search(pattern, hint or "", re.I):
            return name
    return "unspecified"


def pattern_check(pattern, en=False):
    return {
        "first": ("对照首次进入和第二次进入的加载时间，查看已有的资源下载或着色器编译记录。",
                  "Compare first and later loads with existing download or shader compilation records."),
        "later": ("对照刚进入和变卡时的内存、显存、温度及频率变化。", "Compare memory, VRAM, temperature and clocks early and late in the session."),
        "steady": ("核对目标帧率、游戏帧率上限与显示器刷新率。", "Check the FPS target, in-game cap and display refresh rate."),
        "spikes": ("记下卡顿间隔，对照逐帧记录和同一时段的资源占用。", "Compare stutter intervals against frame times and resource use at the same time."),
    }.get(pattern, ("区分持续低帧率与偶发停顿，记下时间、分辨率和目标帧率。",
                    "Distinguish low FPS from intermittent pauses. Note time, resolution and FPS target."))[int(en)]
