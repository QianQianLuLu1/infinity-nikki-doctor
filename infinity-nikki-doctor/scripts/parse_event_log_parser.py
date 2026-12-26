"""Pure parser for Windows Event Log items collected by `collect_crash_events`.

Supports English and Chinese `Message` formats for:
- Application Error (Event ID 1000): app name, fault module, exception code
- Windows Error Reporting (Event ID 1001): Event Name (APPCRASH / LiveKernelEvent), P1..P10
- Display (Event ID 4101): display driver stopped responding and recovered
- Microsoft-Windows-Kernel-Power (Event ID 41): unexpected reboot context (context-only, low specificity)

Zero I/O; pure functions only; anti-cheat crashes excluded; unrelated apps counted only.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from scripts.parse_signature_rules import (
    AC_APP_OR_MODULE_RE,
    GPU_DRIVER_HINT_RE,
    GPU_DRIVER_MODULE_RE,
    GAME_NAME_RE,
    build_source_signatures,
    find_rules_in_text,
    get_rule,
    livekernel_code_rule,
)

_EXC_CODE_RE = re.compile(r"0x[0-9a-fA-F]{6,10}")

_LABEL_PATTERNS = {
    "app_name": [
        r"Faulting application name:\s*([^,\r\n]+)",
        r"错误应用程序名称\s*[:：]\s*([^,，\r\n]+)",
        r"出错应用程序名称\s*[:：]\s*([^,，\r\n]+)",
        r"Faulting application:\s*([^,\r\n]+)",
    ],
    "fault_module": [
        r"Faulting module name:\s*([^,\r\n]+)",
        r"错误模块名称\s*[:：]\s*([^,，\r\n]+)",
        r"故障模块名称\s*[:：]\s*([^,，\r\n]+)",
        r"出错模块名称\s*[:：]\s*([^,，\r\n]+)",
    ],
    "exception_code": [
        r"Exception code:\s*(0x[0-9a-fA-F]+)",
        r"异常代码\s*[:：]\s*(0x[0-9a-fA-F]+)",
    ],
    "event_name": [
        r"Event Name:\s*([^\r\n,]+)",
        r"事件名称\s*[:：]\s*([^\r\n,，]+)",
        r"事件名\s*[:：]\s*([^\r\n,，]+)",
    ],
    "pN": [
        r"^\s*P(\d+)\s*[:：]\s*(.+?)\s*$",
    ],
}

_DRIVER_NAME_RE = [
    re.compile(r"显示器驱动程序\s*([^\s]+)\s*已停止响应"),
    re.compile(r"Display driver\s+(\S+)\s+stopped responding", re.IGNORECASE),
]


def _first_regex(text: str, patterns: list[str]) -> str | None:
    for p in patterns:
        m = re.search(p, text, flags=re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return None


def parse_event_message(ev: dict[str, Any]) -> dict[str, Any]:
    """Extract structured fields from one raw WinEvent dict (pure)."""
    provider = str(ev.get("ProviderName") or "").strip()
    low_prov = provider.lower()
    try:
        eid = int(ev.get("Id") or 0)
    except (TypeError, ValueError):
        eid = 0
    msg = str(ev.get("Message") or "")

    app_name = _first_regex(msg, _LABEL_PATTERNS["app_name"])
    fault_module = _first_regex(msg, _LABEL_PATTERNS["fault_module"])
    exc_code = _first_regex(msg, _LABEL_PATTERNS["exception_code"])
    ev_name = _first_regex(msg, _LABEL_PATTERNS["event_name"])

    p_values: dict[int, str] = {}
    for line in msg.splitlines():
        m = re.match(r"^\s*P(\d+)\s*[:：]\s*(.+?)\s*$", line)
        if m:
            try:
                idx = int(m.group(1))
                if 1 <= idx <= 20:
                    p_values[idx] = m.group(2).strip()[:160]
            except ValueError:
                pass

    # WER 1001 APPCRASH P1..P7 mapping when inline labels absent.
    if eid == 1001 or "windows error reporting" in low_prov:
        en_low = (ev_name or "").lower()
        if en_low == "appcrash":
            if not app_name and p_values.get(1):
                app_name = p_values[1]
            if not fault_module and p_values.get(4):
                fault_module = p_values[4]
            if not exc_code and p_values.get(7):
                exc_code = p_values[7]
        elif en_low.startswith("apphang"):
            app_name = app_name or p_values.get(1)
        elif en_low == "livekernelevent" and not exc_code and p_values.get(1):
            exc_code = p_values[1]

    # Fallback: pull any exception code string if label phrasing differs.
    if not exc_code and eid == 1000:
        m_any = _EXC_CODE_RE.search(msg)
        if m_any:
            exc_code = m_any.group(0)

    # Normalize exception code to hex 0x... when numeric non-hex string or hex without 0x.
    exc_norm: str | None = None
    if exc_code:
        raw_c = exc_code.strip().lower()
        if raw_c.startswith("0x"):
            digits = raw_c[2:].lstrip("0") or "0"
            exc_norm = "0x" + digits
        elif re.fullmatch(r"[0-9a-f]+", raw_c):
            digits = raw_c.lstrip("0") or "0"
            exc_norm = "0x" + digits

    live_code_norm: str | None = None
    is_live = (ev_name or "").strip().lower() == "livekernelevent"
    if is_live and exc_norm:
        # Only treat short codes (like 141, 117) as LiveKernelEvent codes; large bucket IDs ignored.
        low_c = exc_code.strip().lower()
        raw_c = low_c[2:] if low_c.startswith("0x") else low_c
        if len(raw_c.lstrip("0") or "0") <= 4:
            live_code_norm = exc_norm

    ts_utc = None
    raw_tc = ev.get("TimeCreated")
    if raw_tc:
        try:
            dt = datetime.fromisoformat(str(raw_tc).replace("Z", "+00:00")).astimezone(timezone.utc)
            ts_utc = dt.isoformat(timespec="seconds")
        except (ValueError, OverflowError, OSError):
            ts_utc = None

    kind = "other"
    context_only = False
    if "whea" in low_prov:
        kind = "whea"
    elif eid == 4101 or low_prov == "display":
        kind = "display_timeout"
    elif eid == 1002 and low_prov == "application hang":
        kind = "app_hang"
        app_name = str(ev.get("HangApp") or "").strip() or app_name or _first_regex(msg, [
            r"(?:The program|The application|程序|应用程序)\s*(.+?\.exe)(?:\s+version|\s*版本|\s|$)",
            r"(?:AppName|Application Name|应用程序名称)\s*[:：]\s*([^\r\n,，]+)",
        ])
    elif eid == 1000 or "application error" in low_prov:
        kind = "app_error"
    elif eid == 1001 or "windows error reporting" in low_prov:
        kind = "wer_event"
        if is_live:
            kind = "wer_livekernel"
        elif (ev_name or "").lower().startswith("apphang"):
            kind = "app_hang"
    elif eid == 41 or "kernel-power" in low_prov:
        kind = "kernel_power_41"
        context_only = True

    driver_name = None
    if kind == "display_timeout":
        for dp in _DRIVER_NAME_RE:
            m = dp.search(msg)
            if m:
                driver_name = m.group(1).strip()
                break

    return {
        "kind": kind,
        "provider": provider,
        "id": eid,
        "occurred_at_utc": ts_utc,
        "app_name": (app_name or "")[:160] or None,
        "fault_module": (fault_module or "")[:160] or None,
        "exception_code": exc_norm,
        "event_name": (ev_name or "")[:80] or None,
        "livekernel_code": live_code_norm,
        "driver_name": driver_name,
        "context_only": context_only,
    }


def is_relevant_event(parsed: dict[str, Any]) -> bool:
    if parsed.get("context_only"):
        return True  # Kernel-Power 41 kept only as low-weight system context, never app PII
    app_name = parsed.get("app_name") or ""
    fm = parsed.get("fault_module") or ""
    if AC_APP_OR_MODULE_RE.search(app_name) or AC_APP_OR_MODULE_RE.search(fm):
        return False

    kind = parsed.get("kind")
    if kind == "whea":
        # WHEA records are system-wide hardware error reports (corrected or fatal); they carry no
        # personal data and are kept as hardware-side context, never as proof of a game bug.
        return True
    if kind in ("app_error", "wer_event", "app_hang"):
        return bool(GAME_NAME_RE.search(app_name))
    if kind == "wer_livekernel":
        if parsed.get("livekernel_code") in ("0x141", "0x117"):
            return True
        return bool(GPU_DRIVER_HINT_RE.search(fm))
    if kind == "display_timeout":
        # Display 4101 driver timeouts affect the GPU stack system-wide; retain (short driver token only).
        return True
    return False


def parse_crash_events(raw_events: dict[str, Any] | None, days: int = 7) -> dict[str, Any]:
    """Parse raw WinEvent list and produce structured game/GPU crash evidence."""
    raw = raw_events or {}
    events_in = raw.get("events") or []
    ok_flag = bool(raw.get("ok", True))

    raw_hits: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []
    filtered_unrelated = 0
    kernel_power_41_count = 0

    for ev in events_in:
        p = parse_event_message(ev)
        if not is_relevant_event(p):
            filtered_unrelated += 1
            continue

        if p["context_only"]:
            kernel_power_41_count += 1
            # Only record at most recent 5 Kernel-Power timestamps to bound noise.
            if sum(1 for k in kept if k.get("kind") == "kernel_power_41") >= 5:
                continue
            kept.append({
                "kind": "kernel_power_41",
                "occurred_at_utc": p["occurred_at_utc"],
                "summary": "检测到 Kernel-Power 41（系统未正常关机/意外断电或复位，特异性低，仅作环境稳定性上下文）",
                "context_only": True,
            })
            continue

        rules: list[dict[str, Any]] = []
        rule_ids: list[str] = []

        def _add_rule(r: dict[str, Any] | None) -> None:
            if r and r["rule_id"] not in rule_ids:
                rules.append(r)
                rule_ids.append(r["rule_id"])

        # Kind-specific deterministic rule mapping
        if p["kind"] == "app_hang":
            _add_rule(get_rule("application_hang"))
        if p["kind"] == "display_timeout":
            _add_rule(get_rule("display_driver_timeout_4101"))
        if p["kind"] == "whea":
            # Use Windows provider metadata first. A localized message must not add a second severity.
            if p["id"] in (17, 19, 47):
                _add_rule(get_rule("whea_corrected_hardware_error"))
            elif p["id"] in (18, 46):
                _add_rule(get_rule("whea_fatal_hardware_error"))
        if p["kind"] == "wer_livekernel" and p.get("livekernel_code"):
            _add_rule(livekernel_code_rule(p["livekernel_code"]))

        if p.get("fault_module") and GPU_DRIVER_MODULE_RE.match(p["fault_module"]):
            _add_rule(get_rule("gpu_driver_kernel_module"))

        if p.get("exception_code"):
            for r in find_rules_in_text(f"异常代码 {p['exception_code']}"):
                _add_rule(r)

        # Message text (without dumping raw message to output) matched against known error signatures.
        msg_for_rules = str(ev.get("Message") or "")[:2000]
        for r in find_rules_in_text(msg_for_rules):
            if p["kind"] == "whea":
                if not r["rule_id"].startswith("whea_") or any(s.startswith("whea_") for s in rule_ids):
                    continue
            elif r["rule_id"].startswith("whea_"):
                continue
            _add_rule(r)

        if p.get("livekernel_code"):
            _add_rule(livekernel_code_rule(p["livekernel_code"]))

        ts_utc = p["occurred_at_utc"]
        label = f"事件日志 {p['provider']} ({p['id']})"
        summary_parts = [label]
        if p.get("app_name"):
            summary_parts.append(f"应用={p['app_name']}")
        if p.get("fault_module"):
            summary_parts.append(f"故障模块={p['fault_module']}")
        if p.get("exception_code"):
            summary_parts.append(f"异常码={p['exception_code']}")
        if p.get("livekernel_code"):
            summary_parts.append(f"LiveKernelEvent={p['livekernel_code']}")
        if p.get("driver_name"):
            summary_parts.append(f"驱动={p['driver_name']}")
        if p["kind"] == "whea":
            summary_parts.append("Windows 记录了硬件错误（WHEA），请核对事件时间和涉及的部件。")
        excerpt = "；".join(summary_parts)

        for r in rules:
            raw_hits.append({
                "rule": r,
                "excerpt": excerpt,
                "ts_utc": ts_utc,
                "source_path": "",
                "source_label": label,
                "source_type": "event_log",
            })

        if rule_ids or p["kind"] == "display_timeout":
            kept.append({
                "kind": p["kind"],
                "occurred_at_utc": ts_utc,
                "app_name": p.get("app_name"),
                "fault_module": p.get("fault_module"),
                "exception_code": p.get("exception_code"),
                "livekernel_code": p.get("livekernel_code"),
                "summary": excerpt,
                "matched_rule_ids": rule_ids,
                "context_only": False,
            })

    kept.sort(key=lambda x: x.get("occurred_at_utc") or "", reverse=True)
    kept = kept[:60]

    return {
        "available": ok_flag and bool(events_in),
        "query_ok": ok_flag,
        "query_error": raw.get("error"),
        "window_days": days,
        "events_scanned_raw": len(events_in),
        "provider_counts": raw.get("counts") if isinstance(raw.get("counts"), dict) else {},
        "kept_count": sum(1 for k in kept if not k.get("context_only")),
        "filtered_unrelated_count": filtered_unrelated,
        "kernel_power_41_count": kernel_power_41_count,
        "events": kept,
        "signatures": build_source_signatures(raw_hits),
    }
