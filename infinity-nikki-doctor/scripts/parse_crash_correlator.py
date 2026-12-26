"""Pure cross-source crash evidence correlator for M2.

Merges UE log, CrashContext, WER, and Windows Event Log parsed outputs into a single
`crash_evidence` dictionary: deduplicated signature clusters with cross-source corroboration,
time-window clusters (±window_minutes), unified timeline, log-derived VRAM/driver comparison,
and versioned official known-issue matches (with accurate fixed vs mentioned status).

Zero I/O; never mutates inputs; never echoes raw `symptom_hint` text into output.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from scripts.parse_quality_budget import gpu_model
from scripts.parse_signature_rules import (
    CATEGORY_LABELS,
    CATEGORY_ORDER,
    get_rule,
    map_symptom_hint,
)


def _parse_iso_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        s = str(value).strip()
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.astimezone(timezone.utc)
        return dt.astimezone(timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def _version_tail2(ver: str | None) -> tuple[str, str] | None:
    if not ver:
        return None
    parts = [p for p in str(ver).strip().split(".") if p != ""]
    if len(parts) < 2:
        return None
    if not all(p.isdigit() for p in parts[-2:]):
        return None
    return parts[-2], parts[-1]


def compare_driver_versions(log_internal: str | None, log_unified: str | None, wmi_driver: str | None) -> dict[str, Any]:
    """Compare log driver version vs current WMI driver by last two numeric segments.

    NVIDIA internal `31.0.15.4617` and WMI `32.0.15.4617` share tail `15.4617` even when the
    first segment differs (31 vs 32). AMD/Intel versions also typically differ in last two
    segments when actually updated.
    """
    tail_wmi = _version_tail2(wmi_driver)
    tail_int = _version_tail2(log_internal)
    tail_uni = _version_tail2(log_unified)

    candidates = [t for t in (tail_int, tail_uni) if t is not None]
    if not tail_wmi or not candidates:
        return {
            "driver_changed_since_log": None,
            "comparison_basis": "末两段版本号比对",
            "log_driver_version": log_internal or log_unified,
            "current_wmi_driver_version": wmi_driver,
            "note": "缺少日志或当前驱动版本号，未判定驱动是否变更",
        }

    changed_flags = [c != tail_wmi for c in candidates]
    # Consider changed only if neither candidate tail matches current WMI tail.
    changed = all(changed_flags)
    return {
        "driver_changed_since_log": changed,
        "comparison_basis": "末两段版本号比对（兼容 NVIDIA 31.x/32.x 内部前缀差异）",
        "log_driver_version": log_internal or log_unified,
        "log_driver_tail": ".".join(tail_int or tail_uni or ("", "")),
        "current_wmi_driver_version": wmi_driver,
        "current_driver_tail": ".".join(tail_wmi),
        "note": "仅表示日志记录时的驱动与当前系统驱动末两段是否不同，未将 WMI DriverDate 冒充安装时间",
    }


def _collect_official_matches(
    official_issues: list[dict[str, Any]],
    links: dict[str, Any],
    excerpts_text: str,
    hint_text: str | None,
    hint_tags: set[str],
    detected_version: str | None,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    ex_low = (excerpts_text or "").lower()
    hint_low = (hint_text or "").lower()

    for item in official_issues or []:
        kws = item.get("match_keywords") or []
        tags = item.get("match_tags") or []

        kw_in_ex = [k for k in kws if k and k.lower() in ex_low]
        kw_in_hint = [k for k in kws if k and k.lower() in hint_low]
        tag_hits = [t for t in tags if t in hint_tags]

        if not kw_in_ex and not kw_in_hint and not tag_hits:
            continue

        if kw_in_ex and (kw_in_hint or tag_hits):
            basis = "崩溃摘录与用户场景提示共同命中"
        elif kw_in_ex:
            basis = "崩溃日志/上下文错误摘录命中官方问题关键词"
        else:
            basis = "用户场景提示命中官方已知问题特征（非日志实证，供对照参考）"

        status = item.get("status")
        fixed_in = item.get("fixed_in_version")
        if status == "fixed_in_version_notes":
            guidance = (
                f"官方在 {fixed_in} 版本说明中已将该问题列为已修复。请先通过官方启动器将《无限暖暖》更新至当前最新版本；"
                "若已是最新版仍复现，请勿套用改 `PSOVersion.ini` 并置只读等过时社区偏方，建议通过官方客服反馈具体复现场景。"
            )
        else:
            guidance = (
                f"官方曾在 {item.get('game_version') or '相关版本'} 的公告、版本说明或客服指引中提及此类问题，但未在该项中明确给出确切修复版本号。"
                "请查阅官方最新公告确认当前版本状态，优先使用官方启动器修复/资源检测或官方客服渠道，不建议盲目清理私有缓存或改配置文件。"
            )

        src_key = item.get("source_link_key") or ""
        src_url = (links.get(src_key) or {}).get("url") if isinstance(links.get(src_key), dict) else None
        if not src_url:
            src_url = item.get("source_url")

        out.append({
            "issue_id": item.get("issue_id"),
            "game_version": item.get("game_version"),
            "title": item.get("title"),
            "status": status,
            "fixed_in_version": fixed_in,
            "detected_engine_or_build": detected_version,
            "matched_basis": basis,
            "matched_tag_hints": tag_hits,
            "source_link_key": src_key,
            "source_url": src_url,
            "guidance": guidance,
        })
    return out


def correlate_evidence(
    ue_parsed: dict[str, Any] | None,
    crc_parsed: dict[str, Any] | None,
    wer_parsed: dict[str, Any] | None,
    events_parsed: dict[str, Any] | None,
    static_snapshot: dict[str, Any] | None,
    official_issues: list[dict[str, Any]] | None,
    symptom_hint: str | None = None,
    window_minutes: int = 10,
    links: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ue = ue_parsed or {}
    crc = crc_parsed or {}
    wer = wer_parsed or {}
    ev = events_parsed or {}
    snap = static_snapshot or {}
    lnk = links or {}

    # 1) Merge per-source signature entries by rule_id.
    merged: dict[str, dict[str, Any]] = {}
    per_source_lists = [
        ("ue_log", ue.get("signatures") or []),
        ("crash_context", crc.get("signatures") or []),
        ("wer", wer.get("signatures") or []),
        ("event_log", ev.get("signatures") or []),
    ]

    def _merge_entry(entry: dict[str, Any], default_source: str) -> None:
        rid = entry["rule_id"]
        m = merged.get(rid)
        if m is None:
            m = {
                "rule_id": rid,
                "category": entry["category"],
                "title": entry["title"],
                "evidence_level": entry["evidence_level"],
                "weight": entry["weight"],
                "source_link_key": entry.get("source_link_key"),
                "total_count": 0,
                "first_seen_utc": None,
                "last_seen_utc": None,
                "source_types": [],
                "source_labels": [],
                "sources_detail": [],
                "excerpts": [],
            }
            merged[rid] = m
        m["total_count"] += int(entry.get("count") or 0)
        for ts_field, is_min in (("first_seen_utc", True), ("last_seen_utc", False)):
            ts = entry.get(ts_field)
            if ts:
                cur = m[ts_field]
                if cur is None or (is_min and ts < cur) or ((not is_min) and ts > cur):
                    m[ts_field] = ts

        for st in entry.get("source_types") or [default_source]:
            if st not in m["source_types"]:
                m["source_types"].append(st)
        for src in entry.get("sources") or []:
            st = src.get("source_type") or default_source
            if st not in m["source_types"]:
                m["source_types"].append(st)
            lbl = src.get("source_label") or st
            if lbl and lbl not in m["source_labels"] and len(m["source_labels"]) < 4:
                m["source_labels"].append(lbl)
            detail = {"source_type": st, "source_label": lbl, "source_path": src.get("source_path") or ""}
            if detail not in m["sources_detail"] and len(m["sources_detail"]) < 4:
                m["sources_detail"].append(detail)
        for ex in entry.get("excerpts") or []:
            if ex and ex not in m["excerpts"] and len(m["excerpts"]) < 3:
                m["excerpts"].append(ex)

    for dsrc, lst in per_source_lists:
        for entry in lst:
            if isinstance(entry, dict) and entry.get("rule_id"):
                _merge_entry(entry, dsrc)

    # Synthesize structured VRAM budget pressure signal if detected by parser.
    vram_over = ue.get("vram_over_subscription")
    if vram_over is True and (ue.get("memory_budget") or {}).get("local_budget_mb"):
        vrule = get_rule("vram_budget_pressure")
        budget = ue.get("memory_budget") or {}
        excerpt = ue.get("vram_over_detail") or "显存统计超出预算"
        _merge_entry({
            "rule_id": "vram_budget_pressure",
            "category": vrule["category"],
            "title": vrule["title"] if budget.get("local_budget_mb") else "显存用量超过日志报告的专用容量，未获取本地预算",
            "evidence_level": vrule["evidence_level"],
            "weight": vrule["weight"],
            "source_link_key": vrule["source_link_key"],
            "count": 1,
            "first_seen_utc": budget.get("captured_at_utc"),
            "last_seen_utc": budget.get("captured_at_utc"),
            "sources": [{
                "source_type": "ue_log",
                "source_label": "UE 日志显存预算统计",
                "source_path": "",
            }],
            "excerpts": [excerpt],
        }, "ue_log")

    signatures_out: list[dict[str, Any]] = []
    for rid in sorted(merged.keys()):
        m = merged[rid]
        m["source_types"] = sorted(m["source_types"])
        # Corroborated if 2+ independent source types OR >=3 occurrences at distinct/repeated times.
        m["corroborated"] = len(m["source_types"]) >= 2 or m["total_count"] >= 3
        m["source_link_url"] = (lnk.get(m["source_link_key"] or "") or {}).get("url") if isinstance(lnk.get(m["source_link_key"] or ""), dict) else None
        signatures_out.append(m)

    # Sort signatures by category order then weight desc then count desc.
    cat_rank = {c: i for i, c in enumerate(CATEGORY_ORDER)}
    signatures_out.sort(key=lambda x: (cat_rank.get(x["category"], 99), -x["weight"], -x["total_count"], x["rule_id"]))

    # Keep every hit on its own source and time. Global rule timestamps may come
    # from a different source, and a single crash can carry multiple signatures.
    timeline_candidates: list[dict[str, Any]] = []
    incident_records: list[dict] = []

    def record(item: dict, kind: str, summary: str, *, game: bool = True, **extra: Any) -> None:
        ids = item.get("matched_rule_ids") or []
        when = item.get("occurred_at_utc") or item.get("time_utc")
        timed = {"time_utc": when, "kind": kind, "matched_rule_ids": ids,
                 "time_estimated": bool(item.get("time_estimated"))}
        incident_records.append({**timed, "game": game, **extra})
        if when:
            timeline_candidates.append({**timed, "summary": summary,
                                        "signature_rule_id": ids[0] if len(ids) == 1 else None})

    for c in (crc.get("contexts") or []):
        summary = f"CrashContext（{c.get('crash_type') or 'Unknown'}）"
        if c.get("error_summary"):
            summary += "：" + str(c["error_summary"])[:90]
        record(c, "crash_context", summary, rhi=c.get("rhi"))
    for r in (wer.get("reports") or []):
        summary = f"WER {r.get('event_type') or ''}".strip()
        if r.get("app_name"):
            summary += f"（{r['app_name']}）"
        if r.get("livekernel_code"):
            summary += f" 代码 {r['livekernel_code']}"
        elif r.get("exception_code"):
            summary += f" 异常码 {r['exception_code']}"
        record(r, "wer", summary, game=str(r.get("event_type")).lower() != "livekernelevent")
    for e in (ev.get("events") or []):
        record(e, "kernel_power_41" if e.get("context_only") else "event_log",
               str(e.get("summary") or "")[:140], game=e.get("kind") in ("app_error", "wer_event", "app_hang"))

    sessions = ue.get("sessions") or []
    for session in sessions:
        for hit in session["occurrences"]:
            titles = [merged[rid]["title"] for rid in hit["matched_rule_ids"] if rid in merged]
            record(hit, "ue_log", "游戏日志记录了" + "、".join(titles), log_id=session["log_id"])
    if not sessions:  # Compatibility for already-parsed UE input.
        for sig in ue.get("signatures") or []:
            record({"time_utc": sig.get("last_seen_utc") or sig.get("first_seen_utc"),
                    "matched_rule_ids": [sig.get("rule_id")]}, "ue_log", str(sig.get("title") or ""))
    if "vram_budget_pressure" in merged:
        budget = ue.get("memory_budget") or {}
        record({"time_utc": budget.get("captured_at_utc"), "time_estimated": budget.get("time_estimated"),
                "matched_rule_ids": ["vram_budget_pressure"]}, "ue_log",
               merged["vram_budget_pressure"]["title"], game=False)

    # Deduplicate near-identical timeline entries (same second + kind + rule).
    seen_tl: set[tuple[str, str, str]] = set()
    unique_tl: list[dict[str, Any]] = []
    for item in timeline_candidates:
        dt = _parse_iso_utc(item["time_utc"])
        if not dt:
            continue
        sec_key = dt.strftime("%Y-%m-%dT%H:%M:%S")
        key = (sec_key, item["kind"], str(item.get("matched_rule_ids") or ""))
        if key in seen_tl:
            continue
        seen_tl.add(key)
        item["time_utc"] = dt.isoformat(timespec="seconds")
        unique_tl.append(item)

    unique_tl.sort(key=lambda x: x["time_utc"])

    # Bound clusters against their start so repeated noise cannot bridge incidents.
    clusters: list[dict[str, Any]] = []
    win_delta = timedelta(minutes=max(1, int(window_minutes)))
    cur_cluster: list[dict[str, Any]] = []
    first_dt: datetime | None = None

    def _flush_cluster(items: list[dict[str, Any]]) -> None:
        if not items:
            return
        source_kinds = sorted({i["kind"] for i in items if i["kind"] != "kernel_power_41"})
        clusters.append({
            "start_utc": items[0]["time_utc"],
            "end_utc": items[-1]["time_utc"],
            "event_count": len(items),
            "source_kinds": source_kinds,
            "cross_source": len(source_kinds) >= 2,
        })

    for item in unique_tl:
        dt = _parse_iso_utc(item["time_utc"])
        if first_dt is None or (dt - first_dt) > win_delta:
            _flush_cluster(cur_cluster)
            cur_cluster = []
            first_dt = dt
        cur_cluster.append(item)
    _flush_cluster(cur_cluster)

    # Most recent crash cluster (exclude pure kernel_power_41 clusters from anchor if other clusters exist).
    non_kp_clusters = [c for c in clusters if any(sk != "kernel_power_41" for sk in c["source_kinds"])]
    anchor_cluster = non_kp_clusters[-1] if non_kp_clusters else (clusters[-1] if clusters else None)

    timeline_out = unique_tl[-24:]

    # 3) Driver comparison & static cross-reference.
    gpu_info = snap.get("gpu") or {}
    # Adapter runtime info: prefer UE log LogD3D12RHI; fall back to CrashContext RHI fields (very useful when logs are encoded).
    ad_info = ue.get("adapter_info") or None
    rhi_summary = crc.get("rhi_summary") or {}
    latest_rhi = rhi_summary.get("latest_rhi") or {}
    if latest_rhi:
        if not ad_info:
            ad_info = {
                "name": latest_rhi.get("adapter_name"),
                "dedicated_vram_mb": None,
                "shared_memory_mb": None,
                "driver_version_unified": latest_rhi.get("driver_version_user"),
                "driver_version_internal": latest_rhi.get("driver_version_internal"),
                "driver_build_date": latest_rhi.get("driver_build_date"),
                "source": "crash_context_RHI_fields",
                "note": "来自 CrashContext 的 RHI.* 字段（崩溃当时记录的适配器与驱动版本，非当前实时状态）；专用显存字段未在 RHI 字段提供，故保持空值",
            }
        else:
            # Merge missing fields from CrashContext RHI
            ad_info = dict(ad_info)
            # Do not attach the driver of a different device or historical session.
            if (not ad_info.get("driver_version_internal") and not ad_info.get("driver_version_unified")
                    and latest_rhi.get("driver_version_internal") and latest_rhi.get("adapter_name")
                    and gpu_model(str(ad_info.get("name") or ""))[0] == gpu_model(str(latest_rhi["adapter_name"]))[0]):
                ad_info["driver_version_internal"] = latest_rhi.get("driver_version_internal")
            if not ad_info.get("name") and latest_rhi.get("adapter_name"):
                ad_info["name"] = latest_rhi.get("adapter_name")

    physical = [a for a in gpu_info.get("adapters") or [] if isinstance(a, dict)
                and a.get("gpu_kind") not in ("virtual_remote", "basic_display")]
    model = gpu_model(str((ad_info or {}).get("name") or ""))[0]
    if model:
        physical = [a for a in physical if gpu_model(str(a.get("name") or ""))[0] == model]
    wmi_drv = physical[0].get("driver_version") if len(physical) == 1 else None
    drv_cmp = compare_driver_versions(
        (ad_info or {}).get("driver_version_internal"),
        (ad_info or {}).get("driver_version_unified"),
        wmi_drv,
    )

    if ad_info and len(physical) != 1:
        drv_cmp["note"] = "无法将日志与当前某一张显卡唯一对应，未判断驱动是否变更。"

    # 4) Symptom hint structured tags & official known issues matching.
    hint_tags_list = map_symptom_hint(symptom_hint)
    hint_tags = {t["tag"] for t in hint_tags_list}

    excerpts_blob_parts: list[str] = []
    for s in signatures_out:
        for ex in s.get("excerpts") or []:
            excerpts_blob_parts.append(str(ex))
    for c in (crc.get("contexts") or []):
        if c.get("error_summary"):
            excerpts_blob_parts.append(str(c["error_summary"]))
    excerpts_text = "\n".join(excerpts_blob_parts)

    detected_ver = (
        crc.get("build_version")
        or crc.get("engine_version")
        or ue.get("build_version")
        or ue.get("engine_version")
        or None
    )

    official_matches = _collect_official_matches(
        official_issues or [],
        lnk,
        excerpts_text,
        symptom_hint,
        hint_tags,
        detected_ver,
    )

    sources_summary = {
        "ue_logs": {
            "available": bool(ue.get("available")),
            "files_scanned": ue.get("log_files_scanned", 0),
            "files_with_crash": ue.get("log_files_with_crash", 0),
            "status": ue.get("status"),
            "obfuscated_log_observed": bool(ue.get("obfuscated_log_observed")),
            "obfuscated_line_ratio": ue.get("obfuscated_line_ratio", 0.0),
            "window_days": None,
        },
        "crash_contexts": {
            "available": bool(crc.get("available")),
            "context_count": crc.get("context_count", 0),
            "rejected_unsafe_xml": crc.get("rejected_unsafe_xml", 0),
            "dumps_metadata_count": (crc.get("dumps") or {}).get("count", 0),
        },
        "wer": {
            "available": bool(wer.get("available")),
            "status": wer.get("status"),
            "reports_scanned": wer.get("reports_scanned", 0),
            "relevant_reports": wer.get("kept_count", 0),
            "appcrash_count": wer.get("appcrash_count", 0),
            "apphang_count": wer.get("apphang_count", 0),
            "livekernel_count": wer.get("livekernel_count", 0),
            "filtered_unrelated_count": wer.get("filtered_unrelated_count", 0),
            "permission_denied_count": (wer.get("scan_stats") or {}).get("permission_denied_count", 0),
        },
        "event_log": {
            "query_ok": bool(ev.get("query_ok")),
            "window_days": ev.get("window_days", 7),
            "events_scanned_raw": ev.get("events_scanned_raw", 0),
            "relevant_events": ev.get("kept_count", 0),
            "filtered_unrelated_count": ev.get("filtered_unrelated_count", 0),
            "kernel_power_41_count": ev.get("kernel_power_41_count", 0),
        },
    }

    has_crash_signatures = len(signatures_out) > 0
    # Note: kernel_power_41 alone is NOT crash signature evidence (it has no signature rule entries).

    return {
        "evidence_available": has_crash_signatures,
        "corroborated_signature_count": sum(1 for s in signatures_out if s["corroborated"]),
        "window_minutes": int(window_minutes),
        "sources_summary": sources_summary,
        "signatures": signatures_out,
        "adapter_runtime_info": ad_info if ad_info else None,
        "memory_budget": ue.get("memory_budget"),
        "vram_over_subscription": vram_over,
        "driver_comparison": drv_cmp,
        "driver_changed_since_log": drv_cmp.get("driver_changed_since_log"),
        "timeline": timeline_out,
        "incident_records": incident_records,
        "ue_sessions": [{k: s[k] for k in ("log_id", "adapter_info", "budget_samples")} for s in sessions],
        "clusters": clusters[-8:],
        "latest_relevant_event_utc": anchor_cluster["end_utc"] if anchor_cluster else None,
        "official_issue_matches": official_matches,
        "symptom_hints_matched": hint_tags_list,
        "dumps_metadata": crc.get("dumps") or {"count": 0, "total_mb": 0, "latest_mtime_utc": None},
        "context_excerpts_summary": [
            {
                "crash_type": c.get("crash_type"),
                "occurred_at_utc": c.get("occurred_at_utc"),
                "time_estimated": bool(c.get("time_estimated")),
                "matched_rule_ids": c.get("matched_rule_ids") or [],
                "error_summary": c.get("error_summary"),
                "top_modules": c.get("top_modules") or [],
                "seconds_since_start": c.get("seconds_since_start"),
                "rhi": c.get("rhi"),
                "memory_stats": c.get("memory_stats"),
            }
            for c in (crc.get("contexts") or [])[:8]
        ],
        "crash_context_insights": {
            "context_count": crc.get("context_count", 0),
            "occurred_range": crc.get("occurred_range"),
            "engine_version": crc.get("engine_version"),
            "build_version": crc.get("build_version"),
            "rhi_summary": rhi_summary if rhi_summary else None,
            "aggregates": crc.get("aggregates") or {},
            "obfuscation_note": ue.get("obfuscation_note"),
        },
        "privacy_and_time_notes": [
            "日志行首时间戳为本地时间（无时区后缀），已按本机当前时区解释为 UTC；WER EventTime 与事件日志 TimeCreated 按 UTC/FILETIME 精确转换；CrashDateTime 为本地时间字符串，与 TimeOfCrash 互证",
            "CrashContext.runtime-xml 仅白名单提取，CommandLine/UserName/LoginId/EpicAccountId/MachineId/GameData/PaperSDK.User.OpenID 等已在解析层忽略；.dmp 只统计元数据不读取二进制",
            "反作弊应用/模块相关报告与事件已直接丢弃；无关第三方软件崩溃只计入整数计数，不输出其名称或路径",
        ],
    }
