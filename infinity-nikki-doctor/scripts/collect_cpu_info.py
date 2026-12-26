"""CPU read-only normalization for the device summary card (M4/T19).

Kept separate from `system_info` so that the existing memory/pagefile contract stays
byte-compatible: this module only adds a new top-level `cpu` block to the report.
"""

from __future__ import annotations

import re
from typing import Any

from scripts.collect_win_cim import as_list

_NOISE_RE = re.compile(r"\((?:R|TM|C)\)|CPU|@\s*[\d.]+\s*GHz|\s+", flags=re.IGNORECASE)


def _clean_name(raw: str) -> str:
    text = _NOISE_RE.sub(" ", str(raw or ""))
    return " ".join(text.split()).strip()


def build_cpu_info(raw_data: dict | None) -> dict[str, Any]:
    """Normalize Win32_Processor into a display-friendly summary."""
    raw = raw_data or {}
    rows = as_list(raw.get("cpu"))
    if not rows:
        return {"available": False, "name": None, "cores": None, "logical": None, "max_clock_mhz": None, "status": "unavailable"}

    first = rows[0] if isinstance(rows[0], dict) else {}

    def _int(value: Any) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    return {
        "available": True,
        "name": _clean_name(first.get("Name")) or None,
        "cores": _int(first.get("NumberOfCores")),
        "logical": _int(first.get("NumberOfLogicalProcessors")),
        "max_clock_mhz": _int(first.get("MaxClockSpeed")),
        "status": "ok",
    }