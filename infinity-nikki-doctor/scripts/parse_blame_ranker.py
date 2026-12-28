"""M1+M2 pure-function Blame Ranker (M0 static rules + M2 crash-evidence correlation).

Inputs are already-collected read-only snapshot fields. This module performs
no file, registry, process, network, or subprocess I/O and never mutates inputs.

The source label describes what was observed or inferred. A reference that
defines an error code does not establish the cause of a particular crash.
"""

from __future__ import annotations

from typing import Any

from scripts.parse_signature_rules import (
    CATEGORY_LABELS, CATEGORY_ORDER, EVIDENCE_INFERENCE, EVIDENCE_LOCAL, EVIDENCE_OFFICIAL,
)

# Verified official URLs mirrored from assets/official_links.json (for self-contained action text).
_URL_DXGI = "https://learn.microsoft.com/en-us/windows/win32/direct3ddxgi/dxgi-error"
_URL_COM_DXGI = "https://learn.microsoft.com/zh-cn/windows/win32/com/com-error-codes-10"
_URL_LIVE_117 = "https://learn.microsoft.com/zh-cn/windows-hardware/drivers/debugger/bug-check-0x117---video-tdr-timeout-detected"
_URL_MS_ERREF = "https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-erref/596a1078-e883-4972-9bbc-49e60bebca55"
_URL_VC_REDIST = "https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170"
_URL_EPIC_GPU_GUIDE = "https://dev.epicgames.com/documentation/unreal-engine/dealing-with-a-gpu-crash-when-using-unreal-engine"
_URL_STEAM_VERIFY = "https://help.steampowered.com/zh-cn/faqs/view/0C48-FCBD-DA71-93EB"
_URL_HELP = "https://infinitynikki.nuanpaper.com/proj/help2.html"

CONFIDENCE_LABELS = {"high": "高", "medium": "中", "low": "低"}
TIER_LABELS = {
    "immediate": "低风险手动对照参考",
    "needs_confirmation": "需确认（缓存/资源校验类，不自动执行）",
    "official": "需官方处理（驱动官网/启动器/客服指引）",
}
_RAM_TEST = (
    "若记录显示当时系统内存紧张，先保存工作，避免丢失未保存的内容。"
    "只退出一个暂时不用的高内存程序，在同一场景观察内存余量和闪退是否改善，之后重新打开该程序。"
)


def _make_item(
    rule_id: str,
    title: str,
    score: int,
    confidence: str,
    evidence_level: str,
    evidence: list[str],
    advice_tier: str,
    actions: list[str],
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
        "is_fallback_assumption": False,  # Compatibility with older report consumers.
        "primary_category": primary_category,
    }


def _collect_candidates(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []

    # Keep measurable gaps against documented requirements. Ordinary settings,
    # missing fields, cache size and running apps belong in the inventory only.
    storage = snapshot.get("storage") or {}
    free_gb = storage.get("free_gb")
    if storage.get("meets_60gb_recommendation") is False and isinstance(free_gb, (int, float)):
        drive = storage.get("drive") or "游戏所在盘"
        candidates.append(_make_item(
            "disk_low_space",
            "游戏所在磁盘可用空间低于官方建议的 60 GB",
            55 if free_gb < 20 else 45,
            "medium",
            EVIDENCE_OFFICIAL,
            [f"{drive} 当前可用空间约 {free_gb:.2f} GB。官方建议预留至少 60 GB，实际更新还需核对解压空间。"],
            "immediate",
            ["若在安装或更新时出错，请核对启动器提示的空间需求。仅凭当前剩余空间不能确定闪退原因。"],
        ))

    gpu = snapshot.get("gpu") or {}
    if gpu.get("has_basic_display_only"):
        candidates.append(_make_item(
            "gpu_basic_display_only",
            "仅检测到 Microsoft 基本显示适配器",
            60,
            "medium",
            EVIDENCE_LOCAL,
            ["在本次读取的物理适配器列表中未识别到厂商显卡驱动。"],
            "official",
            ["先在本机设备管理器核实显卡型号与设备状态。仅凭基本显示适配器无法选择厂商驱动。"],
        ))
    elif gpu.get("only_integrated"):
        candidates.append(_make_item(
            "gpu_only_integrated_detected",
            "本次检查仅识别到集成显卡",
            50,
            "medium",
            EVIDENCE_LOCAL,
            ["系统显卡列表中未识别到独立显卡。仅凭此列表无法判断游戏实际使用的设备。"],
            "immediate",
            ["请在本机核对显卡型号，并与游戏日志中记录的渲染设备对照。"],
        ))

    system = snapshot.get("system") or {}
    total_ram = system.get("total_ram_gb")
    tiers = (snapshot.get("official_verification") or {}).get("effective_tiers") or []
    minimum = min((t["ram_gb"] for t in tiers if isinstance(t.get("ram_gb"), (int, float))), default=16)
    if total_ram is not None and total_ram < minimum - 0.5:
        candidates.append(_make_item(
            "ram_below_spec",
            f"物理内存低于官方 {minimum} GB 配置门槛",
            58,
            "medium",
            EVIDENCE_OFFICIAL,
            [f"当前物理内存约 {total_ram:.1f} GB，生效配置表中最低要求为 {minimum} GB"],
            "immediate",
            ["请核对故障时的可用内存和分配失败记录。总容量无法说明当时是否耗尽内存。"],
        ))

    return candidates


def _sig_stats(ce: dict[str, Any], rule_ids: tuple[str, ...] | set[str]) -> dict[str, Any]:
    """Aggregate matching signature clusters in `crash_evidence["signatures"]`."""
    matched = [
        s for s in (ce.get("signatures") or [])
        if isinstance(s, dict) and s.get("rule_id") in rule_ids
    ]
    total_count = sum(int(s.get("total_count") or 1) for s in matched)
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


def _overlay_note(snapshot: dict[str, Any]) -> str | None:
    apps = (snapshot.get("processes") or {}).get("items") or []
    names = [str(app["category"]) for app in apps if app.get("category")
             and app.get("feature") != "network" and app.get("state") != "window_only"]
    if names:
        return f"检查时正在运行的程序包括{'、'.join(names[:3])}。出错时是否使用录屏或悬浮窗还需核实。"
    return None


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
    if not sigs and not ce.get("vram_over_subscription"):
        return []

    pf_policy = ((snapshot.get("system") or {}).get("pagefile") or {}).get("policy")
    pagefile_disabled = (pf_policy == "disabled")
    ov_note = _overlay_note(snapshot)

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
        items.append(_make_item(
            "gpu_device_removed",
            "游戏与显卡失去连接或显示驱动超时",
            score, conf, EVIDENCE_LOCAL, ev, "immediate", actions,
            primary_category="gpu_crash",
        ))

    # 2. gpu_device_hung_or_reset
    hung = _sig_stats(ce, {"dxgi_device_hung"})
    reset = _sig_stats(ce, {"dxgi_device_reset"})
    lke117 = _sig_stats(ce, {"livekernel_117"})
    if hung["matched"] or reset["matched"] or lke117["matched"]:
        if reset["matched"] and not hung["matched"]:
            score = 72
            title = "GPU 设备重置（DXGI_ERROR_DEVICE_RESET）"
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
        if hung["matched"] or reset["matched"]:
            ev.append(f"微软 DXGI 错误码说明 {_URL_COM_DXGI}")
        if lke117["matched"]:
            ev.append(f"微软 0x117 超时说明 {_URL_LIVE_117}")
        actions = ["核对出错时间、场景和当时的显卡负载。检查时的进程列表无法还原故障现场。"]
        if reset["matched"]:
            actions.append("请确认当时是否有其他程序并发使用显卡，以及它们的活动是否与故障同时出现。")
        items.append(_make_item(
            "gpu_device_hung_or_reset",
            title,
            score, "medium", EVIDENCE_LOCAL, ev, "immediate", actions,
            primary_category="gpu_crash",
        ))

    # 3a. pak_io_corruption
    pak = _sig_stats(ce, {"pak_iostore_corruption"})
    if pak["matched"]:
        ev = [
            f"{_sources(pak)}中有 {pak['total_count']} 次资源包读取失败或校验异常。",
            "请先核对报错文件是否属于游戏资源。仅凭记录无法区分文件损坏、下载不完整和临时读取异常。",
        ]
        items.append(_make_item(
            "pak_io_corruption",
            "资源包（Pak / IoStore）读取或校验异常",
            84, "medium", EVIDENCE_LOCAL,
            ev,
            "needs_confirmation",
            [
                "确认是游戏资源后，可按安装渠道选择校验。先记录自定义设置，校验可能重新下载或替换文件，无法一键撤回。",
                "使用官方启动器安装时，可选择启动器中的“修复”或“资源检测”。",
                f"使用 Steam 安装时，可从游戏属性进入“已安装文件”，选择“验证游戏文件的完整性”。官方说明见 {_URL_STEAM_VERIFY}",
                "校验后在同一场景查看是否仍出现相同报错。如仍复现，请保留报错时间和脱敏信息，向对应渠道客服反馈。",
            ],
            primary_category="cache_corruption",
        ))

    # 3b. shader_pso_compile_failure
    shader = _sig_stats(ce, {"shader_compile_failure", "pso_creation_failure"})
    if shader["matched"]:
        ev = [
            f"游戏记录了 {shader['total_count']} 次着色器编译或图形管线创建错误。",
            "这类报错不能证明缓存损坏。请核对同一时间的显存读数、驱动异常和资源读取记录。",
        ]
        items.append(_make_item(
            "shader_pso_compile_failure",
            "着色器编译或图形管线创建失败",
            72, "medium", EVIDENCE_LOCAL,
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
            ev_level = EVIDENCE_LOCAL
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
        actions = ["核对分配失败的时间和内存类型，分别检查系统内存余量和显存预算。"]
        if low_ram["matched"]:
            actions.append(_RAM_TEST)
        if vram_over:
            actions.append("先核对显存用量、预算和出错时间，再查看本次画质建议。")
        if pagefile_disabled:
            actions.append("先核对出错时的系统内存用量和提交限制，确认是否有分配压力。")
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
                f"闪退时的驱动（{drv_cmp.get('log_driver_version') or '—'}）与当前系统驱动（{drv_cmp.get('current_wmi_driver_version') or '—'}）的版本号不一致。"
                "此后换过驱动，旧报错不能说明当前版本有问题。"
            )
        elif drv_cmp.get("driver_changed_since_log") is False:
            ev.append("最近一次崩溃报告和 Windows 当前记录的驱动版本号相符。")
        if low_ram["matched"]:
            ev.append(f"其中有 {low_ram['total_count']} 份崩溃记录显示，当时可用内存低于总量的 8%。")
        if low_ram.get("excerpts"):
            # Summarize only non-PII numeric context already captured in excerpts
            ev.append(f"内存压力原始摘录示例（已脱敏）：{low_ram['excerpts'][0][:160]}")
        if isinstance(sec_med, (int, float)):
            extra = f"（其中 {early_cnt} 次发生在启动后 120 秒内）" if isinstance(early_cnt, int) else ""
            ev.append(f"时间特征：崩溃距启动的中位时长约 {int(sec_med)} 秒{extra}")

        actions = ["按崩溃时间核对当时的驱动版本。若已换过驱动，请只比较更换后的新报错。"]
        actions.append("如果出错时有监测软件显示在游戏画面上，先记录当时开启的功能。")
        actions.append(f"参考 Epic 官方 GPU 崩溃排查文档（含超频、TDR、驱动与背景负载说明）：{_URL_EPIC_GPU_GUIDE}")
        items.append(_make_item(
            "gpu_crash_context_recurrent",
            "画面处理异常（CrashContext GPUCrash，具体诱因待验证）",
            score, conf, EVIDENCE_LOCAL, ev, "immediate", actions,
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
            _RAM_TEST,
            "若页面文件已关闭或上限较小，请核对当前策略和所在盘的剩余空间。",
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
        titles = "、".join(s.get("title") or s["rule_id"] for s in dll_img["matched"][:3])
        items.append(_make_item(
            "runtime_dll_image_failure",
            "运行库、程序映像或 DLL 加载异常",
            84, "high" if dll_img["corroborated"] else "medium", EVIDENCE_LOCAL,
            [
                f"{_sources(dll_img)}中有 {dll_img['total_count']} 条相关记录，涉及{titles}。",
                f"可在微软 MS-ERREF 文档中核对实际错误码的含义，具体原因仍需核实。{_URL_MS_ERREF}",
            ],
            "immediate",
            [
                f"先确认出错模块及程序位数。只有明确涉及 VC++ 缺失或损坏时，才核对微软相应架构的修复指引：{_URL_VC_REDIST}",
                "若证据指向游戏资源文件，再考虑启动器的校验入口。系统 DLL 缺失需单独核对。",
                "请勿从第三方网站下载单个 DLL 放入游戏目录，以免引入来源不明或位数不符的文件。",
            ],
            primary_category="init_failure",
        ))

    # Historical notices can match a single broad keyword. Show those separately
    # in the official references and only rank failures observed in the logs.
    login_sig = _sig_stats(ce, {"login_init_failure_text"})
    if login_sig["matched"]:
        items.append(_make_item(
            "login_or_client_init_failure",
            "登录或在线服务初始化失败",
            80 if login_sig["corroborated"] else 76,
            "high" if login_sig["corroborated"] else "medium",
            EVIDENCE_LOCAL,
            [f"本机记录中有 {login_sig['total_count']} 条登录或在线服务初始化失败的报错。"],
            "official",
            [
                f"核对区服、错误码和故障时间，再查看对应区服的官方维护公告。国服帮助入口：{_URL_HELP}",
                "登录初始化报错无法说明缓存异常。不建议盲目清理着色器缓存，请保留 PSOVersion.ini 原样。",
            ],
            primary_category="init_failure",
        ))

    rt_sig = _sig_stats(ce, {"raytracing_error_signature"})
    if rt_sig["matched"]:
        score, conf = 78, "medium"
        ev = [f"日志中有 {rt_sig['total_count']} 条与光线追踪相关的错误，具体诱因仍需核对。"]
        toggle = ((snapshot.get("triage") or {}).get("answers") or {}).get("rt_toggle")
        if toggle == "fixed":
            actions = ["你反馈关闭光追后暂未复现。保持设置不变，在同一场景复测相近时长。"]
        elif toggle == "still":
            actions = ["关闭光追后仍闪退。核对关闭后的新增记录，优先检查其他线索。"]
            score, conf = 45, "low"
        else:
            actions = ["先核对出错时的光追开关。若当时已开启，可记下原值，只关闭光追，在同一场景比较是否复现。光影效果会变化，之后可恢复原值。"]
        actions.append("请保留 PSOVersion.ini 和文件属性原样。")
        items.append(_make_item(
            "raytracing_or_known_scene_issue",
            "日志记录了与光线追踪相关的错误",
            score, conf, EVIDENCE_LOCAL, ev, "immediate", actions,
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
            score, "medium" if fatal else "low", EVIDENCE_LOCAL, ev, "needs_confirmation", actions,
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
    selected = deduped[:top_n]
    for rank, item in enumerate(selected, start=1):
        item["rank"] = rank
    return selected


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
      observed Engine.ini settings; one high-severity finding classifies, an Engine.ini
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

    # system_policy (M4/T8): read-only system policy findings and Engine.ini settings. Each finding is listed so nothing is opaque.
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
        item = f"Engine.ini 中检测到 {len(overridden)} 个参数（+{int(pts)} 分，单独不足以定维）"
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
            "该分类用于选择下一步核对的记录。"
            "具体诱因仍需结合故障时间和现场记录判断。"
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
