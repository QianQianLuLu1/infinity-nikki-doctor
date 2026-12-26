"""Read-only overlay / monitoring background matching (pure functions).

M3 addition: besides exact process names, rules now also match overlay-UI **window title
keywords** taken from `Get-Process.MainWindowTitle` (already collected through the single
PowerShell gateway). This surfaces an overlay that runs under an unexpected executable name.

Privacy: titles are compared in memory and dropped immediately; no title text ever reaches
the report, only per-rule counters and the match method. Class-name matching via `ctypes`
was deliberately NOT implemented: the project's static red-line audit forbids `ctypes`
anywhere (it is the same surface used for injection), so we stay on the PowerShell path.

Does NOT flag generic background containers (e.g. nvcontainer) or anti-cheat processes.
Never terminates processes and never collects command lines.
"""

from __future__ import annotations

from typing import Any

from scripts.collect_win_cim import as_list

_PROTECTED_NAME_HINTS = ("easyanticheat", "battleye", "beservice", "xigncode", "anticheat")

_OVERLAY_RULES: list[dict[str, Any]] = [
    {
        "key": "rtss",
        "names": ("rtss", "rtsshooksloader", "rtsshooksloader64"),
        "title_keywords": ("RivaTuner Statistics Server", "RivaTuner OSD"),
        "category": "硬件监控叠加层（RTSS）",
        "weight_tier": "high",
        "evidence_level": "社区高频",
        "advice": "完全退出 RivaTuner Statistics Server (RTSS) 后重启游戏对照测试（UE 官方 Issue UE-148289 曾记录其与 GPU Crashed 关联）",
    },
    {
        "key": "afterburner",
        "names": ("msiafterburner",),
        "title_keywords": ("MSI Afterburner",),
        "category": "显卡超频/监控软件（MSI Afterburner）",
        "weight_tier": "high",
        "evidence_level": "社区高频",
        "advice": "完全退出 MSI Afterburner 及其监控挂钩后重试（其内置 RTSS 挂钩易与 UE5 渲染冲突）",
    },
    {
        "key": "nvidia_overlay",
        "names": ("nvidia share",),
        "title_keywords": ("NVIDIA Share",),
        "category": "NVIDIA 游戏内覆盖（ShadowPlay）",
        "weight_tier": "medium",
        "evidence_level": "社区高频",
        "advice": "在 NVIDIA App / GeForce Experience 设置中关闭“游戏内覆盖”后重试",
    },
    {
        "key": "nvidia_app",
        "names": ("nvidia app",),
        "title_keywords": ("NVIDIA App",),
        "category": "NVIDIA App（含覆盖层与录制）",
        "weight_tier": "medium",
        "evidence_level": "技术推断",
        "advice": "在 NVIDIA App → 设置 → 功能中关闭“覆盖层/游戏内录制”后对照测试；NVIDIA App 由旧 GeForce Experience 升级而来，覆盖层机制同源",
    },
    {
        "key": "geforce_experience",
        "names": ("nvidia geforce experience",),
        "title_keywords": ("GeForce Experience",),
        "category": "GeForce Experience（含覆盖层）",
        "weight_tier": "medium",
        "evidence_level": "社区高频",
        "advice": "在 GeForce Experience 设置中关闭“游戏内覆盖”后对照测试",
    },
    {
        "key": "discord",
        "names": ("discord", "discordptb", "discordcanary", "discorddevelopment"),
        "title_keywords": ("Discord Overlay",),
        "category": "通讯软件覆盖层（Discord）",
        "weight_tier": "medium",
        "evidence_level": "社区高频",
        "advice": "在 Discord 设置 → 游戏覆盖层中关闭“游戏内覆盖”，或退出 Discord 后对照测试",
    },
    {
        "key": "gamebar",
        "names": ("gamebar", "gamebarpresencewriter", "gamebarftserver"),
        "title_keywords": ("Xbox Game Bar",),
        "category": "Windows 游戏栏（Xbox Game Bar）",
        "weight_tier": "low",
        "evidence_level": "社区高频",
        "advice": "临时在 Windows 设置 → 游戏 → 游戏栏中关闭 Game Bar（或其录制功能）后对照测试",
    },
    {
        "key": "obs",
        "names": ("obs64", "obs32"),
        "title_keywords": ("OBS Studio",),
        "category": "录屏/直播软件（OBS）",
        "weight_tier": "medium",
        "evidence_level": "社区高频",
        "advice": "退出 OBS 或停用其游戏捕获来源后再启动游戏做对照测试",
    },
    {
        "key": "overwolf",
        "names": ("overwolf", "overwolflauncher"),
        "title_keywords": ("Overwolf",),
        "category": "第三方游戏覆盖平台（Overwolf）",
        "weight_tier": "medium",
        "evidence_level": "社区高频",
        "advice": "退出 Overwolf 平台及其游戏内插件后对照测试",
    },
    {
        "key": "recorders",
        "names": ("bandicam", "fraps", "fraps64", "action", "dxtory"),
        "title_keywords": ("Bandicam", "Fraps"),
        "category": "第三方录屏工具",
        "weight_tier": "medium",
        "evidence_level": "社区高频",
        "advice": "退出第三方录屏/帧率显示工具后重试",
    },
]

# Only exact executable names or a known program window are clues. Never infer
# that an overlay, recorder, proxy or accelerator is enabled from process presence.
for _key, _names, _titles, _category, _feature in (
    ("gamepp", ("gamepp", "gameppui", "gamepp64"), ("游戏加加", "GamePP"), "游戏加加", "overlay"),
    ("heybox", ("heybox", "heyboxapp", "heyboxclient"), ("小黑盒", "HeyBox"), "小黑盒", "overlay"),
    ("steam_overlay", ("gameoverlayui",), (), "Steam 游戏内界面", "overlay"),
    ("amd_recording", ("radeonsoftware", "amdrsserv"), ("AMD Software: Adrenalin",), "AMD 软件", "recording"),
    ("accelerator", ("uu", "uubooster", "leigod", "qiyou", "heyboxaccelerator"),
     ("UU加速器", "雷神加速器", "奇游加速器", "小黑盒加速器"), "游戏加速器", "network"),
    ("proxy", ("clash-verge", "clash for windows", "v2rayn"), (), "代理软件", "network"),
):
    _OVERLAY_RULES.append({
        "key": _key, "names": _names, "title_keywords": _titles, "category": _category,
        "feature": _feature, "weight_tier": "low", "evidence_level": "技术推断",
        "advice": ("仅在下载或登录异常时，确认该软件当时是否正在改变游戏连接。" if _feature == "network" else
                   "先确认出错时是否开启了录制或悬浮窗，再单独测试这项功能。"),
    })
for _rule in _OVERLAY_RULES:
    _rule.setdefault("feature", "recording" if _rule["key"] in ("obs", "gamebar", "recorders", "nvidia_overlay") else "overlay")
    if _rule["feature"] != "network":
        _rule["advice"] = "先确认当时是否启用了录制或悬浮窗。若已开启，只暂停一项功能观察效果。"

# Exposed so size/coverage tests and docs can enumerate the table without duplicating it.
OVERLAY_RULES: list[dict[str, Any]] = _OVERLAY_RULES


def _is_protected_name(name: str) -> bool:
    low = (name or "").lower()
    return any(hint in low for hint in _PROTECTED_NAME_HINTS)


def match_overlay_processes(raw_data: dict | None) -> dict[str, Any]:
    """Match process names and overlay window titles against the whitelist.

    `raw_data["processes"]` rows are expected to carry `ProcessName`, `Id` and optionally
    `MainWindowTitle`. Titles are only used locally for matching and are never returned.
    """
    raw = raw_data or {}
    processes = as_list(raw.get("processes"))

    counts: dict[str, int] = {}
    matched_names: dict[str, set[str]] = {}
    title_hits: dict[str, int] = {}
    matched_by: dict[str, list[str]] = {}
    titled_rows = 0

    for proc in processes:
        raw_name = str(proc.get("ProcessName") or "").strip()
        pname = raw_name.lower()
        if pname.endswith(".exe"):
            pname = pname[:-4]
        title = str(proc.get("MainWindowTitle") or "").strip()
        if title:
            titled_rows += 1
        if _is_protected_name(raw_name):
            continue
        title_low = title.lower()

        for rule in _OVERLAY_RULES:
            key = rule["key"]
            hit_methods: list[str] = []
            if pname and pname in rule["names"]:
                counts[key] = counts.get(key, 0) + 1
                matched_names.setdefault(key, set()).add(raw_name)
                hit_methods.append("process_name")
            if rule["key"] == "heybox" and "小黑盒加速器" in title_low:
                continue
            if title_low and any(str(kw).lower() in title_low for kw in rule.get("title_keywords", ())):
                title_hits[key] = title_hits.get(key, 0) + 1
                hit_methods.append("window_title")
            if hit_methods:
                bucket = matched_by.setdefault(key, [])
                for method in hit_methods:
                    if method not in bucket:
                        bucket.append(method)

    rule_index = {str(r["key"]): r for r in _OVERLAY_RULES}
    items = []
    for key in sorted(set(counts) | set(title_hits)):
        rule = rule_index.get(key)
        if rule is None:
            continue
        items.append({
            "key": key,
            "category": rule["category"],
            "feature": rule["feature"],
            "state": "running" if counts.get(key) else "window_only",
            "process_names": sorted(matched_names.get(key, set())),
            "instance_count": counts.get(key, 0),
            "window_hit_count": title_hits.get(key, 0),
            "matched_by": matched_by.get(key, []),
            "weight_tier": rule["weight_tier"],
            "evidence_level": rule["evidence_level"],
            "advice": rule["advice"],
        })

    # High tier first, then medium, then low; hit volume breaks ties (deterministic).
    tier_order = {"high": 0, "medium": 1, "low": 2}
    items.sort(
        key=lambda x: (
            tier_order.get(x["weight_tier"], 3),
            -(x["instance_count"] + x["window_hit_count"]),
            x["key"],
        )
    )

    scan_status = "ok" if titled_rows else ("partial" if processes else "unavailable")
    note = (
        "按进程名白名单 + 覆盖层窗口标题关键字匹配已知覆盖层/监控前端；"
        f"窗口标题仅在内存内比对（带标题进程 {titled_rows} 个），绝不写入报告；"
        "进程或窗口存在不代表已挂钩游戏，请按建议手动退出后对照测试（Skill 从不结束进程、不注入、不枚举窗口句柄）"
    )

    return {
        "scanned_process_count": len(processes),
        "matched_rule_count": len(items),
        "total_matched_instances": sum(i["instance_count"] for i in items),
        "items": items,
        "window_scan": {
            "status": scan_status,
            "scanned_window_count": titled_rows,
            "matched_window_count": sum(title_hits.values()),
            "note": "窗口级检测基于 Get-Process 的 MainWindowTitle 关键字匹配（只读），不枚举窗口句柄、不读取窗口类名。",
        },
        "note": note,
    }