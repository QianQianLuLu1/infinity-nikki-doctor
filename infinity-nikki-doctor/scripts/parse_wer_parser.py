"""Pure parser for WER `Report.wer` files (UTF-16LE/BE BOM or UTF-8, Key=Value + Sig[n] rows).

Zero file I/O. Only retains reports relevant to Infinity Nikki (`X6Game`/`InfinityNikki`)
or GPU `LiveKernelEvent` (verified codes 141 / 117 or GPU kernel driver text).
Anti-cheat application/module crashes are dropped unconditionally.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from scripts.parse_signature_rules import (
    AC_APP_OR_MODULE_RE,
    GAME_NAME_RE,
    GPU_DRIVER_HINT_RE, GPU_DRIVER_MODULE_RE, get_rule,
    build_source_signatures,
    find_rules_in_text,
    livekernel_code_rule,
)

_FILETIME_DIFF = 116444736000000000
ALLOWED_LIVEKERNEL_CODES = {"0x141", "0x117"}


def decode_wer_bytes(raw: bytes) -> str:
    b = raw or b""
    if b.startswith(b"\xff\xfe"):
        return b[2:].decode("utf-16-le", errors="replace")
    if b.startswith(b"\xfe\xff"):
        return b[2:].decode("utf-16-be", errors="replace")
    if b.startswith(b"\xef\xbb\xbf"):
        return b[3:].decode("utf-8", errors="replace")
    if b[:200].count(b"\x00") > 40:
        even = b[: len(b) - (len(b) % 2)]
        return even.decode("utf-16-le", errors="replace")
    return b.decode("utf-8", errors="replace")


def parse_filetime_utc(raw_time: str | None, fallback_iso: str | None) -> str | None:
    if not raw_time:
        return fallback_iso
    s = str(raw_time).strip()
    try:
        ticks = int(s)
        unix_sec = (ticks - _FILETIME_DIFF) / 10_000_000.0
        dt = datetime.fromtimestamp(unix_sec, tz=timezone.utc)
        if 2000 <= dt.year <= 2100:
            return dt.isoformat(timespec="seconds")
        return fallback_iso
    except (ValueError, OverflowError, OSError):
        return fallback_iso


def _normalize_hex_code(raw: str | None) -> str | None:
    if not raw:
        return None
    s = str(raw).strip().lower()
    s = s.lstrip("0x") if s.startswith("0x") else s.lstrip("0")
    # Re-strip leading zeros safely without eating letters
    if s.startswith("x"):
        s = s[1:]
    s = s.lstrip("0") or "0"
    # Preserve hex letters
    orig = str(raw).strip().lower()
    if orig.startswith("0x"):
        orig = orig[2:]
    orig = orig.lstrip("0") or "0"
    return "0x" + orig


def parse_wer_text(text: str) -> dict[str, Any]:
    """Parse single Report.wer text into key fields (pure function)."""
    flat: dict[str, str] = {}
    sig_names: dict[int, str] = {}
    sig_values: dict[int, str] = {}

    for raw_line in (text or "").splitlines():
        line = raw_line.strip("\x00").strip()
        if not line or "=" not in line:
            continue
        k, _, v = line.partition("=")
        key = k.strip()
        value = v.strip().strip("\x00")
        if key.startswith("Sig[") and "].Name" in key:
            try:
                idx = int(key[4:key.index("]")])
                sig_names[idx] = value
            except ValueError:
                continue
        elif key.startswith("Sig[") and "].Value" in key:
            try:
                idx = int(key[4:key.index("]")])
                sig_values[idx] = value
            except ValueError:
                continue
        else:
            # Keep first occurrence for Watson scalar keys, last not needed.
            if key not in flat:
                flat[key] = value

    event_type = (flat.get("EventType") or "").strip()
    app_name = (flat.get("AppName") or sig_values.get(0) or "").strip()
    app_path = (flat.get("AppPath") or "").strip()

    fault_module = (flat.get("ModName") or "").strip()
    exception_code = (flat.get("ExceptionCode") or "").strip()

    if event_type.upper() == "APPCRASH":
        # Watson APPCRASH mapping: P1=Sig0, P2=Sig1, P3=Sig2, P4(fault module)=Sig3, P7(exception)=Sig6.
        if not fault_module:
            fault_module = sig_values.get(3, "").strip()
        if not exception_code:
            exception_code = sig_values.get(6, "").strip()
    elif event_type.lower().startswith("apphang"):
        if not fault_module:
            fault_module = sig_values.get(3, "").strip()
    elif event_type.lower() == "livekernelevent":
        if not exception_code:
            exception_code = sig_values.get(0, "").strip()

    live_code_norm: str | None = None
    if event_type.lower() == "livekernelevent" and exception_code:
        orig = exception_code.strip().lower()
        if orig.startswith("0x"):
            orig = orig[2:]
        orig = orig.lstrip("0") or "0"
        live_code_norm = "0x" + orig

    sig_pairs = []
    for i in sorted(sig_values.keys()):
        if i > 16:
            break
        name = sig_names.get(i, f"P{i + 1}")
        # Never echo raw paths from Sig values into unfiltered generic structures; keep strings short.
        val = sig_values[i][:160]
        sig_pairs.append({"name": name, "value": val})

    # Normalize exception code to 0x... hex string when hex digits without 0x prefix.
    exc_display = exception_code.strip()[:80]
    if exc_display and not exc_display.lower().startswith("0x") and all(c in "0123456789abcdefABCDEF" for c in exc_display):
        digits = exc_display.lower().lstrip("0") or "0"
        exc_display = "0x" + digits

    return {
        "event_type": event_type,
        "event_time_raw": flat.get("EventTime") or None,
        "app_name": app_name[:160],
        "app_path": app_path[:260],
        "fault_module": fault_module[:160],
        "exception_code": exc_display,
        "livekernel_code": live_code_norm,
        "sig_pairs": sig_pairs,
        "raw_text_for_matching": "\n".join(
            part for part in (
                event_type,
                app_name,
                fault_module,
                exc_display,
                f"LiveKernelEvent {live_code_norm}" if live_code_norm else "",
                " ".join(f"{p['name']}={p['value']}" for p in sig_pairs[:8]),
            ) if part
        ),
    }


def is_relevant_wer(parsed: dict[str, Any], dir_name: str = "") -> bool:
    """Return True only for game-related or GPU LiveKernelEvent reports (excluding AC apps)."""
    app_name = parsed.get("app_name") or ""
    mod_name = parsed.get("fault_module") or ""
    dir_s = dir_name or ""

    if AC_APP_OR_MODULE_RE.search(app_name) or AC_APP_OR_MODULE_RE.search(mod_name):
        return False
    # Anti-cheat named report folder whose AppName is generic/empty -> also drop.
    if AC_APP_OR_MODULE_RE.search(dir_s) and not GAME_NAME_RE.search(app_name):
        return False

    if GAME_NAME_RE.search(app_name) or GAME_NAME_RE.search(app_path_for_match(parsed)) or GAME_NAME_RE.search(dir_s):
        return True

    if parsed.get("event_type", "").lower() == "livekernelevent":
        if parsed.get("livekernel_code") in ALLOWED_LIVEKERNEL_CODES:
            return True
        if GPU_DRIVER_HINT_RE.search(parsed.get("raw_text_for_matching") or "") and parsed.get("livekernel_code"):
            return True

    return False


def app_path_for_match(parsed: dict[str, Any]) -> str:
    return parsed.get("app_path") or ""


def parse_wer_reports(raw_wer: dict[str, Any] | None, max_kept: int = 60) -> dict[str, Any]:
    """Parse collected WER files and filter down to relevant game / GPU LiveKernelEvent items."""
    raw = raw_wer or {}
    reports_in = raw.get("reports") or []
    stats_in = raw.get("stats") or {}

    kept: list[dict[str, Any]] = []
    raw_hits: list[dict[str, Any]] = []
    filtered_unrelated = 0
    appcrash_count = 0
    apphang_count = 0
    livekernel_count = 0

    for item in reports_in:
        text = decode_wer_bytes(item.get("raw") or b"")
        p = parse_wer_text(text)
        dir_name = str(item.get("dir_name") or "")
        if not is_relevant_wer(p, dir_name):
            filtered_unrelated += 1
            continue

        event_time = parse_filetime_utc(p.get("event_time_raw"), None)
        ts_utc = event_time or item.get("mtime_utc") or None
        et = p.get("event_type") or "Unknown"
        is_live = et.lower() == "livekernelevent"
        if et.upper() == "APPCRASH":
            appcrash_count += 1
        if is_live:
            livekernel_count += 1

        # Match signature rules on normalized text; for LiveKernelEvent ensure mapped rule even if regex needs 'LiveKernelEvent 141'.
        match_blob = p.get("raw_text_for_matching") or ""
        if p.get("livekernel_code"):
            match_blob += f"\nLiveKernelEvent {p['livekernel_code'][2:]}\n{et}"
        rules = find_rules_in_text(match_blob)
        if et.lower().startswith("apphang"):
            apphang_count += 1
            if not any(r["rule_id"] == "application_hang" for r in rules):
                rules.append(get_rule("application_hang"))
        rule_ids = [r["rule_id"] for r in rules]
        lk_rule = livekernel_code_rule(p.get("exception_code")) if is_live else None
        if lk_rule and lk_rule["rule_id"] not in rule_ids:
            rules.append(lk_rule)
            rule_ids.append(lk_rule["rule_id"])

        # Exception code rules (APPCRASH codes like 0xc000007b / 0xc0000135): match normalized 0x prefix string.
        exc_code = (p.get("exception_code") or "").strip().lower()
        if exc_code and not exc_code.startswith("0x") and all(c in "0123456789abcdef" for c in exc_code):
            norm_exc = "0x" + exc_code
            for r in find_rules_in_text(f"异常代码 {norm_exc}"):
                if r["rule_id"] not in rule_ids:
                    rules.append(r)
                    rule_ids.append(r["rule_id"])

        # If fault_module is a GPU kernel driver module (nvlddmkm.sys etc.), tag gpu_driver_kernel_module.
        fm = (p.get("fault_module") or "").strip()
        if fm and GPU_DRIVER_MODULE_RE.match(fm) and "gpu_driver_kernel_module" not in rule_ids:
            gmod = get_rule("gpu_driver_kernel_module")
            if gmod:
                rules.append(gmod)
                rule_ids.append("gpu_driver_kernel_module")

        label = item.get("source_label") or "Windows 错误报告（WER）"
        summary_parts = [f"EventType={et}"]
        if p.get("app_name"):
            summary_parts.append(f"应用={p['app_name']}")
        if fm:
            summary_parts.append(f"故障模块={fm}")
        if exc_code:
            summary_parts.append(f"异常码={p['exception_code']}")
        if p.get("livekernel_code"):
            summary_parts.append(f"LiveKernelEvent代码={p['livekernel_code']}")
        excerpt = "；".join(summary_parts)

        for r in rules:
            raw_hits.append({
                "rule": r,
                "excerpt": excerpt,
                "ts_utc": ts_utc,
                "source_path": "",  # Do NOT expose raw WER bucket directory full paths; label suffices.
                "source_label": label,
                "source_type": "wer",
            })

        if len(kept) < max_kept:
            kept.append({
                "event_type": et,
                "occurred_at_utc": ts_utc,
                "time_estimated": event_time is None,
                "app_name": p.get("app_name") or None,
                "fault_module": fm or None,
                "exception_code": p.get("exception_code") or None,
                "livekernel_code": p.get("livekernel_code"),
                "matched_rule_ids": rule_ids,
                "source_label": label,
            })

    kept.sort(key=lambda x: x.get("occurred_at_utc") or "", reverse=True)

    return {
        "available": bool(reports_in),
        "status": raw.get("status") or "ok",
        "reports_scanned": len(reports_in),
        "kept_count": len(kept),
        "appcrash_count": appcrash_count,
        "apphang_count": apphang_count,
        "livekernel_count": livekernel_count,
        "filtered_unrelated_count": filtered_unrelated,
        "scan_stats": {
            "dirs_listed": stats_in.get("dirs_listed", 0),
            "permission_denied_count": stats_in.get("permission_denied_count", 0),
            "skipped_links": stats_in.get("skipped_links", 0),
            "skipped_protected": stats_in.get("skipped_protected", 0),
            "skipped_oversize": stats_in.get("skipped_oversize", 0),
        },
        "reports": kept,
        "signatures": build_source_signatures(raw_hits),
    }
