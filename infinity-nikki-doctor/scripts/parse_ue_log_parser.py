"""Pure parser for UE log windows (`LogD3D12RHI` info, memory budgets, crash signatures).

Zero I/O: consumes raw byte windows produced by `collect_log_source_scan.py` and returns
JSON-serializable structured dicts. Never mutates input dicts.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any

from scripts.parse_signature_rules import (
    build_source_signatures,
    find_rules_in_text,
)

MAX_LINE_CHARS = 2000

_UE_TS_RE = re.compile(r"\[(\d{4})\.(\d{1,2})\.(\d{1,2})-(\d{1,2})\.(\d{1,2})\.(\d{1,2}):(\d{1,3})\]")
_ISO_TS_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?\b")
_ADAPTER_RE = re.compile(r"Found D3D12 adapter\s+(\d+)\s*:\s*(.+?)(?=\s*\((?!R\)|TM\))|$)", re.IGNORECASE)
_CHOSEN_RE = re.compile(r"LogD3D12RHI:\s*Chosen D3D12 Adapter Id\s*[:=]\s*(\d{1,3})\b", re.I)
_VRAM_RE = re.compile(r"Adapter has ([\d,]+)\s*MB of dedicated video memory", re.IGNORECASE)
_SHARED_VRAM_RE = re.compile(r"and ([\d,]+)\s*MB of shared system memory", re.IGNORECASE)
_DRV_VER_RE = re.compile(
    r"Driver Version:\s*([0-9.]+)(?:\s*\(\s*internal:\s*([0-9.]+)\s*,\s*unified:\s*([0-9.]+)\s*\))?",
    re.IGNORECASE,
)
_DRV_DATE_RE = re.compile(
    r"Driver Date:\s*(?:(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})-(\d{1,2})-(\d{4}))"
)
_LOCAL_USED_RE = re.compile(r"Local Used:[\s\\t]*([\d,]+(?:\.\d+)?)\s*MB", re.IGNORECASE)
_LOCAL_BUDGET_RE = re.compile(r"Local Budget:[\s\\t]*([\d,]+(?:\.\d+)?)\s*MB", re.IGNORECASE)
_SYSTEM_USED_RE = re.compile(r"System Used:[\s\\t]*([\d,]+(?:\.\d+)?)\s*MB", re.IGNORECASE)
_SYSTEM_BUDGET_RE = re.compile(r"System Budget:[\s\\t]*([\d,]+(?:\.\d+)?)\s*MB", re.IGNORECASE)
_ENGINE_VER_RE = re.compile(r"(?:Engine Version|Engine version)\s*[:=]\s*([0-9]+\.[0-9]+(?:\.[0-9]+){0,2})", re.IGNORECASE)
_BUILD_RE = re.compile(r"LogInit:\s*Build:\s*([A-Za-z0-9+._-]{3,60})")
_XYP_OBFUSC_RE = re.compile(r"^\s*_XYP_[A-Za-z0-9+/=_\-]{24,}\s*$")


def decode_text_bytes(raw: bytes) -> tuple[str, bool]:
    """Decode byte chunk to text. Returns (text, is_utf16). Handles BOM and NUL heuristic."""
    b = raw or b""
    if not b:
        return "", False
    if b.startswith(b"\xff\xfe"):
        return b[2:].decode("utf-16-le", errors="replace").replace("\x00", ""), True
    if b.startswith(b"\xfe\xff"):
        return b[2:].decode("utf-16-be", errors="replace").replace("\x00", ""), True
    if b.startswith(b"\xef\xbb\xbf"):
        return b[3:].decode("utf-8", errors="replace").replace("\x00", ""), False
    sample = b[:400]
    if sample.count(b"\x00") > len(sample) // 5:
        # UTF-16LE without BOM; ensure even byte alignment.
        even_b = b[: len(b) - (len(b) % 2)]
        return even_b.decode("utf-16-le", errors="replace").replace("\x00", ""), True
    return b.decode("utf-8", errors="replace").replace("\x00", ""), False


def decode_window_text(head_raw: bytes, tail_raw: bytes, noncontiguous: bool) -> tuple[str, bool]:
    head_text, is_u16 = decode_text_bytes(head_raw or b"")
    if tail_raw:
        if is_u16:
            tb = tail_raw[: len(tail_raw) - (len(tail_raw) % 2)]
            tail_text = tb.decode("utf-16-le", errors="replace").replace("\x00", "")
        else:
            tail_text = tail_raw.decode("utf-8", errors="replace").replace("\x00", "")
    else:
        tail_text = ""
    joiner = "\n[...中段日志按有界窗口策略省略...]\n" if noncontiguous else "\n"
    return head_text + joiner + tail_text, is_u16


def parse_log_timestamp(line: str, fallback_iso: str | None) -> tuple[str | None, bool]:
    """Extract timestamp to UTC ISO-8601 string. Returns (iso_str, timestamp_estimated).

    UE bracket timestamps have no timezone suffix; they are interpreted in the local timezone
    via `datetime(...).astimezone(timezone.utc)`.
    """
    m = _UE_TS_RE.search(line)
    try:
        if m:
            y, mo, d, h, mi, s, ms = (int(g) for g in m.groups())
            dt = datetime(y, mo, d, h, mi, s, min(ms, 999) * 1000).astimezone(timezone.utc)
            return dt.isoformat(timespec="seconds"), False
        m2 = _ISO_TS_RE.search(line)
        if m2:
            dt = datetime.fromisoformat(m2[0].replace("Z", "+00:00")).astimezone(timezone.utc)
            return dt.isoformat(timespec="seconds"), False
    except (ValueError, OverflowError, OSError):
        pass
    return fallback_iso, True


def _to_float_mb(raw: str) -> float | None:
    try:
        value = float(raw.replace(",", ""))
        return round(value, 2) if math.isfinite(value) else None
    except ValueError:
        return None


def _to_int(raw: str) -> int | None:
    try:
        return int(raw.replace(",", "").strip())
    except ValueError:
        return None


def _clean_excerpt_line(line: str) -> str:
    s = line.strip()
    # Strip leading UE timestamp & frame index for compactness while keeping log category.
    s = re.sub(r"^\[\d{4}\.\d{1,2}\.\d{1,2}-\d{1,2}\.\d{1,2}\.\d{1,2}:\d{1,3}\](?:\[\s*\d+\])?\s*", "", s)
    if len(s) > 300:
        s = s[:297] + "..."
    return s


def _same_sample(budget: dict, ts: str | None, estimated: bool) -> bool:
    """UE emits the fields on consecutive lines, sometimes across a second boundary."""
    if estimated or budget["time_estimated"]:
        return estimated == budget["time_estimated"]
    t0 = datetime.fromisoformat(budget["captured_at_utc"])
    return 0 <= (datetime.fromisoformat(ts) - t0).total_seconds() <= 1


def parse_ue_logs(raw_scan: dict[str, Any] | None) -> dict[str, Any]:
    """Parse raw log windows into adapter runtime info, budget pressure, and signatures."""
    raw = raw_scan or {}
    logs = raw.get("logs") or []
    stats_in = raw.get("stats") or {}

    raw_hits: list[dict[str, Any]] = []
    sessions: list[dict] = []

    log_files_with_crash = 0
    all_ts: list[str] = []
    files_processed = 0
    total_nonempty_lines = 0
    obfuscated_lines = 0

    for log_id, log_item in enumerate(logs):
        # An adapter or a budget from another launch cannot describe this file.
        adapter_name = dedicated_vram_mb = shared_mem_mb = None
        drv_unified = drv_internal = drv_date = None
        engine_version = build_version = None
        samples: list[dict] = []
        occurrences: dict[tuple[str | None, bool], list[str]] = {}
        last_budget_line = -2
        detected: dict[str, set[str]] = {}
        chosen: set[tuple[str, str | None]] = set()
        primary_adapter = True
        files_processed += 1
        head_raw = log_item.get("head_raw") or b""
        tail_raw = log_item.get("tail_raw") or b""
        noncontig = bool(log_item.get("window_noncontiguous"))
        text, _ = decode_window_text(head_raw, tail_raw, noncontig)
        fallback_ts = log_item.get("mtime_utc") or None
        path_str = str(log_item.get("path") or "")
        source_kind = str(log_item.get("source_kind") or "ue_log")

        lines = text.splitlines()
        file_had_crash = False
        local_ts_values: list[str] = []

        for line_no, raw_line in enumerate(lines):
            if not raw_line or not raw_line.strip():
                continue
            line = raw_line[:MAX_LINE_CHARS]
            total_nonempty_lines += 1
            if _XYP_OBFUSC_RE.match(raw_line.strip()):
                obfuscated_lines += 1
                continue

            # Adapter / driver / VRAM metadata lines (fast prefix filter first).
            if "LogD3D12RHI" in line or "D3D12 adapter" in line or "Driver Version" in line:
                ma = _ADAPTER_RE.search(line)
                if ma:
                    idx_str, name = ma.group(1), ma.group(2).strip()
                    if len(idx_str) <= 3:
                        detected.setdefault(idx_str, set()).add(name[:120])
                    primary_adapter = idx_str == "0"
                    if primary_adapter and adapter_name is None:
                        adapter_name = name[:120]
                selection = _CHOSEN_RE.search(line)
                if selection and len(chosen) < 2:
                    chosen.add((selection[1], parse_log_timestamp(line, None)[0]))
                mv = _VRAM_RE.search(line)
                if primary_adapter and mv and dedicated_vram_mb is None:
                    dedicated_vram_mb = _to_int(mv.group(1))
                ms = _SHARED_VRAM_RE.search(line)
                if primary_adapter and ms and shared_mem_mb is None:
                    shared_mem_mb = _to_int(ms.group(1))
                md = _DRV_VER_RE.search(line)
                if primary_adapter and md:
                    if not drv_unified:
                        drv_unified = md.group(1)
                    if not drv_internal and md.group(2):
                        drv_internal = md.group(2)
                    if not drv_unified and md.group(3):
                        drv_unified = md.group(3)
                mdate = _DRV_DATE_RE.search(line)
                if primary_adapter and mdate and not drv_date:
                    if mdate.group(1):
                        y, mo, d = int(mdate.group(1)), int(mdate.group(2)), int(mdate.group(3))
                    else:
                        mo, d, y = int(mdate.group(4)), int(mdate.group(5)), int(mdate.group(6))
                    try:
                        drv_date = datetime(y, mo, d).date().isoformat()
                    except ValueError:
                        pass

            if engine_version is None and "Engine Version" in line:
                me = _ENGINE_VER_RE.search(line)
                if me:
                    engine_version = me.group(1)[:30]
            if build_version is None and "LogInit:" in line and "Build:" in line:
                mb = _BUILD_RE.search(line)
                if mb:
                    build_version = mb.group(1)

            if "MB" in line and ("Used:" in line or "Budget:" in line):
                fields = {"local_used_mb": _LOCAL_USED_RE, "local_budget_mb": _LOCAL_BUDGET_RE,
                          "system_used_mb": _SYSTEM_USED_RE, "system_budget_mb": _SYSTEM_BUDGET_RE}
                values = {key: _to_float_mb(m[1]) for key, regex in fields.items() if (m := regex.search(line))}
                if values:
                    ts_b, estimated = parse_log_timestamp(line, fallback_ts)
                    if (line_no != last_budget_line + 1 or not _same_sample(samples[-1], ts_b, estimated)
                            or any(samples[-1].get(k) is not None for k in values)):
                        samples.append(dict.fromkeys(fields) | {"captured_at_utc": ts_b, "time_estimated": estimated})
                    samples[-1].update(values)
                    last_budget_line = line_no

            # Signature matching only on non-budget lines (budget lines already captured above).
            rules = find_rules_in_text(line)
            if rules:
                ts, estimated = parse_log_timestamp(line, fallback_ts)
                ids = occurrences.setdefault((ts, estimated), [])
                if ts:
                    local_ts_values.append(ts)
                excerpt = _clean_excerpt_line(line)
                for r in rules:
                    if r["rule_id"] not in ids:
                        ids.append(r["rule_id"])
                    raw_hits.append({
                        "rule": r,
                        "excerpt": excerpt,
                        "ts_utc": ts,
                        "source_path": path_str,
                        "source_label": f"UE 日志（{source_kind}）",
                        "source_type": "ue_log",
                    })
                if any(r["category"] in ("gpu_crash", "cache_corruption", "resource_exhaustion", "init_failure") for r in rules):
                    file_had_crash = True

        if local_ts_values:
            all_ts.extend(local_ts_values)
        if file_had_crash:
            log_files_with_crash += 1
        adapter = None
        if adapter_name or dedicated_vram_mb or drv_unified or drv_internal:
            adapter = {
                "name": adapter_name, "dedicated_vram_mb": dedicated_vram_mb,
                "shared_memory_mb": shared_mem_mb, "driver_version_unified": drv_unified,
                "driver_version_internal": drv_internal, "driver_build_date": drv_date,
                "source": "ue_log_LogD3D12RHI",
                "note": "UE 启动段记录的适配器与显存。驱动日期指构建日期，不能据此确定安装时间。",
            }
        # Enumeration order does not say which adapter UE actually selected.
        # A file modification time cannot date that choice or the session end.
        selected = None
        if len(chosen) == 1:
            index, at = next(iter(chosen))
            names = detected.get(index, set())
            if at and len(names) == 1:
                last = next((when for line in reversed(lines)
                             if (when := parse_log_timestamp(line[:MAX_LINE_CHARS], None)[0])), None)
                if last and at <= last:
                    selected = {"name": next(iter(names)), "at": at, "last": last}
        sessions.append({
            **({"chosen_adapter": selected} if selected else {}),
            "log_id": log_id, "adapter_info": adapter, "budget_samples": samples[-64:],
            "last_seen_utc": max(local_ts_values, default=None)
                             or (samples[-1].get("captured_at_utc") if samples else None) or fallback_ts,
            "occurrences": [
                {"time_utc": ts, "time_estimated": estimated, "matched_rule_ids": ids}
                for (ts, estimated), ids in list(occurrences.items())[-128:]
            ],
            "engine_version": engine_version, "build_version": build_version,
        })

    signatures = build_source_signatures(raw_hits)
    latest = max(sessions, key=lambda s: (bool(s["occurrences"]), s["last_seen_utc"] or ""), default={})
    adapter_info = latest.get("adapter_info")
    dedicated_vram_mb = (adapter_info or {}).get("dedicated_vram_mb")
    budget = (latest.get("budget_samples") or [{}])[-1]

    # Structured VRAM over-subscription inference (only when numeric data exists).
    vram_over_subscription: bool | None = None
    vram_over_detail: str | None = None
    lu_mb = budget.get("local_used_mb")
    lb_mb = budget.get("local_budget_mb")
    if lu_mb is not None and lb_mb is not None and lb_mb > 0:
        if lu_mb > lb_mb * 1.05:
            vram_over_subscription = True
            vram_over_detail = f"日志显存统计 Local Used 约 {lu_mb:.0f} MB，超出 Local Budget 约 {lb_mb:.0f} MB（约 {lu_mb / lb_mb:.2f} 倍）"
        else:
            vram_over_subscription = False
    elif lu_mb is not None and dedicated_vram_mb is not None and dedicated_vram_mb > 0:
        if lu_mb > dedicated_vram_mb * 1.15:
            vram_over_subscription = True
            vram_over_detail = f"日志显存统计 Local Used 约 {lu_mb:.0f} MB，超出日志报告的专用显存约 {dedicated_vram_mb} MB"
        else:
            vram_over_subscription = False

    obfuscated_ratio = round(obfuscated_lines / total_nonempty_lines, 3) if total_nonempty_lines >= 20 else 0.0
    obfuscated_observed = obfuscated_ratio >= 0.3

    return {
        "available": files_processed > 0,
        "status": raw.get("status") or ("ok" if files_processed > 0 else "not_found"),
        "log_files_scanned": files_processed,
        "log_files_with_crash": log_files_with_crash,
        "obfuscated_log_observed": obfuscated_observed,
        "obfuscated_line_ratio": obfuscated_ratio,
        "obfuscation_note": (
            "检测到运行日志主体为 _XYP_ 编码块（本作该构建的非明文日志封装）。本工具遵守只读与合规边界，"
            "不逆向或解密游戏私有日志封装；崩溃归因将以 CrashContext 结构化上下文、WER、事件日志与官方口径为主，"
            "仅由日志明文匹配驱动的假设保持低置信。"
            if obfuscated_observed else None
        ),
        "scan_stats": {
            "candidate_log_files": stats_in.get("candidate_log_files", 0),
            "bytes_read": stats_in.get("bytes_read", 0),
            "skipped_links": stats_in.get("skipped_links", 0),
            "skipped_protected": stats_in.get("skipped_protected", 0),
            "errors_count": stats_in.get("errors_count", 0),
            "truncated_by_budget": bool(stats_in.get("truncated_by_budget")),
        },
        "adapter_info": adapter_info,
        "memory_budget": budget if any(v is not None for k, v in budget.items() if k != "captured_at_utc") else None,
        "vram_over_subscription": vram_over_subscription,
        "vram_over_detail": vram_over_detail,
        "engine_version": latest.get("engine_version"),
        "build_version": latest.get("build_version"),
        "sessions": sessions,
        "signatures": signatures,
        "log_time_range": {
            "start_utc": min(all_ts) if all_ts else None,
            "end_utc": max(all_ts) if all_ts else None,
        } if all_ts else None,
    }
