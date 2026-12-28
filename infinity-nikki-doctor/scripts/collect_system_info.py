"""OS, physical memory, and pagefile read-only parsing (pure functions)."""

from __future__ import annotations

from typing import Any

from scripts.collect_win_cim import as_list

BYTES_PER_GIB = 1024 ** 3
KB_PER_GIB = 1024 ** 2


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    f = _to_float(value)
    return int(f) if f is not None else None


def _portable(raw, cs):
    # Battery presence alone is ambiguous on desktops with a UPS.
    case_types = set()
    for item in as_list(raw.get("enclosure")):
        kinds = item.get("ChassisTypes")
        case_types.update(_to_int(v) for v in (kinds if isinstance(kinds, list) else [kinds]))
    if _to_int(cs.get("PCSystemType")) != 2 and not case_types.intersection({8, 9, 10, 14, 31, 32}):
        return None
    power = next(iter(as_list(raw.get("portable_power"))), {})
    source = {"Adequate": "ac", "Inadequate": "limited"}.get(str(power.get("supply")))
    if power.get("supply") == "NotPresent" and power.get("battery") == "Discharging":
        source = "battery"
    saving = {"On": True, "Off": False, "Disabled": False}.get(str(power.get("saving")))
    return {"supply": source or "unknown", "saving": saving}


def build_system_info(raw_data: dict | None) -> dict[str, Any]:
    """Build normalized OS, RAM, and pagefile summary from raw CIM blocks.

    Input raw_data is the ``blocks`` dict returned by ``win_cim.collect_raw_cim``.
    All byte/size conversions are pure arithmetic; missing values become None/"unknown".
    """
    raw = raw_data or {}
    os_list = as_list(raw.get("os"))
    os_info = os_list[0] if os_list else {}

    cs_list = as_list(raw.get("computer_system"))
    cs_info = cs_list[0] if cs_list else {}

    ram_modules = as_list(raw.get("physical_memory"))
    def speeds(key):
        return sorted({speed for row in ram_modules if isinstance(row, dict)
                       and (speed := _to_int(row.get(key))) and 100 <= speed <= 50000})

    ram_from_modules = sum(_to_int(m.get("Capacity")) or 0 for m in ram_modules)

    total_ram_bytes = _to_int(cs_info.get("TotalPhysicalMemory"))
    if not total_ram_bytes and ram_from_modules:
        total_ram_bytes = ram_from_modules

    total_visible_kb = _to_float(os_info.get("TotalVisibleMemorySize"))
    free_kb = _to_float(os_info.get("FreePhysicalMemory"))
    total_ram_gb = round(total_ram_bytes / BYTES_PER_GIB, 2) if total_ram_bytes else (
        round(total_visible_kb * 1024 / BYTES_PER_GIB, 2) if total_visible_kb else None
    )
    free_ram_gb = round(free_kb * 1024 / BYTES_PER_GIB, 2) if free_kb is not None else None

    auto_managed = cs_info.get("AutomaticManagedPagefile")
    pf_settings = as_list(raw.get("pagefile_setting"))
    pf_usages = as_list(raw.get("pagefile_usage"))

    # The gateway returns null for a failed block. Normalizing it to [] above
    # must not turn an inconclusive read into evidence that paging is off.
    if auto_managed is True:
        policy = "auto"
    elif auto_managed is False and (pf_settings or pf_usages):
        policy = "manual"
    elif auto_managed is False and raw.get("pagefile_setting") == [] and raw.get("pagefile_usage") == []:
        policy = "disabled"
    else:
        policy = "unknown"

    setting_entries = []
    for s in pf_settings:
        initial_mb = _to_int(s.get("InitialSize"))
        max_mb = _to_int(s.get("MaximumSize"))
        setting_entries.append({
            "name": s.get("Name") or "unknown",
            "initial_mb": initial_mb,
            "maximum_mb": max_mb,
        })

    usage_entries = []
    for u in pf_usages:
        usage_entries.append({
            "name": u.get("Name") or "unknown",
            "allocated_mb": _to_int(u.get("AllocatedBaseSize")),
            "current_usage_mb": _to_int(u.get("CurrentUsage")),
            "peak_usage_mb": _to_int(u.get("PeakUsage")),
        })

    def usage_total(field: str) -> int | None:
        values = [entry[field] for entry in usage_entries]
        return sum(values) if values and None not in values else None

    # MaximumSize=0 does not establish a finite, zero-sized cap.
    limits = [entry["maximum_mb"] for entry in setting_entries]
    max_config_mb = sum(limits) if limits and all(v is not None and v > 0 for v in limits) else None
    has_ignored_auto_entries = auto_managed is True and (pf_settings or pf_usages)

    return {
        "portable": _portable(raw, cs_info),
        "os_caption": os_info.get("Caption"),
        "os_version": os_info.get("Version"),
        "os_build": str(os_info.get("BuildNumber")) if os_info.get("BuildNumber") is not None else None,
        "os_architecture": os_info.get("OSArchitecture"),
        "total_ram_gb": total_ram_gb,
        "memory_configuration": {"modules": len(ram_modules), "speeds": speeds("Speed"),
                                 "configured": speeds("ConfiguredClockSpeed")},
        "free_ram_gb": free_ram_gb,
        "pagefile": {
            "policy": policy,
            "automatic_managed_raw": auto_managed,
            "auto_managed_but_static_entries_present": bool(has_ignored_auto_entries),
            "allocated_total_mb": usage_total("allocated_mb"),
            "current_usage_mb": usage_total("current_usage_mb"),
            "peak_usage_mb": usage_total("peak_usage_mb"),
            "configured_max_total_mb": max_config_mb if policy == "manual" else None,
            "usage_entries": usage_entries,
            "setting_entries": setting_entries,
        },
    }
