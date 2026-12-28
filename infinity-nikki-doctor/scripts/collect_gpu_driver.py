"""GPU classification, driver version/date, and GPU preference parsing (pure functions)."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from scripts.collect_win_cim import as_list

_VENDOR_MAP = {
    "10DE": "NVIDIA",
    "1002": "AMD",
    "1022": "AMD",
    "8086": "Intel",
}

_VIRTUAL_NAME_KEYWORDS = (
    "virtual display",
    "virtual extended display",
    "iddsampledriver",
    "idd driver",
    "iddriver",
    "orayidd",
    "oray",
    "gameviewer",
    "sunlogin",
    "todesk",
    "parsec",
    "osmium",
    "usbmmidd",
    "spacedesk",
    "virtual monitor",
)

_BASIC_DISPLAY_KEYWORDS = (
    "microsoft basic display adapter",
    "basic display adapter",
    "基本显示适配器",
    "microsoft 基本显示适配器",
)


def _parse_driver_date(value: Any, now: datetime | None = None) -> tuple[str | None, int | None]:
    """Parse WMI/CIM DateTime values (ISO string or '/Date(ms)/') into ISO-8601 and age days."""
    if not value:
        return None, None
    dt: datetime | None = None
    text = str(value).strip()
    m = re.match(r"^/Date\((-?\d+)(?:[+-]\d+)?\)/$", text)
    if m:
        try:
            dt = datetime.fromtimestamp(int(m.group(1)) / 1000.0, tz=timezone.utc)
        except (ValueError, OSError, OverflowError):
            return None, None
    else:
        iso_candidate = text.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(iso_candidate)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except ValueError:
            m_wmi = re.match(r"^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})", text)
            if m_wmi:
                try:
                    dt = datetime(
                        int(m_wmi.group(1)), int(m_wmi.group(2)), int(m_wmi.group(3)),
                        int(m_wmi.group(4)), int(m_wmi.group(5)), int(m_wmi.group(6)),
                        tzinfo=timezone.utc,
                    )
                except ValueError:
                    return None, None
            else:
                return None, None

    now_utc = now or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    age_days = (now_utc - dt).days
    return dt.date().isoformat(), max(age_days, 0)


def _classify_vendor(name: str, pnp_id: str) -> tuple[str, str | None, str | None]:
    ven = None
    dev = None
    m = re.search(r"VEN_([0-9A-Fa-f]{4})", pnp_id or "")
    if m:
        ven = m.group(1).upper()
    md = re.search(r"DEV_([0-9A-Fa-f]{4})", pnp_id or "")
    if md:
        dev = md.group(1).upper()
    vendor = _VENDOR_MAP.get(ven or "")
    if vendor:
        return vendor, ven, dev

    low = (name or "").lower()
    if "nvidia" in low or "geforce" in low:
        vendor = "NVIDIA"
    elif "amd" in low or "radeon" in low:
        vendor = "AMD"
    elif "intel" in low or "arc" in low:
        vendor = "Intel"
    else:
        vendor = "unknown"
    return vendor, ven, dev


def _classify_kind(name: str, pnp_id: str, vendor: str) -> str:
    low = (name or "").lower()
    pnp = (pnp_id or "").upper()

    if any(k in low for k in _BASIC_DISPLAY_KEYWORDS):
        return "basic_display"
    if pnp.startswith("ROOT\\DISPLAY") or any(k in low for k in _VIRTUAL_NAME_KEYWORDS):
        return "virtual_remote"

    if vendor == "NVIDIA":
        if any(k in low for k in ("geforce", "rtx", "gtx", "quadro", "tesla", "rtx")):
            return "discrete"
    if vendor == "AMD":
        if any(k in low for k in ("radeon rx", "radeon pro", "rx ")) and "graphics" not in low.replace("radeon graphics", ""):
            return "discrete"
        if ("radeon graphics" in low or "radeon(tm) graphics" in low
                or re.search(r"\bradeon(?:\(tm\))?\s+(?:610|660|680|740|760|780|820|840|860|880|890)M\b", name, re.I)):
            return "integrated"
    if vendor == "Intel":
        # Strip (R)/(TM) trademark markers first so "Arc(TM) A380" and "Arc(TM) Graphics" normalize uniformly.
        norm_arc = re.sub(r"\((?:r|tm)\)", " ", low)
        if "arc" in norm_arc:
            # Arc discrete GPUs carry A-series / B-series model numbers (A380, B580, Pro A60) or "Arc Pro";
            # Core Ultra integrated graphics are named "Intel(R) Arc(TM) Graphics" / "Arc(TM) 140V GPU" / "Arc(TM) 140T GPU".
            if re.search(r"\barc\s+(?:pro\s+)?(?:a|b)\d{2,3}\b", norm_arc) or "arc pro" in norm_arc:
                return "discrete"
            return "integrated"
        if any(k in low for k in ("uhd graphics", "iris", "hd graphics")):
            return "integrated"
    return "unknown"


def _to_int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def build_gpu_info(raw_data: dict | None, now: datetime | None = None) -> dict[str, Any]:
    """Normalize GPU adapters and classify discrete/integrated/virtual/basic-display."""
    raw = raw_data or {}
    gpus = as_list(raw.get("gpus"))
    adapters = []

    for g in gpus:
        name = str(g.get("Name") or "unknown")
        pnp = str(g.get("PNPDeviceID") or "")
        vendor, ven, dev = _classify_vendor(name, pnp)
        kind = _classify_kind(name, pnp, vendor)
        drv_ver = str(g.get("DriverVersion")) if g.get("DriverVersion") else None
        drv_date, age_days = _parse_driver_date(g.get("DriverDate"), now=now)
        ram_raw = _to_int_or_none(g.get("AdapterRAM"))

        # Win32_VideoController.AdapterRAM is UInt32 and caps near 4 GiB on modern 8GB+ GPUs.
        ram_limited = ram_raw is not None and ram_raw >= 4_000_000_000

        adapters.append({
            "name": name,
            "vendor": vendor,
            "ven": ven,
            "dev": dev,
            "gpu_kind": kind,
            "pnp_device_id": pnp or None,
            "driver_version": drv_ver,
            "driver_date": drv_date,
            "driver_age_days": age_days,
            "wmi_adapter_ram_bytes": ram_raw,
            "wmi_adapter_ram_capped_note": (
                "WMI AdapterRAM 为 32 位无符号整型，显存 ≥4GB 时可能被截断在约 4GB，此处仅作原始字段展示，不作为真实显存容量结论"
                if ram_limited else None
            ),
        })

    physical_like = [a for a in adapters if a["gpu_kind"] != "virtual_remote"]
    has_discrete = any(a["gpu_kind"] == "discrete" for a in adapters)
    has_integrated = any(a["gpu_kind"] == "integrated" for a in adapters)
    non_virtual_count = len(physical_like)
    basic_display_only = (
        non_virtual_count > 0
        and all(a["gpu_kind"] == "basic_display" for a in physical_like)
    ) or (
        non_virtual_count == 0
        and any(a["gpu_kind"] == "basic_display" for a in adapters)
    )

    prefs_raw = raw.get("gpu_preferences")
    prefs_items = []
    # A launcher in the same directory can have a different graphics preference.
    # Keep only the game executable name and a known setting, never the full path.
    settings = set()
    for entry in as_list(prefs_raw):
        for path, value in entry.items():
            exe = re.split(r"[\\/]", str(path))[-1]
            if not re.fullmatch(r"(?:x6game|infinity\s?nikki)(?:-win64-shipping)?\.exe", exe, re.I):
                continue
            for pref in re.findall(r"(?:^|;)\s*GpuPreference\s*=\s*([012])\s*(?=;|$)", str(value), re.I):
                prefs_items.append({"exe_key": exe, "value": f"GpuPreference={pref};"})
                settings.add(pref)
    configured = None
    if isinstance(prefs_raw, (dict, list)) and len(settings) <= 1:
        configured = "2" in settings

    return {
        "adapters": adapters,
        "physical_adapter_count": non_virtual_count,
        "virtual_adapter_count": sum(1 for a in adapters if a["gpu_kind"] == "virtual_remote"),
        "has_discrete_gpu": has_discrete,
        "has_integrated_gpu": has_integrated,
        "only_integrated": (not has_discrete and has_integrated),
        "has_basic_display_only": basic_display_only,
        "user_gpu_preference": {
            "entries": prefs_items,
            "explicit_high_performance_found": configured,
            "note": ("本次未取得明确的 Windows 图形首选项，无法判断是否指定高性能显卡" if configured is None
                     else "仅反映 Windows 图形设置中本作的按应用偏好。未配置不代表未使用独显，显卡驱动控制面板设置未读取。"),
        },
    }
