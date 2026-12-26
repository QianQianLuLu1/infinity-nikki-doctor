"""M1+M2 pure-function Blame Ranker (M0 static rules + M2 crash-evidence correlation).

Inputs are already-collected read-only snapshot fields. This module performs
no file, registry, process, network, or subprocess I/O and never mutates inputs.

Evidence levels strictly follow the feasibility report's three-level taxonomy:
- 官方确认: official help pages, official patch notes, Epic official docs
- 社区高频: repeated community reports (non-official causality)
- 技术推断: mechanism-based inference from UE5 / Windows behavior
"""

from __future__ import annotations

from typing import Any

from scripts.parse_signature_rules import CATEGORY_LABELS, CATEGORY_ORDER

EVIDENCE_OFFICIAL = "官方确认"
EVIDENCE_COMMUNITY = "社区高频"
EVIDENCE_INFERENCE = "技术推断"

# Verified official URLs mirrored from assets/official_links.json (for self-contained action text).
_URL_DXGI = "https://learn.microsoft.com/en-us/windows/win32/direct3ddxgi/dxgi-error"
_URL_COM_DXGI = "https://learn.microsoft.com/zh-cn/windows/win32/com/com-error-codes-10"
_URL_MS_ERREF = "https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-erref/596a1078-e883-4972-9bbc-49e60bebca55"
_URL_VC_REDIST = "https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170"
_URL_EPIC_GPU = "https://dev.epicgames.com/documentation/zh-cn/unreal-engine/crash-reporting-in-unreal-engine"
_URL_EPIC_GPU_GUIDE = "https://dev.epicgames.com/documentation/unreal-engine/dealing-with-a-gpu-crash-when-using-unreal-engine"
_URL_STEAM_VERIFY = "https://help.steampowered.com/zh-cn/faqs/view/0C48-FCBD-DA71-93EB"
_URL_HELP = "https://infinitynikki.nuanpaper.com/proj/help2.html"
_URL_PATCH_1_0 = "https://infinitynikki.nuanpaper.com/news/109"

CONFIDENCE_LABELS = {"high": "高", "medium": "中", "low": "低"}
TIER_LABELS = {
    "immediate": "低风险手动对照参考",
    "needs_confirmation": "需确认（缓存/资源校验类，不自动执行）",
    "official": "需官方处理（驱动官网/启动器/客服指引）",
}

STALE_DRIVER_DAYS = 730  # ~24 months; inference threshold only, never tied to a specific version number


def _make_item(
    rule_id: str,
    title: str,
    score: int,
    confidence: str,
    evidence_level: str,
    evidence: list[str],
    advice_tier: str,
    actions: list[str],
    is_fallback: bool = False,
    primary_category: str = "environment",
) -> dict[str, Any]:
    return {
        "rule_id": rule_id,
        "title": title,
        "score": max(0, min(100, int(score))),
        "confidence": confidence,
        "confidence_label": CONFIDENCE_LABELS.get(confidence, confidence),
        "evidence_level": evidence_level,
        "evidence_level_tag": f"【{evidence_level}】",
        "evidence": list(evidence),
        "advice_tier": advice_tier,
        "advice_tier_label": TIER_LABELS.get(advice_tier, advice_tier),
        "actions": list(actions),
        "is_fallback_assumption": bool(is_fallback),
        "primary_category": primary_category,
    }


def _collect_candidates(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []

    storage = snapshot.get("storage") or {}
    pa = storage.get("path_analysis") or {}

    # 1. Disk free space below official 60 GB recommendation.
    if storage.get("meets_60gb_recommendation") is False:
        free_gb = storage.get("free_gb")
        score = 90 if (free_gb is not None and free_gb < 20) else 78
        free_txt = f"{free_gb:.2f} GB" if free_gb is not None else "未知"
        drive_txt = storage.get("drive") or "游戏所在盘"
        candidates.append(_make_item(
            "disk_low_space",
            "游戏所在磁盘可用空间不足（低于官方建议 60 GB）",
            score,
            "high",
            EVIDENCE_OFFICIAL,
            [f"检测到 {drive_txt} 当前可用空间约 {free_txt}，官方帮助页建议 PC 端预留 60 GB 以上"],
            "immediate",
            ["清理游戏所在盘的临时文件或无关大文件，将可用空间释放至 60 GB 以上（建议留出更新解压余量）"],
        ))

    # 2. Non-ASCII characters in install path.
    if pa.get("is_ascii") is False:
        non_ascii_count = pa.get("non_ascii_count") or 0
        cjk_count = pa.get("cjk_char_count") or 0
        candidates.append(_make_item(
            "path_non_ascii",
            "游戏安装路径包含非英文字符（非 ASCII 路径）",
            72,
            "medium",
            EVIDENCE_OFFICIAL,
            [f"安装路径中包含 {non_ascii_count} 个非 ASCII 字符（其中中文字符 {cjk_count} 个）；官方安装指引要求尽可能避免非英文字符或特殊字符"],
            "immediate",
            ["建议通过官方启动器将游戏迁移/重新安装到纯英文路径（例如 D:\\Games\\InfinityNikki）；本工具不自动移动游戏目录"],
        ))

    # 3. GPU type & Windows GPU preference.
    gpu = snapshot.get("gpu") or {}
    if gpu.get("has_basic_display_only"):
        candidates.append(_make_item(
            "gpu_basic_display_only",
            "仅检测到 Microsoft 基本显示适配器（显卡驱动未正常加载）",
            85,
            "high",
            EVIDENCE_OFFICIAL,
            ["显卡列表中物理适配器全部为 Microsoft Basic Display Adapter，说明显卡厂商正式驱动未正常安装或生效"],
            "official",
            ["先在本机设备管理器核实显卡型号与设备状态。仅凭基本显示适配器无法选择厂商驱动。"],
        ))
    elif gpu.get("only_integrated"):
        candidates.append(_make_item(
            "gpu_only_integrated_detected",
            "未在显卡列表中识别到独立显卡（可能仅用核显或处于远程/虚拟显示环境）",
            62,
            "medium",
            EVIDENCE_OFFICIAL,
            ["只读显卡枚举中未发现独立显卡，仅检测到集成显卡；官方帮助页要求确认切换到独立显卡模式运行"],
            "immediate",
            ["若当前使用远程控制/串流软件查看，虚拟显卡可能干扰识别，请在物理机本地确认独显工作状态", "在 Windows 设置 → 系统 → 屏幕 → 图形 或显卡控制面板中，为游戏主程序指定‘高性能’独立显卡"],
        ))
    elif gpu.get("has_discrete_gpu"):
        prefs = gpu.get("user_gpu_preference") or {}
        if prefs.get("explicit_high_performance_found") is False:
            candidates.append(_make_item(
                "gpu_preference_not_explicit",
                "独立显卡未在 Windows 按应用图形偏好中显式设为‘高性能’（弱信号）",
                35,
                "low",
                EVIDENCE_OFFICIAL,
                ["系统存在独立显卡，但 UserGpuPreferences 中未记录本作的 GpuPreference=2（显卡控制面板内的设置不在此项覆盖范围，笔记本双显卡混合模式下亦可能正常）"],
                "immediate",
                ["如果怀疑游戏跑在核显上导致异常，可在 Windows 设置 → 系统 → 屏幕 → 图形 中手动将游戏 exe 设为‘高性能’后对照测试"],
            ))

    # 4. Driver version missing or very old driver date (no specific version prejudice).
    adapters = [a for a in (gpu.get("adapters") or []) if a.get("gpu_kind") != "virtual_remote"]
    missing_drv = [a for a in adapters if not a.get("driver_version") and a.get("gpu_kind") != "basic_display"]
    if missing_drv:
        names = "、".join(a.get("name") or "未知显卡" for a in missing_drv[:3])
        candidates.append(_make_item(
            "driver_version_missing",
            "部分物理显卡未能读取驱动版本号",
            68,
            "medium",
            EVIDENCE_OFFICIAL,
            [f"以下物理显卡驱动版本字段为空：{names}"],
            "official",
            ["在设备管理器核对对应显卡的驱动版本。未读到版本号不能说明未安装。"],
        ))
    else:
        stale = [
            a for a in adapters
            if a.get("driver_age_days") is not None and a.get("driver_age_days") > STALE_DRIVER_DAYS
        ]
        if stale:
            desc = "、".join(
                f"{a.get('name')}（驱动日期 {a.get('driver_date')}，约 {a.get('driver_age_days')} 天前）"
                for a in stale[:3]
            )
            candidates.append(_make_item(
                "driver_very_old",
                "显卡驱动日期较旧（超过约 24 个月，需官网核对而非盲目追新）",
                45,
                "low",
                EVIDENCE_INFERENCE,
                [f"检测到驱动日期距今超过 {STALE_DRIVER_DAYS} 天：{desc}"],
                "official",
                ["核对显卡型号和对应厂商的版本说明。驱动日期本身不足以判断是否应更换。"],
            ))

    # 5. Compare with the lowest effective RAM requirement, allowing for reserved memory.
    system = snapshot.get("system") or {}
    total_ram = system.get("total_ram_gb")
    tiers = (snapshot.get("official_verification") or {}).get("effective_tiers") or []
    minimum = min((t["ram_gb"] for t in tiers if isinstance(t.get("ram_gb"), (int, float))), default=16)
    if total_ram is not None and total_ram < minimum - 0.5:
        candidates.append(_make_item(
            "ram_below_spec",
            f"物理内存低于官方 {minimum} GB 配置门槛",
            68,
            "medium",
            EVIDENCE_OFFICIAL,
            [f"当前物理内存约 {total_ram:.1f} GB，生效配置表中最低要求为 {minimum} GB"],
            "immediate",
            ["保存工作后关闭一个暂时不用的高内存程序，保持画质不变并复测相同场景"],
        ))

    # 6. Pagefile disabled or unusually small (inference based on UE5 VRAM paging).
    pf = system.get("pagefile") or {}
    policy = pf.get("policy")
    if policy == "disabled":
        candidates.append(_make_item(
            "pagefile_disabled",
            "Windows 页面文件（虚拟内存）被关闭",
            66,
            "medium",
            EVIDENCE_INFERENCE,
            ["检测到系统未启用自动管理且不存在分页文件使用记录；UE5 在 Windows 下显存超额会进行共享内存换页，关闭分页文件容易放大内存/显存压力导致异常退出"],
            "immediate",
            ["建议由你手动在系统设置中恢复分页文件：此电脑 → 属性 → 高级系统设置 → 性能‘设置’ → 高级 → 虚拟内存，勾选‘自动管理所有驱动器的分页文件大小’（本工具不代改注册表或系统策略）"],
        ))
    elif policy == "manual":
        max_mb = pf.get("configured_max_total_mb")
        if max_mb is not None and 0 < max_mb < 4096:
            candidates.append(_make_item(
                "pagefile_small_manual",
                "手动设置的页面文件上限偏小（低于 4096 MB）",
                42,
                "low",
                EVIDENCE_INFERENCE,
                [f"当前分页文件为手动配置，配置上限约 {max_mb} MB；在 16GB 内存设备上进行大世界资源加载时可能余量不足"],
                "immediate",
                ["如需调整，请由你在 Windows 虚拟内存设置中改为‘自动管理’或适当调高上限（本工具不代写系统设置）"],
            ))

    # 7. Overlay / monitoring processes (grouped to avoid duplicate items).
    proc_items = (snapshot.get("processes") or {}).get("items") or []
    proc_items = [i for i in proc_items if i.get("feature") != "network" and i.get("state") != "window_only"]
    high_items = [i for i in proc_items if i.get("weight_tier") == "high"]
    other_items = [i for i in proc_items if i.get("weight_tier") != "high"]

    if high_items:
        names = "、".join(i["category"] for i in high_items)
        evidence = [
            f"检测到正在运行的硬件监控/超频叠加进程：{names}（共 {sum(i['instance_count'] for i in high_items)} 个匹配实例）",
            "除玩家社区高频反馈外，UE 官方 Issue UE-148289 亦记录 MSI Afterburner / RivaTuner 运行时可能出现 GPU Crashed / D3D Device Removed",
        ]
        actions = []
        for i in high_items:
            actions.append(i["advice"])
        candidates.append(_make_item(
            "overlay_monitor_rtss",
            "检查时有硬件监测程序正在运行",
            56,
            "medium",
            EVIDENCE_COMMUNITY,
            evidence,
            "immediate",
            actions,
        ))

    if other_items:
        names = "、".join(i["category"] for i in other_items)
        score = 40 if len(other_items) >= 2 else 34
        candidates.append(_make_item(
            "overlay_background_apps",
            "检查时有支持录屏或悬浮窗的程序正在运行",
            score,
            "low",
            EVIDENCE_COMMUNITY,
            [f"检查时发现 {names}，当时是否使用相关功能还需核实。"],
            "immediate",
            [i["advice"] for i in other_items[:3]],
        ))

    # 8. HDD install media (official recommends SSD).
    media = storage.get("media_type")
    if media == "HDD":
        candidates.append(_make_item(
            "hdd_install_media",
            "游戏安装在机械硬盘（HDD）上（官方推荐 SSD）",
            36,
            "low",
            EVIDENCE_OFFICIAL,
            ["分区介质映射显示游戏所在盘为 HDD；官方安装指引推荐使用固态硬盘（SSD）"],
            "immediate",
            ["如条件允许，建议将游戏迁移至 SSD，以降低大世界流式加载卡顿与资源加载超时概率"],
        ))

    # 9. Shader / PSO cache hypothesis (general cache context, never claims size = corruption).
    caches = snapshot.get("shader_caches") or []
    non_empty_caches = [c for c in caches if c.get("exists") and (c.get("file_count") or 0) > 0]
    if non_empty_caches:
        total_gb = sum(float(c.get("total_gb") or 0.0) for c in non_empty_caches)
        score = 38 if total_gb >= 15.0 else 30
        candidates.append(_make_item(
            "shader_cache_hypothesis",
            "着色器 / 管线缓存匹配类问题（基于缓存存在性的低置信度假设）",
            score,
            "low",
            EVIDENCE_COMMUNITY,
            [
                f"本次只读扫描发现 {len(non_empty_caches)} 个通用着色器缓存目录非空，合计约 {total_gb:.2f} GB（体积大小本身不代表缓存已损坏）",
                "社区高频反馈版本更新或驱动更新后，着色器/PSO 缓存不匹配可能引起卡加载百分比或场景切换闪退；是否相关需结合 M2 崩溃签名或清理对照测试判断",
            ],
            "needs_confirmation",
            [
                "缓存存在或体积大不能证明异常。先核对闪退时间和着色器编译记录，不据此要求清缓存。",
            ],
            primary_category="cache_corruption",
        ))

    return candidates


_FALLBACK_POOL = [
    {
        "rule_id": "fallback_raytracing",
        "title": "光线追踪与画面设置",
        "score": 15,
        "confidence": "low",
        "evidence_level": EVIDENCE_OFFICIAL,
        "evidence": [
            "官方 1.0 版本说明曾确认并修复部分 PC 开启【光线追踪】后闪退的问题；这条历史记录不能用来认定当前问题"
        ],
        "advice_tier": "immediate",
        "actions": ["先提供闪退前的场景和当时的画面设置，尚无依据要求更改设置"],
    },
    {
        "rule_id": "fallback_shader_pso",
        "title": "更新后着色器缓存可能需要重新生成",
        "score": 14,
        "confidence": "low",
        "evidence_level": EVIDENCE_COMMUNITY,
        "evidence": [
            "有玩家在更新后遇到过类似问题。这次还没有发现能说明缓存出错的记录。"
        ],
        "advice_tier": "needs_confirmation",
        "actions": ["记录闪退是否发生在加载或编译阶段，不修改 PSOVersion.ini"],
    },
    {
        "rule_id": "fallback_version_or_init",
        "title": "特定关卡/交互已知异常或登录初始化类问题",
        "score": 12,
        "confidence": "low",
        "evidence_level": EVIDENCE_OFFICIAL,
        "evidence": [
            "官方公告曾提到特定关卡、获取奇想星时的闪退和登录初始化失败。请核对游戏版本和出错时的操作。"
        ],
        "advice_tier": "official",
        "actions": [
            "回顾闪退是否固定在特定关卡、传送、获取道具或登录初始化阶段，并查阅官方最新公告是否已列为已知问题",
        ],
    },
    {
        "rule_id": "fallback_gpu_timeout_general",
        "title": "UE5 显存换页或 GPU 瞬时超时（通用机制假设）",
        "score": 10,
        "confidence": "low",
        "evidence_level": EVIDENCE_INFERENCE,
        "evidence": [
            "Epic 官方 GPU 崩溃文档指出显存虚拟化超额换页、单帧渲染耗时过长或其他应用抢占 GPU 均可能触发超时。需要出错时的记录才能进一步判断"
        ],
        "advice_tier": "immediate",
        "actions": ["记录出错的准确时间与屏幕提示，以便核对对应的图形事件"],
    },
]


_SCENE_HINT_TAGS = frozenset({"raytracing", "specific_level", "scene_transition"})
_SCENE_TITLE_WORDS = ("星海", "无忧岛", "无题之地", "停电大抢救", "奇想星", "光线追踪", "关卡", "区域材质")


def _is_scene_or_raytracing_issue(match: dict[str, Any]) -> bool:
    """True only for official items that describe a scene/raytracing-level issue.

    Kept narrow on purpose: `blame_ranker` attaches raytracing-specific actions to this
    dimension, so a generic version fix ("PC 登录黑屏已在 1.6 修复") must not qualify,
    otherwise unrelated users would be told to toggle ray tracing.
    """
    if not isinstance(match, dict):
        return False
    tags = {str(t) for t in (match.get("matched_tag_hints") or [])}
    if tags & _SCENE_HINT_TAGS:
        return True
    issue_id = str(match.get("issue_id") or "")
    if "scene" in issue_id or "level" in issue_id or "raytracing" in issue_id:
        return True
    title = str(match.get("title") or "")
    return any(word in title for word in _SCENE_TITLE_WORDS)


def _sig_stats(ce: dict[str, Any], rule_ids: tuple[str, ...] | set[str]) -> dict[str, Any]:
    """Aggregate matching signature clusters in `crash_evidence["signatures"]`."""
    matched = [
        s for s in (ce.get("signatures") or [])
        if isinstance(s, dict) and s.get("rule_id") in rule_ids
    ]
    total_count = sum(int(s.get("total_count") or 0) for s in matched)
    src_types: set[str] = set()
    excerpts: list[str] = []
    last_seen: list[str] = []
    for s in matched:
        for st in s.get("source_types") or []:
            src_types.add(str(st))
        if s.get("last_seen_utc"):
            last_seen.append(str(s["last_seen_utc"]))
        for ex in s.get("excerpts") or []:
            exs = str(ex)
            if exs and exs not in excerpts and len(excerpts) < 2:
                excerpts.append(exs[:240])
    corroborated = (len(src_types) >= 2) or (total_count >= 3)
    return {
        "matched": matched,
        "total_count": total_count,
        "source_types": sorted(src_types),
        "corroborated": corroborated,
        "excerpts": excerpts,
        "last_seen_utc": max(last_seen) if last_seen else None,
    }


def _hint_tags(ce: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    for item in ce.get("symptom_hints_matched") or []:
        if isinstance(item, dict) and item.get("tag"):
            out.add(str(item["tag"]))
        elif isinstance(item, str):
            out.add(item)
    return out


def _overlay_note_and_prefix(snapshot: dict[str, Any]) -> tuple[str | None, str | None]:
    proc_items = (snapshot.get("processes") or {}).get("items") or []
    proc_items = [i for i in proc_items if i.get("feature") != "network" and i.get("state") != "window_only"]
    high = [i.get("category") for i in proc_items if i.get("weight_tier") == "high" and i.get("category")]
    other = [i.get("category") for i in proc_items if i.get("category")]
    if high:
        txt = "、".join(str(x) for x in high[:3])
        return (
            f"检查时 {txt} 正在运行，无法判断游戏出错时是否启用了悬浮窗。",
            None,
        )
    if other:
        txt = "、".join(str(x) for x in other[:3])
        return (
            f"检查时 {txt} 正在运行，是否开启了录屏或悬浮窗还需核实。",
            None,
        )
    return None, None


def _sources(stats):
    labels = {"ue_log": "游戏日志", "crash_context": "CrashContext", "event_log": "Windows 事件", "wer": "Windows 错误报告"}
    return "、".join(labels.get(x, "其他记录") for x in stats["source_types"]) or "来源待核对"


def _collect_m2_candidates(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """M2 evidence-driven candidates (triggered only when matching crash evidence exists)."""
    ce = snapshot.get("crash_evidence")
    if not isinstance(ce, dict):
        return []

    sigs = ce.get("signatures") or []
    hints = _hint_tags(ce)
    off_matches = ce.get("official_issue_matches") or []
    if not sigs and not hints and not off_matches and not ce.get("vram_over_subscription"):
        return []

    pf_policy = ((snapshot.get("system") or {}).get("pagefile") or {}).get("policy")
    pagefile_disabled = (pf_policy == "disabled")
    ov_note, ov_action = _overlay_note_and_prefix(snapshot)

    items: list[dict[str, Any]] = []

    # 1. gpu_device_removed
    gdr = _sig_stats(ce, {"dxgi_device_removed", "gpu_crashed_d3d_removed_text", "livekernel_141", "dxgi_driver_internal_error", "display_driver_timeout_4101"})
    if gdr["matched"]:
        score = 78 + (12 if gdr["corroborated"] else 0) + (6 if gdr["total_count"] >= 3 else 0)
        score = min(96, score)
        conf = "high" if gdr["corroborated"] else "medium"
        ev = [
            f"{_sources(gdr)}中有 {len(gdr['matched'])} 类显卡连接或驱动超时报错，共 {gdr['total_count']} 次。",
            "微软和 Epic 说明了这类报错的含义。具体原因还要结合出错时的驱动和显存用量判断。",
        ]
        if gdr["last_seen_utc"]:
            ev.append(f"最近一次相关记录时间（UTC）：{gdr['last_seen_utc']}")
        if ov_note:
            ev.append(ov_note)
        actions = [
            f"查阅微软 DXGI 官方错误码说明与 Epic GPU 崩溃排查文档理解错误码：{_URL_DXGI} ； {_URL_EPIC_GPU_GUIDE}",
            "核对当时是否开启了录屏或游戏内悬浮窗。请一次只检查一项功能。",
            "核对最近一次闪退与更换驱动的先后顺序。跨多个版本复现时优先排查其他线索。",
        ]
        if ov_action:
            actions.insert(0, ov_action)
        items.append(_make_item(
            "gpu_device_removed",
            "游戏与显卡失去连接或显示驱动超时",
            score, conf, EVIDENCE_OFFICIAL, ev, "immediate", actions,
            primary_category="gpu_crash",
        ))

    # 2. gpu_device_hung_or_reset
    hung = _sig_stats(ce, {"dxgi_device_hung"})
    reset = _sig_stats(ce, {"dxgi_device_reset"})
    lke117 = _sig_stats(ce, {"livekernel_117"})
    if hung["matched"] or reset["matched"] or lke117["matched"]:
        if reset["matched"] and not hung["matched"]:
            score = 72
            title = "GPU 设备重置（DXGI_ERROR_DEVICE_RESET）——优先排查并发 3D/串流/录屏软件"
        elif lke117["matched"] and not hung["matched"] and not reset["matched"]:
            score = 72
            title = "显示驱动超时实时转储（LiveKernelEvent 0x117 / VIDEO_TDR_TIMEOUT_DETECTED）"
        else:
            score = 76
            title = "GPU 设备挂起（DXGI_ERROR_DEVICE_HUNG）/ 渲染超时"
        ev = []
        if hung["matched"]:
            ev.append(f"日志/事件捕获 DXGI_ERROR_DEVICE_HUNG（0x887A0006）信号 {hung['total_count']} 次")
        if reset["matched"]:
            ev.append(f"捕获 DXGI_ERROR_DEVICE_RESET（0x887A0007）信号 {reset['total_count']} 次；微软官方说明 DEVICE_RESET 可能因其他并发应用向 GPU 提交无效命令导致")
        if lke117["matched"]:
            ev.append(f"捕获 LiveKernelEvent 0x117（VIDEO_TDR_TIMEOUT_DETECTED）{lke117['total_count']} 次；微软文档指出超时与超频、散热或后台负载相关")
        if ov_note:
            ev.append(ov_note)
        ev.append(f"参考：微软 COM/DXGI 错误码说明 {_URL_COM_DXGI} ；微软 0x117 Live Dump 文档与 DXGI 表 {_URL_DXGI}")
        actions = []
        if reset["matched"] or ov_action:
            actions.append("先确认当时是否有另一个程序占用显卡。保存工作后，只退出一个确认可以关闭的程序。")
        actions.append("核对异常时间和当时的场景。若怀疑画面负载，可记录原值后只降低一档阴影质量，复测无效时恢复。")
        if ov_action and not (reset["matched"] or ov_action):
            actions.insert(0, ov_action)
        items.append(_make_item(
            "gpu_device_hung_or_reset",
            title,
            score, "medium", EVIDENCE_OFFICIAL, ev, "immediate", actions,
            primary_category="gpu_crash",
        ))

    # 3a. pak_io_corruption
    pak = _sig_stats(ce, {"pak_iostore_corruption"})
    if pak["matched"]:
        ev = [
            f"UE 日志/Pak 读取错误锚点命中（LogPakFile / LogIoStore 读取失败或哈希/CRC 校验不匹配）{pak['total_count']} 次（来源：{'、'.join(pak['source_types'])}）",
            "提示：该签名指向资源包读取异常，但具体是文件本体损坏、下载不完整还是读取时磁盘/驱动瞬时异常，需由官方启动器修复或 Steam 官方完整性校验确认",
        ]
        if ov_note:
            ev.append("同时请排除后台杀毒软件或下载工具正在占用游戏 pak 文件导致的读取冲突")
        items.append(_make_item(
            "pak_io_corruption",
            "资源包（Pak / IoStore）读取或校验异常",
            84, "medium", EVIDENCE_OFFICIAL,
            ev,
            "needs_confirmation",
            [
                "优先使用《无限暖暖》官方启动器自带的“修复”/“资源检测”功能（由你手动点击运行）",
                f"若通过 Steam 安装：Steam 库 → 右键《无限暖暖》→ 属性 → 已安装文件 → 验证游戏文件的完整性（官方说明：{_URL_STEAM_VERIFY}；提示少数本地配置文件验证失败属常见现象）",
                "本工具 Skill 从不自行重算 pak 哈希、不删除或修改任何 pak 文件；若官方校验后仍报相同 pak 错误，请向官方客服提交日志反馈",
            ],
            primary_category="cache_corruption",
        ))

    # 3b. shader_pso_compile_failure
    shader = _sig_stats(ce, {"shader_compile_failure", "pso_creation_failure"})
    if shader["matched"]:
        ev = [
            f"游戏记录了 {shader['total_count']} 次着色器编译或图形管线创建错误。",
            "更新游戏或驱动后，旧缓存可能不再适用。显存紧张和驱动异常也可能引起这类错误。",
        ]
        items.append(_make_item(
            "shader_pso_compile_failure",
            "着色器编译或图形管线创建失败",
            72, "medium", EVIDENCE_COMMUNITY,
            ev,
            "needs_confirmation",
            [
                "如果还有游戏文件读取错误，请先通过官方启动器或 Steam 检查文件完整性。",
                "如果本次清单建议清理着色器缓存，先查看文件清单。再次确认后，AI 才会备份并清理。",
                "只清理 Windows 和显卡驱动的通用缓存。游戏目录中的 PaperBin、PSOVersion.ini 和 *.upipelinecache 保持原样。",
            ],
            primary_category="cache_corruption",
        ))

    # 4. oom_memory_pressure
    oom = _sig_stats(ce, {"out_of_memory_explicit", "crashcontext_oom_flag"})
    vram_over = ce.get("vram_over_subscription") is True or bool(_sig_stats(ce, {"vram_budget_pressure"})["matched"])
    low_ram = _sig_stats(ce, {"low_free_ram_pressure"})
    if oom["matched"] or vram_over:
        if oom["matched"]:
            base_score = 84
            ev_level = EVIDENCE_OFFICIAL
            conf = "high" if oom["corroborated"] else "medium"
            title = "内存或显存分配失败"
            ev = [f"{_sources(oom)}中有 {oom['total_count']} 条内存分配失败记录。"]
        else:
            base_score = 76
            ev_level = EVIDENCE_INFERENCE
            conf = "medium"
            title = "显存用量偏高与换页压力（推断性线索）"
            ev = ["日志中的显存用量偏高。只有同一时刻的显存用量和预算都已知，才能判断是否超出预算。"]
        score = base_score
        if vram_over and oom["matched"]:
            ev.append("日志也显示显存用量较高，可能增加内存占用。")
        if pagefile_disabled:
            score = min(96, score + 8)
            ev.append("Windows 页面文件当前已关闭，可能限制系统可分配的内存。")
        else:
            ev.append("当前页面文件设置为" + {"auto": "系统管理", "manual": "手动设置"}.get(pf_policy, "未知") + "。")
        if low_ram["matched"]:
            ev.append(f"CrashContext 内存统计另有 {low_ram['total_count']} 次记录显示崩溃瞬间物理内存可用余量低于总量 8%，提示可能存在内存压力，尚不确定与闪退的因果关系")
        mb = ce.get("memory_budget") or {}
        if mb.get("local_used_mb") and mb.get("local_budget_mb"):
            ev.append(f"日志记录的显存用量 {mb['local_used_mb']} MB，当时预算为 {mb['local_budget_mb']} MB")
        actions = [
            "保存工作后，只关闭一个暂时不用的高内存程序，在同一场景观察是否仍会闪退。",
        ]
        if vram_over:
            actions.append("先核对显存用量、预算和出错时间，再查看本次画质建议。")
        if pagefile_disabled:
            actions.append("已检测到页面文件关闭。可单独核对页面文件设置卡，先记录原值，避免与其他操作同时调整。")
        items.append(_make_item(
            "oom_memory_pressure",
            title,
            score, conf, ev_level, ev, "immediate", actions,
            primary_category="resource_exhaustion",
        ))

    # 4b. Context-level recurrent GPUCrash (CrashContext CrashType=GPUCrash without specific DXGI hex code).
    gctx = _sig_stats(ce, {"ue_gpucrash_context_marker"})
    if gctx["matched"]:
        cci = ce.get("crash_context_insights") or {}
        rhi_s = cci.get("rhi_summary") or {}
        agg = cci.get("aggregates") or {}
        drv_cmp = ce.get("driver_comparison") or {}
        fl_seen = [str(x) for x in (rhi_s.get("feature_levels_seen") or [])]
        multi_drv = rhi_s.get("multi_driver_recurrence") is True or agg.get("multi_driver_recurrence") is True
        drv_list = rhi_s.get("distinct_user_driver_versions_chronological") or agg.get("distinct_user_driver_versions") or []
        sec_med = agg.get("median_seconds_since_start")
        early_cnt = agg.get("early_crash_within_120s_count")

        score = min(88, 74 + (6 if gctx["corroborated"] else 0))
        conf = "medium"
        ev = [
            f"有 {gctx['total_count']} 份崩溃记录标为 CrashType=GPUCrash，表示游戏渲染中断。",
            "这类记录未必包含具体的 DXGI 错误码，仍需结合出错时的内存和驱动状态判断。",
        ]
        if fl_seen:
            ev.append(f"崩溃时图形特性级别（FeatureLevel）记录为：{', '.join(fl_seen)}")
        if set(fl_seen) == {"SM5"} and "raytracing" not in hints and not _sig_stats(ce, {"raytracing_error_signature"})["matched"]:
            ev.append("关键排除线索：记录到的崩溃特性级别仅为 SM5（非光追典型特性级别），且日志无光线追踪报错签名，因此不把“开启光追”列为第一主因")
        if multi_drv and drv_list:
            ev.append(f"{gctx['total_count']} 份 GPUCrash 记录涉及 {len(drv_list)} 个驱动版本（{', '.join(str(x) for x in drv_list[:6])}）。仅用单一版本的问题难以解释。")
        if drv_cmp.get("driver_changed_since_log") is True:
            ev.append(
                f"闪退时的驱动（{drv_cmp.get('log_driver_version') or '—'}）与当前系统驱动（{drv_cmp.get('current_wmi_driver_version') or '—'}）的版本号末两段不同。"
                "此后换过驱动，旧报错不能说明当前版本有问题。"
            )
        elif drv_cmp.get("driver_changed_since_log") is False:
            ev.append("最近一次崩溃报告和 Windows 当前记录的驱动版本号末两段相同。")
        if low_ram["matched"]:
            ev.append(f"其中有 {low_ram['total_count']} 份崩溃记录显示，当时可用内存低于总量的 8%。")
        if low_ram.get("excerpts"):
            # Summarize only non-PII numeric context already captured in excerpts
            ev.append(f"内存压力原始摘录示例（已脱敏）：{low_ram['excerpts'][0][:160]}")
        if isinstance(sec_med, (int, float)):
            extra = f"（其中 {early_cnt} 次发生在启动后 120 秒内）" if isinstance(early_cnt, int) else ""
            ev.append(f"时间特征：崩溃距启动的中位时长约 {int(sec_med)} 秒{extra}")

        actions = []
        if low_ram["matched"] or pagefile_disabled:
            actions.append("【优先对照内存余量】先保存工作，关闭一个暂时不用的高内存程序，其他设置不变，回到相同场景复测")
        if pagefile_disabled:
            actions.append("将 Windows 页面文件恢复为“自动管理”（此电脑属性 → 高级系统设置 → 性能设置 → 高级 → 虚拟内存，手动勾选“自动管理所有驱动器的分页文件大小”后重启）")
        actions.append("按崩溃时间核对更换驱动后是否有新的报错。")
        actions.append("如果出错时有监测软件显示在游戏画面上，先记录当时开启的功能。")
        actions.append(f"参考 Epic 官方 GPU 崩溃排查文档（含超频、TDR、驱动与背景负载说明）：{_URL_EPIC_GPU_GUIDE}")
        items.append(_make_item(
            "gpu_crash_context_recurrent",
            "画面处理异常（CrashContext GPUCrash，具体诱因待验证）",
            score, conf, EVIDENCE_INFERENCE, ev, "immediate", actions,
            primary_category="gpu_crash",
        ))

    # 4c. Low free RAM pressure standalone (when explicit OOM not already triggered).
    if low_ram["matched"] and not oom["matched"] and not vram_over:
        score = 74 if pagefile_disabled else 68
        ev = [
            f"有 {low_ram['total_count']} 份崩溃记录显示当时可用内存低于总量的 8%。",
            "可用内存不足时，加载场景或编译着色器可能出现停顿。",
        ]
        if pagefile_disabled:
            ev.append("叠加风险：Windows 页面文件当前为关闭状态，系统失去虚拟内存换页缓冲空间")
        actions = [
            "游戏前在任务管理器（Ctrl+Shift+Esc）“进程”页按内存排序查看高占用后台并手动关闭非必要程序（浏览器、模拟器、直播软件等）",
            "若页面文件已关闭或上限过小，核对当前策略和所在盘的剩余空间",
            "若机器内存为 16 GB，避免同时运行大型模组工具或高清材质包与浏览器视频解码",
        ]
        items.append(_make_item(
            "low_ram_memory_pressure",
            "崩溃时可用物理内存较少，可能存在换页压力",
            score, "medium", EVIDENCE_INFERENCE, ev, "immediate", actions,
            primary_category="resource_exhaustion",
        ))

    # 5. runtime_dll_image_failure
    dll_img = _sig_stats(ce, {"status_invalid_image_format_c000007b", "dll_not_found_or_missing_runtime", "image_hash_or_checksum_error"})
    if dll_img["matched"]:
        titles = "、".join(s["title"] for s in dll_img["matched"][:3])
        items.append(_make_item(
            "runtime_dll_image_failure",
            "运行库位数错配 / 系统运行库或 DLL 加载异常（0xC000007B / 0xC0000135 等）",
            84, "high" if dll_img["corroborated"] else "medium", EVIDENCE_OFFICIAL,
            [
                f"事件日志 / WER 捕获异常代码或故障模块命中运行库/映像签名（{dll_img['total_count']} 次）：{titles}",
                f"微软 MS-ERREF 官方文档确认 0xC000007B 为 STATUS_INVALID_IMAGE_FORMAT（常见于 32/64 位 DLL 混用或 VC++ 运行库损坏），详见：{_URL_MS_ERREF}",
            ],
            "immediate",
            [
                f"先确认出错模块及程序位数。只有明确涉及 VC++ 缺失或损坏时，才核对微软相应架构的修复指引：{_URL_VC_REDIST}",
                "若证据指向游戏资源文件，再考虑启动器的校验入口。系统 DLL 缺失需单独核对。",
                "安全警示：切勿从第三方“DLL 下载站”单独下载某个 DLL 放进游戏目录（极易混入位数不符或被篡改的 DLL，正是 0xC000007B 常见成因）",
            ],
            primary_category="init_failure",
        ))

    # 6. login_or_client_init_failure
    login_sig = _sig_stats(ce, {"login_init_failure_text"})
    login_hint = "login_init" in hints
    login_off = any("login" in str(m.get("issue_id", "")) or m.get("status") == "acknowledged_in_statement" and "初始化" in str(m.get("title", "")) for m in off_matches)
    if login_sig["matched"] or (login_hint and (ce.get("evidence_available") or login_off)) or (login_off and hints):
        if login_sig["matched"]:
            score = 80 if login_sig["corroborated"] else 76
            conf = "high" if login_sig["corroborated"] else "medium"
            basis = f"日志/崩溃上下文中直接命中登录/在线服务初始化失败文本 {login_sig['total_count']} 次"
        else:
            score = 72
            conf = "low"
            basis = "你的场景提示命中了“登录/初始化”特征标签，并关联官方 1.5 说明中提及的登录初始化问题（非日志直接实证，属定向对照线索）"
        items.append(_make_item(
            "login_or_client_init_failure",
            "登录初始化失败 / 客户端在线初始化异常类问题",
            score, conf, EVIDENCE_OFFICIAL,
            [
                basis,
                f"官方 1.5 说明中曾提及“登录初始化失败”等问题（需以最新官方公告核实当前版本状态，不将致歉信表述为已修复），官方帮助入口：{_URL_HELP}",
            ],
            "official",
            [
                "查看《无限暖暖》官方公告与官方帮助中心是否正在公告服务器维护或登录故障：" + _URL_HELP,
                "确认网络连接与系统时间准确后重启官方启动器；通过官方启动器“修复/资源检测”核对客户端文件",
                "此类问题通常与服务器/账号初始化状态相关，**不建议盲目清理着色器缓存或改 PSOVersion.ini**；若持续存在，通过游戏内客服或官方客服渠道反馈（附大致发生时间）",
            ],
            primary_category="init_failure",
        ))

    # 7. raytracing_or_known_scene_issue
    rt_sig = _sig_stats(ce, {"raytracing_error_signature"})
    # Only scene/raytracing-flavoured official items may feed this item; a plain version-fix
    # entry (e.g. "PC 登录黑屏已在 1.6 修复") must not drag raytracing advice into the report.
    scene_issues = [m for m in off_matches if _is_scene_or_raytracing_issue(m)]
    if not scene_issues:
        scene_issues = [m for m in off_matches if any(k in str(m.get("title", "")) for k in ("星海", "无忧岛", "无题之地", "区域"))]
    has_scene_hint = bool(hints & {"raytracing", "specific_level", "scene_transition"})
    if rt_sig["matched"] or scene_issues or (has_scene_hint and (ce.get("evidence_available") or off_matches)):
        if rt_sig["matched"]:
            score = 78
            conf = "medium"
            basis = f"日志中捕获光线追踪错误/异常与崩溃同行信号 {rt_sig['total_count']} 次"
        elif scene_issues:
            score = 74
            conf = "low"
            basis = "官方版本公告/致歉说明中的已知场景或交互特征与你捕获的提示/信息匹配"
        else:
            score = 70
            conf = "low"
            basis = "场景提示包含光追/特定区域切换特征（辅助线索，需对照测试验证）"
        ev = [basis, f"官方 1.0 版本说明曾明确修复“开启光线追踪后闪退”以及奇想星/特定关卡闪退问题：{_URL_PATCH_1_0}"]
        actions = []
        for m in scene_issues:
            if m.get("status") == "fixed_in_version_notes" and m.get("fixed_in_version"):
                ev.append(f"官方版本化口径：【{m.get('title')}】在 {m.get('fixed_in_version')} 版本说明中已列为已修复。")
                actions.append("核对历史公告是否适用于本机版本，不修改 PSOVersion.ini。")
            elif m.get("status") == "acknowledged_in_statement" and any(w in str(m.get("title", "")) for w in ("星海", "无忧岛", "无题之地", "区域")):
                ev.append(f"官方口径区分：【{m.get('title')}】属于官方致歉信提及项，原文未给出该项确切修复版本号，请以最新公告为准。")
        toggle = ((snapshot.get("triage") or {}).get("answers") or {}).get("rt_toggle")
        if toggle == "fixed":
            actions.insert(0, "你反馈关闭光追后暂未复现。保持设置不变，在同一场景复测相近时长。")
        elif toggle == "still":
            actions.insert(0, "关闭光追后仍闪退。核对关闭后的新增记录，优先检查其他线索。")
            score = min(score, 45)
            conf = "low"
        elif rt_sig["matched"] or "raytracing" in hints:
            actions.append("核实报错时光线追踪是开启还是关闭。")
        actions.append("若固定在同一场景闪退，记录位置与触发动作，必要时反馈客服。")
        items.append(_make_item(
            "raytracing_or_known_scene_issue",
            "光线追踪或特定场景中的渲染异常",
            score, conf, EVIDENCE_OFFICIAL, ev, "immediate", actions,
            primary_category="scene_or_version_issue",
        ))

    # 8. whea_hardware_signal (M4/T4): hardware-side records, worded as a side observation, never
    #    as a hardware verdict or a purchase suggestion.
    whea_fatal = _sig_stats(ce, {"whea_fatal_hardware_error"})
    whea_corrected = _sig_stats(ce, {"whea_corrected_hardware_error"})
    if whea_fatal["matched"] or whea_corrected["matched"]:
        fatal = bool(whea_fatal["matched"])
        score = 74 if fatal else 62
        ev = []
        if fatal:
            ev.append(f"系统事件日志中存在 WHEA 严重硬件错误记录 {whea_fatal['total_count']} 次（WHEA 是 Windows 的硬件错误记录机制）")
        if whea_corrected["matched"]:
            ev.append(f"Windows 记录了 {whea_corrected['total_count']} 次已纠正的硬件错误（WHEA）。")
        ev.append("单凭 WHEA 记录无法确认哪个部件出现了问题。")
        actions = [
            "核对事件和游戏出错的时间，记下最近改过的设置。请保持 BIOS 和驱动原样。",
            "若有严重硬件错误、蓝屏或意外重启，请保存工作、暂停复测，把出错时间和事件编号交给设备技术支持。",
        ]
        items.append(_make_item(
            "whea_hardware_signal",
            "Windows 记录了硬件错误（WHEA）",
            score, "medium" if fatal else "low", EVIDENCE_OFFICIAL, ev, "needs_confirmation", actions,
            primary_category="system_policy",
        ))

    return items


def rank_top_reasons(snapshot: dict[str, Any], top_n: int = 3) -> list[dict[str, Any]]:
    """Rank top-N possible causes from a read-only snapshot without mutating inputs."""
    if top_n <= 0:
        return []
    m2_candidates = _collect_m2_candidates(snapshot)
    candidates = m2_candidates + _collect_candidates(snapshot)
    # Deterministic de-duplication by rule_id (prefer higher score).
    candidates.sort(key=lambda x: (-x["score"], x["rule_id"]))
    deduped: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for c in candidates:
        if c["rule_id"] in seen_ids:
            continue
        seen_ids.add(c["rule_id"])
        deduped.append(c)
    candidates = deduped

    selected = candidates[:top_n]
    selected_ids = {c["rule_id"] for c in selected}

    toggle = ((snapshot.get("triage") or {}).get("answers") or {}).get("rt_toggle")

    for fb in _FALLBACK_POOL:
        if len(selected) >= top_n:
            break
        if fb["rule_id"] in selected_ids:
            continue
        # Avoid redundant shader cache fallback if a cache hypothesis is already present.
        if fb["rule_id"] == "fallback_shader_pso" and ("shader_cache_hypothesis" in selected_ids or "shader_pso_compile_failure" in selected_ids):
            continue
        if fb["rule_id"] == "fallback_raytracing" and (
            toggle in ("fixed", "still") or "raytracing_or_known_scene_issue" in selected_ids
        ):
            continue
        lead = "以下是基于通用经验的备用方向，本次缺少直接证据，不作为诊断结论。"
        fb_cat = {
            "fallback_raytracing": "scene_or_version_issue",
            "fallback_shader_pso": "cache_corruption",
            "fallback_version_or_init": "init_failure",
            "fallback_gpu_timeout_general": "gpu_crash",
        }.get(fb["rule_id"], "environment")
        selected.append(_make_item(
            rule_id=fb["rule_id"],
            title=fb["title"],
            score=fb["score"],
            confidence=fb["confidence"],
            evidence_level=fb["evidence_level"],
            evidence=[
                lead,
                *fb["evidence"],
            ],
            advice_tier=fb["advice_tier"],
            actions=fb["actions"],
            is_fallback=True,
            primary_category=fb_cat,
        ))
        selected_ids.add(fb["rule_id"])

    rank = 1
    for item in selected[:top_n]:
        item["rank"] = rank
        rank += 1
    return selected[:top_n]


# Symptom-hint tag -> (dimension, small auxiliary points). Capped at 18 points per dimension (< 40 threshold).
_HINT_LABELS = {
    "device_removed_text": "提示图形设备已移除", "device_reset_text": "提示图形设备已重置",
    "out_of_memory_text": "提示内存不足", "raytracing": "使用光线追踪", "specific_level": "特定关卡",
    "scene_transition": "切换场景", "after_game_update": "游戏更新后", "loading_percent": "加载进度停滞",
    "after_driver_update": "更新驱动后", "launch_immediate_exit": "启动后立即退出", "login_init": "登录初始化",
}

_HINT_DIM_BONUS: dict[str, tuple[str, int]] = {
    "device_removed_text": ("gpu_crash", 12),
    "device_reset_text": ("gpu_crash", 10),
    "out_of_memory_text": ("resource_exhaustion", 12),
    "raytracing": ("scene_or_version_issue", 12),
    "specific_level": ("scene_or_version_issue", 8),
    "scene_transition": ("scene_or_version_issue", 6),
    "after_game_update": ("scene_or_version_issue", 6),
    "loading_percent": ("cache_corruption", 8),
    "after_driver_update": ("cache_corruption", 6),
    "launch_immediate_exit": ("init_failure", 8),
    "login_init": ("init_failure", 12),
}

_LEVEL_CN = {"none": "无直接信号", "low": "低（未达定维阈值 40）", "medium": "中（存在明确崩溃签名）", "high": "高（多维/跨源或高频信号）"}

# system_policy dimension (M4/T8): system-level settings and engine notices are "configured risk",
# so a single high-severity finding may classify while a lone Engine.ini override never does.
_POLICY_SEVERITY_POINTS = {"high": 46.0, "medium": 22.0, "low": 8.0}
_ENGINE_INI_BASE_POINTS = 12.0
_ENGINE_INI_PER_KEY_POINTS = 4.0
_ENGINE_INI_MAX_POINTS = 30.0


def classify_crash_dimensions(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Classify six crash dimensions purely from snapshot evidence (0-100).

    Rules:
    - Concrete signature clusters (from UE logs / CrashContext / WER / WinEvents) push their
      category to >=48 points (above the 40 classification threshold).
    - Cross-source corroboration, multi-count, and multi-signature agreement push scores up to 100.
    - `symptom_hint` tags contribute ONLY small auxiliary points (<=18 per dimension, never crossing
      40 by themselves), so user free-text alone can never fake a confirmed classification.
    - `Kernel-Power 41` (context_only, no signature cluster) contributes 0 points.
    - The sixth dimension `system_policy` (M4) is fed by read-only system policy findings and by
      user-authored Engine.ini overrides; one high-severity finding classifies, an Engine.ini
      override alone cannot.
    - Highest score < 40 -> leading_dimension=None, classification_status='insufficient_evidence'
      and basis_note explicitly contains 'static_env_only'.
    """
    ce = snapshot.get("crash_evidence") if isinstance(snapshot.get("crash_evidence"), dict) else {}
    sigs = ce.get("signatures") or []

    raw_points = {cat: 0.0 for cat in CATEGORY_ORDER}
    matched_signals = {cat: [] for cat in CATEGORY_ORDER}
    rule_ids_hit = {cat: [] for cat in CATEGORY_ORDER}
    corroborated_count = {cat: 0 for cat in CATEGORY_ORDER}

    for s in sigs:
        if not isinstance(s, dict):
            continue
        cat = s.get("category")
        if s.get("rule_id") == "application_hang" or cat not in raw_points:
            continue
        weight = int(s.get("weight") or 20)
        total_count = int(s.get("total_count") or 1)
        corr = bool(s.get("corroborated"))
        src_types = s.get("source_types") or []

        # Base concrete signature evidence guarantees a meaningful signal above threshold.
        pts = 46.0 + min(10.0, float(weight) * 0.25)
        if corr:
            pts += 15.0
        pts += min(12.0, float(max(0, total_count - 1)) * 3.0)

        raw_points[cat] += pts
        corroborated_count[cat] += 1 if corr else 0
        rid = str(s.get("rule_id") or "")
        if rid and rid not in rule_ids_hit[cat]:
            rule_ids_hit[cat].append(rid)
        label = f"{s.get('title') or rid}（{total_count} 次，{len(src_types)} 类来源{'，多次出现或有多个来源' if corr else ''}）"
        if label not in matched_signals[cat]:
            matched_signals[cat].append(label)

    # Small hint bonuses (capped at 18 per dimension -> always below 40 threshold on its own).
    hint_bonuses = {cat: 0.0 for cat in CATEGORY_ORDER}
    for h in ce.get("symptom_hints_matched") or []:
        tag = h.get("tag") if isinstance(h, dict) else (h if isinstance(h, str) else None)
        mapping = _HINT_DIM_BONUS.get(str(tag or ""))
        if mapping:
            cat, pts = mapping
            if hint_bonuses[cat] + pts <= 18.0:
                hint_bonuses[cat] += float(pts)
                matched_signals[cat].append(f"你描述的情况与“{_HINT_LABELS[tag]}”有关（+{pts} 分，仅作参考）。")

    # system_policy (M4/T8): configured-risk findings from the read-only system policy snapshot
    # plus user-authored Engine.ini overrides. Each finding is listed so nothing is opaque.
    policy = snapshot.get("system_policy") if isinstance(snapshot.get("system_policy"), dict) else {}
    for finding in policy.get("findings") or []:
        if not isinstance(finding, dict):
            continue
        severity = str(finding.get("severity") or "").lower()
        pts = _POLICY_SEVERITY_POINTS.get(severity)
        if pts is None:
            continue
        raw_points["system_policy"] += pts
        code = str(finding.get("code") or "")
        if code and code not in rule_ids_hit["system_policy"]:
            rule_ids_hit["system_policy"].append(code)
        label = str(finding.get("label") or code or "系统策略项")
        code_note = f"，`{code}`" if code else ""
        item = f"系统策略项：{label}（{severity}{code_note}，+{int(pts)} 分）"
        if item not in matched_signals["system_policy"]:
            matched_signals["system_policy"].append(item)

    engine_ini = (((snapshot.get("game_config") or {}).get("user_engine_ini")) or {})
    overridden = engine_ini.get("overridden_keys") or []
    if engine_ini.get("exists") and overridden:
        pts = min(_ENGINE_INI_MAX_POINTS, _ENGINE_INI_BASE_POINTS + _ENGINE_INI_PER_KEY_POINTS * len(overridden))
        raw_points["system_policy"] += pts
        item = f"自建 Engine.ini 覆盖了 {len(overridden)} 个参数（+{int(pts)} 分，单独不足以定维）"
        if item not in matched_signals["system_policy"]:
            matched_signals["system_policy"].append(item)

    # Static environment context notes (informational only, 0 points so they never fake a dimension).
    env_context: list[str] = []
    pf_policy = ((snapshot.get("system") or {}).get("pagefile") or {}).get("policy")
    if pf_policy == "disabled":
        env_context.append("环境背景：页面文件当前为关闭状态（仅作 OOM/换页交叉背景，不单独计入维度分数）")
    if (snapshot.get("storage") or {}).get("meets_60gb_recommendation") is False:
        env_context.append("环境背景：游戏盘可用空间低于 60 GB 官方建议（环境风险项，非崩溃签名）")
    kp41 = ((ce.get("sources_summary") or {}).get("event_log") or {}).get("kernel_power_41_count") or 0
    if kp41 and not sigs:
        env_context.append(f"事件日志中仅有 Kernel-Power 41（{kp41} 条，异常断电/硬重启上下文事件），它不指向具体崩溃根因，故不计入任何维度崩溃签名得分")

    dimensions: dict[str, dict[str, Any]] = {}
    for cat in CATEGORY_ORDER:
        score = max(0, min(100, int(round(raw_points[cat]))))
        if score == 0:
            level = "none"
        elif score < 40:
            level = "low"
        elif score < 75:
            level = "medium"
        else:
            level = "high"
        dimensions[cat] = {
            "label": CATEGORY_LABELS.get(cat, cat),
            "score": score,
            "level": level,
            "level_label": _LEVEL_CN[level],
            "matched_signals": matched_signals[cat][:10],
            "signature_rule_ids": rule_ids_hit[cat],
            "corroborated_signal_count": corroborated_count[cat],
        }

    best_cat = None
    best_score = -1
    for cat in CATEGORY_ORDER:
        sc = dimensions[cat]["score"]
        if sc > best_score:
            best_score = sc
            best_cat = cat

    if best_score < 40:
        leading_dimension = None
        classification_status = "insufficient_evidence"
        has_src_summary = bool(ce.get("sources_summary"))
        if not has_src_summary and not ce.get("evidence_available"):
            reason = "未获得本地崩溃签名（可能尚未采集 M2 证据，或未找到游戏日志/崩溃记录）"
        elif (ce.get("sources_summary") or {}).get("ue_logs", {}).get("obfuscated_log_observed") and not sigs:
            reason = "已读取的游戏日志正文为私有封装格式（_XYP_，本工具不逆向解密）且其余来源未命中典型崩溃签名"
        else:
            reason = "本次可用记录未提供足够的崩溃特征。请核对探针状态和闪退时间，区分未采集与未发现匹配记录"
        basis_note = (
            f"static_env_only（证据不足，仅静态环境与辅助提示参考，不确诊主因）：{reason}；"
            f"六维度最高得分为 {best_score}（<40 阈值），因此 leading_dimension 置空。"
            + ("；补充背景：" + "；".join(env_context) if env_context else "")
        )
    else:
        leading_dimension = best_cat
        classification_status = "classified"
        corr_n = dimensions[best_cat]["corroborated_signal_count"]
        basis_note = (
            f"证据归类结论：当前崩溃证据最集中指向【{dimensions[best_cat]['label']}】（得分 {best_score}，含 {corr_n} 组跨源/多次印证信号）。"
            "该分类表示崩溃表现所属的失效维度（如 GPU 设备移除、缓存损坏、资源不足、初始化失败），用于指导优先排查方向，"
            "不等同于确认某一外部软件或硬件就是唯一根因；具体诱因请结合 Top-3 建议逐条对照。"
            + ("；" + "；".join(env_context) if env_context else "")
        )

    return {
        "dimensions": dimensions,
        "dimension_order": list(CATEGORY_ORDER),
        "leading_dimension": leading_dimension,
        "leading_dimension_label": CATEGORY_LABELS.get(leading_dimension) if leading_dimension else None,
        "classification_status": classification_status,
        "threshold_score": 40,
        "basis_note": basis_note,
    }
