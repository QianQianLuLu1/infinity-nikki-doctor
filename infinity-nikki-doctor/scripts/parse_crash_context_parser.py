"""Pure parser for UE `CrashContext.runtime-xml` (strict allowlist) and dump metadata.

Privacy & security hardening (verified against real PC CrashContext files):
- Rejects XML containing `<!DOCTYPE` or `<!ENTITY` (prevents XXE / entity expansion attacks).
- Uses stdlib `xml.etree.ElementTree` only (never resolves external entities/URLs).
- Extracts ONLY explicitly listed safe tags (ErrorMessage, CrashType, TimeOfCrash, CrashDateTime,
  EngineVersion, BuildVersion, GPU brand, RHI.Adapter/Driver/FeatureLevel/flags, MemoryStats numeric
  counters) plus module names from CallStack / PCallStack / crashed Thread.
- NEVER reads or stores CommandLine, UserName, SessionUserName, LoginId, EpicAccountId, MachineId,
  HostName, GameData, PaperSDK.User.*, __sentry, ExecutionGuid/CrashGUID, EngineBuildUrl/ProjectBuildUrl,
  UserDescription, or GameSessionID — allowlist ignores them at the parser layer, before any redactor.
- `.dmp` items are pure metadata dicts from collector; this module never opens them.

Zero file/network/subprocess I/O and never mutates inputs.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

from scripts.parse_signature_rules import (
    GPU_DRIVER_MODULE_RE,
    build_source_signatures,
    find_rules_in_text,
    get_rule,
)
from scripts.parse_ue_log_parser import decode_text_bytes

_SAFE_SCALAR_TAGS: dict[str, int] = {
    "CrashType": 60,
    "ErrorMessage": 800,
    "TimeOfCrash": 60,
    "CrashDateTime": 40,
    "EngineVersion": 120,
    "BuildVersion": 120,
    "MiscPrimaryGPUBrand": 120,
    "Misc.PrimaryGPUBrand": 120,
    "ExecutableName": 64,
    "SecondsSinceStart": 20,
    "IsEnsure": 10,
    "IsStall": 10,
    "IsAssert": 10,
    "MemoryStats.TotalPhysicalGB": 20,
    "MemoryStats.AvailablePhysical": 30,
    "MemoryStats.UsedPhysical": 30,
    "MemoryStats.PeakUsedPhysical": 30,
    "MemoryStats.bIsOOM": 10,
    "MemoryStats.OOMAllocationSize": 30,
    "RHI.RHIName": 20,
    "RHI.AdapterName": 120,
    "RHI.UserDriverVersion": 40,
    "RHI.InternalDriverVersion": 40,
    "RHI.DriverDate": 40,
    "RHI.FeatureLevel": 20,
    "RHI.GPUVendor": 30,
    "RHI.DeviceId": 20,
    "RHI.IntegratedGPU": 10,
    "RHI.DREDHasBreadcrumbData": 10,
    "RHI.DREDHasPageFaultData": 10,
}

_NT_TICKS_EPOCH_DIFF = 116444736000000000
_UNIX_EPOCH_DIFF_SEC = 11644473600

# Token extractors for module names in both 'Module!offset' and UE 'Module 0xbase + offset' formats.
_MOD_BANG_RE = re.compile(r"([A-Za-z0-9_.\-]{2,72}?\.(?:dll|exe|sys))\s*[!@]|\b([A-Za-z][A-Za-z0-9_\-]{2,60})!", re.IGNORECASE)
_MOD_ADDR_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_.\-]{1,70}?)\s+0x[0-9a-fA-F]+", re.MULTILINE)
_MOD_NAME_SAFE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.\-]{1,70}$")


def _is_real_module_token(token: str) -> bool:
    if not token or not _MOD_NAME_SAFE_RE.match(token):
        return False
    if "/" in token or "\\" in token:
        return False
    # Reject pure hex / numeric offset tokens accidentally captured as identifiers (e.g. de918e, d4f1).
    if re.fullmatch(r"(?:0x)?[0-9a-fA-F]+", token):
        # Require at least one letter outside hex set (like K,R,N,G,S,h,i,p) or '.dll/.exe'
        if not re.search(r"[g-zG-Z]", token) and "." not in token:
            return False
    return True


def _extract_module_names(*sources: str, limit: int = 10) -> list[str]:
    """Extract module basenames from CallStack / PCallStack / Thread strings (never paths)."""
    out: list[str] = []
    for text in sources:
        if not text:
            continue
        for m in _MOD_BANG_RE.finditer(text[:300_000]):
            token = (m.group(1) or m.group(2) or "").strip()
            if _is_real_module_token(token) and token not in out:
                out.append(token)
                if len(out) >= limit:
                    return out
        for m in _MOD_ADDR_RE.finditer(text[:300_000]):
            token = (m.group(1) or "").strip()
            if _is_real_module_token(token) and token not in out:
                out.append(token)
                if len(out) >= limit:
                    return out
    return out


def parse_time_of_crash(value: Any, fallback_iso: str | None = None) -> str | None:
    """Convert TimeOfCrash / CrashDateTime to UTC ISO.

    Supports: NT FILETIME ticks, 1601-sec epoch, Unix seconds, ISO strings,
    UE local `YYYYMMDD-HHMMSS` (interpreted in local timezone) and `YYYY.MM.DD-HH.MM.SS`.
    """
    if value is None:
        return fallback_iso
    s = str(value).strip()
    if not s:
        return fallback_iso

    num_match = re.fullmatch(r"(\d+)(?:\.(\d+))?", s)
    if num_match:
        try:
            n = float(s)
            if 1e14 < n < 1e18:
                unix_sec = (n - _NT_TICKS_EPOCH_DIFF) / 10_000_000.0
            elif 3e9 < n < 1e11:
                unix_sec = n - _UNIX_EPOCH_DIFF_SEC
            elif 1e9 <= n <= 3e9:
                unix_sec = n
            else:
                return fallback_iso
            dt = datetime.fromtimestamp(unix_sec, tz=timezone.utc)
            if 2000 <= dt.year <= 2100:
                return dt.isoformat(timespec="seconds")
            return fallback_iso
        except (ValueError, OverflowError, OSError):
            return fallback_iso

    # UE CrashDateTime format YYYYMMDD-HHMMSS (local time, no timezone suffix).
    m_compact = re.fullmatch(r"(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})", s)
    if m_compact:
        try:
            y, mo, d, h, mi, sec = (int(g) for g in m_compact.groups())
            dt = datetime(y, mo, d, h, mi, sec).astimezone(timezone.utc)
            return dt.isoformat(timespec="seconds")
        except (ValueError, OverflowError, OSError):
            return fallback_iso

    try:
        iso_s = s.replace("Z", "+00:00")
        if re.match(r"^\d{4}\.\d{1,2}\.\d{1,2}-", iso_s):
            m = re.match(r"^(\d{4})\.(\d{1,2})\.(\d{1,2})-(\d{1,2})\.(\d{1,2})\.(\d{1,2})", iso_s)
            if m:
                y, mo, d, h, mi, sec = (int(g) for g in m.groups())
                dt = datetime(y, mo, d, h, mi, sec).astimezone(timezone.utc)
                return dt.isoformat(timespec="seconds")
        dt2 = datetime.fromisoformat(iso_s)
        dt2 = dt2.astimezone(timezone.utc) if dt2.tzinfo is not None else dt2.astimezone(timezone.utc)
        return dt2.isoformat(timespec="seconds")
    except (ValueError, OverflowError, OSError):
        return fallback_iso


def _parse_driver_date_mdy(value: str | None) -> str | None:
    if not value:
        return None
    m = re.search(r"(?:(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})-(\d{1,2})-(\d{4}))", value)
    if not m:
        return None
    try:
        if m.group(1):
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            mo, d, y = int(m.group(4)), int(m.group(5)), int(m.group(6))
        return datetime(y, mo, d).date().isoformat()
    except ValueError:
        return None


def _to_bool_flag(val: str | None) -> bool | None:
    if val is None:
        return None
    s = val.strip().lower()
    if s in ("1", "true", "yes"):
        return True
    if s in ("0", "false", "no"):
        return False
    return None


def _to_int_val(val: str | None) -> int | None:
    if val is None:
        return None
    try:
        return int(float(val.strip()))
    except ValueError:
        return None


def _to_float_val(val: str | None) -> float | None:
    if val is None:
        return None
    try:
        return float(val.strip())
    except ValueError:
        return None


def _collect_allowed_values(root: ET.Element) -> dict[str, str]:
    found: dict[str, str] = {}
    allowed = _SAFE_SCALAR_TAGS
    for el in root.iter():
        if not el.tag:
            continue
        tag = el.tag
        if tag not in allowed or tag in found:
            continue
        txt = (el.text or "").strip()
        if txt:
            found[tag] = txt[:allowed[tag]]
    return found


def _stack_sources(root: ET.Element) -> list[str]:
    """Extract stack text from allowlisted CallStack, PCallStack, and crashed Thread elements."""
    out: list[str] = []
    crashed_threads: list[str] = []
    for el in root.iter():
        if not el.tag:
            continue
        tag = el.tag
        if tag in ("CallStack", "PCallStack"):
            out.append("".join(el.itertext())[:200_000])
        elif tag == "Thread":
            is_cr = (el.attrib.get("IsCrashed") or el.attrib.get("IsCrashThread") or "").strip().lower() == "true"
            if is_cr and len(crashed_threads) < 3:
                crashed_threads.append("".join(el.itertext())[:200_000])
    # Crashed thread stacks first (most relevant), then general PCallStack/CallStack
    return crashed_threads + out


def parse_crash_contexts(raw_contexts: list[dict[str, Any]] | None, dump_files: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Parse CrashContext.runtime-xml payloads with strict allowlist and pure signature matching."""
    contexts_in = list(raw_contexts or [])
    dumps_in = list(dump_files or [])

    contexts_out: list[dict[str, Any]] = []
    raw_hits: list[dict[str, Any]] = []
    rejected_unsafe_xml = 0
    parse_errors = 0

    for item in contexts_in:
        raw_b = item.get("xml_raw") or b""
        text, _ = decode_text_bytes(raw_b)
        low_head = text[:4096].lower()
        if "<!doctype" in low_head or "<!entity" in low_head:
            rejected_unsafe_xml += 1
            continue

        try:
            root = ET.fromstring(text)
        except (ET.ParseError, ValueError):
            parse_errors += 1
            continue

        f = _collect_allowed_values(root)

        mtime_fallback = item.get("mtime_utc") or None
        occurred_at = parse_time_of_crash(f.get("TimeOfCrash"), None)
        if not occurred_at:
            occurred_at = parse_time_of_crash(f.get("CrashDateTime"), None)
        estimated = occurred_at is None
        occurred_at = occurred_at or mtime_fallback

        top_modules = _extract_module_names(*_stack_sources(root), limit=10)

        # Structured MemoryStats fields (numeric / bool only)
        total_gb = _to_float_val(f.get("MemoryStats.TotalPhysicalGB"))
        avail_bytes = _to_int_val(f.get("MemoryStats.AvailablePhysical"))
        used_bytes = _to_int_val(f.get("MemoryStats.UsedPhysical"))
        peak_bytes = _to_int_val(f.get("MemoryStats.PeakUsedPhysical"))
        is_oom = _to_bool_flag(f.get("MemoryStats.bIsOOM"))
        oom_alloc_size = _to_int_val(f.get("MemoryStats.OOMAllocationSize"))
        secs_since_start = _to_int_val(f.get("SecondsSinceStart"))

        avail_ratio = None
        avail_mb = None
        if total_gb is not None and total_gb > 0 and avail_bytes is not None and avail_bytes >= 0:
            avail_mb = round(avail_bytes / (1024 ** 2), 1)
            avail_ratio = round(avail_bytes / (total_gb * (1024 ** 3)), 4)

        mem_stats_out = {
            "total_physical_gb": total_gb,
            "available_ram_mb": avail_mb,
            "available_ram_ratio": avail_ratio,
            "used_physical_mb": round(used_bytes / (1024 ** 2), 1) if used_bytes is not None and used_bytes >= 0 else None,
            "peak_used_physical_mb": round(peak_bytes / (1024 ** 2), 1) if peak_bytes is not None and peak_bytes >= 0 else None,
            "bIsOOM": is_oom,
            "oom_allocation_size": oom_alloc_size if oom_alloc_size and oom_alloc_size > 0 else None,
        } if any(v is not None for v in (total_gb, avail_mb, is_oom)) else None

        rhi_out = {
            "rhi_name": f.get("RHI.RHIName") or None,
            "adapter_name": f.get("RHI.AdapterName") or None,
            "driver_version_user": f.get("RHI.UserDriverVersion") or None,
            "driver_version_internal": f.get("RHI.InternalDriverVersion") or None,
            "driver_build_date": _parse_driver_date_mdy(f.get("RHI.DriverDate")),
            "feature_level": f.get("RHI.FeatureLevel") or None,
            "vendor": f.get("RHI.GPUVendor") or None,
            "device_id": f.get("RHI.DeviceId") or None,
            "is_integrated_gpu": _to_bool_flag(f.get("RHI.IntegratedGPU")),
            "dred_has_breadcrumb_data": _to_bool_flag(f.get("RHI.DREDHasBreadcrumbData")),
            "dred_has_page_fault_data": _to_bool_flag(f.get("RHI.DREDHasPageFaultData")),
        } if any(f.get(k) for k in ("RHI.AdapterName", "RHI.UserDriverVersion", "RHI.InternalDriverVersion", "RHI.RHIName")) else None

        gpu_brand = f.get("MiscPrimaryGPUBrand") or f.get("Misc.PrimaryGPUBrand") or None
        error_msg = (f.get("ErrorMessage") or "")[:800]
        crash_type = (f.get("CrashType") or "")[:60] or "Unknown"
        scan_text = f"{crash_type}\n{error_msg}\n{' '.join(top_modules[:6])}"
        rules = find_rules_in_text(scan_text)
        rule_map: dict[str, dict[str, Any]] = {r["rule_id"]: r for r in rules}

        # Structured rules (authoritative UE context classifications, never regex-guessed from free text)
        if crash_type.strip().lower() == "gpucrash":
            r_gpu = get_rule("ue_gpucrash_context_marker")
            if r_gpu:
                rule_map[r_gpu["rule_id"]] = r_gpu
        if (is_oom is True) or (oom_alloc_size is not None and oom_alloc_size > 0):
            r_oom = get_rule("crashcontext_oom_flag")
            if r_oom:
                rule_map[r_oom["rule_id"]] = r_oom
        if avail_ratio is not None and avail_ratio < 0.08:
            r_lowram = get_rule("low_free_ram_pressure")
            if r_lowram:
                rule_map[r_lowram["rule_id"]] = r_lowram
        for mod in top_modules:
            if GPU_DRIVER_MODULE_RE.match(mod):
                r_gdrv = get_rule("gpu_driver_kernel_module")
                if r_gdrv:
                    rule_map[r_gdrv["rule_id"]] = r_gdrv
                break

        path_str = str(item.get("path") or "")
        rule_ids: list[str] = []
        for rid in sorted(rule_map.keys()):
            r = rule_map[rid]
            rule_ids.append(rid)
            excerpt_src = error_msg[:300] if error_msg else f"CrashType={crash_type}" + (f"，显卡={rhi_out.get('adapter_name')}" if rhi_out and rhi_out.get("adapter_name") else "")
            if rid == "low_free_ram_pressure" and avail_mb is not None and total_gb is not None:
                excerpt_src = f"崩溃时可用物理内存约 {avail_mb:.0f} MB / 总量约 {total_gb:.0f} GB（{avail_ratio * 100:.1f}%）"
            elif rid == "crashcontext_oom_flag":
                excerpt_src = f"CrashContext MemoryStats.bIsOOM 标记为内存溢出（{crash_type}）"
            elif rid == "ue_gpucrash_context_marker":
                excerpt_src = f"CrashContext CrashType=GPUCrash（{error_msg[:200] if error_msg else 'GPU Crash'}）"
            raw_hits.append({
                "rule": r,
                "excerpt": excerpt_src,
                "ts_utc": occurred_at,
                "source_path": path_str,
                "source_label": f"CrashContext（{crash_type}）",
                "source_type": "crash_context",
            })

        contexts_out.append({
            "crash_type": crash_type,
            "error_summary": error_msg[:500] if error_msg else None,
            "occurred_at_utc": occurred_at,
            "time_estimated": estimated,
            "engine_version": f.get("EngineVersion") or None,
            "build_version": f.get("BuildVersion") or None,
            "executable_name": f.get("ExecutableName") or None,
            "gpu_brand": gpu_brand,
            "seconds_since_start": secs_since_start,
            "is_ensure": _to_bool_flag(f.get("IsEnsure")),
            "is_stall": _to_bool_flag(f.get("IsStall")),
            "is_assert": _to_bool_flag(f.get("IsAssert")),
            "top_modules": top_modules,
            "matched_rule_ids": rule_ids,
            "memory_stats": mem_stats_out,
            "rhi": rhi_out,
            "source_path": path_str,
            "mtime_utc": mtime_fallback,
            "privacy_note": "仅提取白名单安全字段；CommandLine/UserName/LoginId/EpicAccountId/MachineId/GameData/PaperSDK.User.*/OpenID 等已在解析层忽略",
        })

    # Order contexts newest first for deterministic "latest crash" semantics.
    contexts_out.sort(key=lambda c: (c.get("occurred_at_utc") or "", c.get("mtime_utc") or ""), reverse=True)

    # Aggregate RHI / driver recurrence / memory signals across parsed CrashContexts.
    rhi_list = [c["rhi"] for c in contexts_out if c.get("rhi")]
    latest_rhi = contexts_out[0]["rhi"] if contexts_out and contexts_out[0].get("rhi") else (rhi_list[0] if rhi_list else None)
    distinct_drivers: list[str] = []
    gpu_versions: dict[str, set[str]] = {}
    for c in reversed(contexts_out):  # chronological order
        r = c.get("rhi") or {}
        dv = r.get("driver_version_user") or r.get("driver_version_internal")
        if dv and dv not in distinct_drivers:
            distinct_drivers.append(dv)
        if dv and c["crash_type"].strip().lower() == "gpucrash" and r.get("adapter_name"):
            gpu_versions.setdefault(r["adapter_name"].casefold(), set()).add(dv)

    recurrence = any(len(versions) >= 2 for versions in gpu_versions.values())

    gpu_crash_ctx_count = sum(1 for c in contexts_out if c["crash_type"].strip().lower() == "gpucrash")
    oom_flagged_count = sum(1 for c in contexts_out if c.get("memory_stats") and c["memory_stats"].get("bIsOOM") is True)
    low_ram_crash_count = sum(
        1 for c in contexts_out
        if c.get("memory_stats")
        and c["memory_stats"].get("available_ram_ratio") is not None
        and c["memory_stats"]["available_ram_ratio"] < 0.08
    )
    secs_vals = [c["seconds_since_start"] for c in contexts_out if isinstance(c.get("seconds_since_start"), int) and c["seconds_since_start"] >= 0]
    early_crash_count = sum(1 for s in secs_vals if s <= 120)
    secs_sorted = sorted(secs_vals)
    median_secs = secs_sorted[len(secs_sorted) // 2] if secs_sorted else None

    rhi_summary = None
    if rhi_list:
        rhi_summary = {
            "latest_rhi": latest_rhi,
            "distinct_user_driver_versions_chronological": distinct_drivers,
            "multi_driver_recurrence": recurrence,
            "feature_levels_seen": sorted({r["feature_level"] for r in rhi_list if r.get("feature_level")}),
            "driver_build_dates_latest": latest_rhi.get("driver_build_date") if latest_rhi else None,
            "note": "RHI.* 与驱动字段来自各次崩溃时的 CrashContext 记录，代表崩溃发生当时实际加载的驱动与适配器，可与当前 WMI 驱动版本对比",
        }

    dump_total_bytes = sum(int(d.get("size_bytes") or 0) for d in dumps_in if isinstance(d.get("size_bytes"), (int, float)))
    dump_mtimes = [str(d.get("mtime_utc")) for d in dumps_in if d.get("mtime_utc")]
    dump_latest = max(dump_mtimes) if dump_mtimes else None

    all_occ = [c["occurred_at_utc"] for c in contexts_out if c.get("occurred_at_utc")]
    engine_ver = next((c["engine_version"] for c in contexts_out if c.get("engine_version")), None)
    build_ver = next((c["build_version"] for c in contexts_out if c.get("build_version")), None)

    return {
        "available": bool(contexts_out or dumps_in),
        "context_files_input": len(contexts_in),
        "context_count": len(contexts_out),
        "rejected_unsafe_xml": rejected_unsafe_xml,
        "parse_errors": parse_errors,
        "contexts": contexts_out,
        "signatures": build_source_signatures(raw_hits),
        "dumps": {
            "count": len(dumps_in),
            "total_mb": round(dump_total_bytes / (1024 ** 2), 2),
            "latest_mtime_utc": dump_latest,
            "note": "仅展示 .dmp 文件元数据（数量/体积/修改时间）；本工具从不读取 dump 二进制内容或附加调试器",
        },
        "engine_version": engine_ver,
        "build_version": build_ver,
        "rhi_summary": rhi_summary,
        "aggregates": {
            "gpu_crash_context_count": gpu_crash_ctx_count,
            "oom_flagged_count": oom_flagged_count,
            "low_free_ram_crash_count": low_ram_crash_count,
            "seconds_since_start_samples": secs_vals,
            "early_crash_within_120s_count": early_crash_count,
            "median_seconds_since_start": median_secs,
            "multi_driver_recurrence": recurrence,
            "distinct_user_driver_versions": distinct_drivers,
        },
        "occurred_range": {
            "start_utc": min(all_occ),
            "end_utc": max(all_occ),
        } if all_occ else None,
    }
