"""Read-only background GPU utilization snapshot (M4/T2).

A crash thirty seconds into gameplay is often another 3D app (a browser with hardware acceleration,
a game overlay, a recording tool) still holding the GPU. v0.3.0 could only guess this from process
names; this module reads the per-process GPU engine counters once and reports who is actually using
the GPU right now.

Read-only: `Get-CimInstance` on a performance-counter class, one instantaneous sample, no ETW, no
driver, no process control.
"""

from __future__ import annotations

import json
import re
from typing import Any

from scripts.collect_win_cim import run_powershell_script

_PID_RE = re.compile(r"pid_(\d+)_", re.IGNORECASE)
_CONTENTION_THRESHOLD = 15.0  # percent of a single sample, deliberately conservative
_MAX_ROWS = 400
_GAME_PREFIXES = ("x6game", "infinitynikki")

_PS_GPU_USAGE = r"""
$OutputEncoding = [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$ProgressPreference = 'SilentlyContinue'
$ErrorActionPreference = 'Stop'
$out = [ordered]@{ rows = @(); error = $null }
try {
    $rows = @(Get-CimInstance -ClassName Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine -ErrorAction Stop |
        Where-Object { $_.UtilizationPercentage -gt 0 } |
        Select-Object Name, UtilizationPercentage)
    $out.rows = $rows
} catch {
    $out.error = [string]$_.Exception.Message
}
ConvertTo-Json -InputObject $out -Depth 4 -Compress
""".strip()


def _process_name_map(raw_blocks: dict[str, Any] | None) -> dict[int, str]:
    blocks = raw_blocks if isinstance(raw_blocks, dict) else {}
    procs = blocks.get("processes")
    out: dict[int, str] = {}
    if isinstance(procs, dict):
        procs = [procs]
    for p in procs or []:
        if not isinstance(p, dict):
            continue
        try:
            pid = int(p.get("Id"))
        except (TypeError, ValueError):
            continue
        name = str(p.get("ProcessName") or "").strip()
        if name:
            out[pid] = name
    return out


def summarize_gpu_usage(
    rows: list[Any],
    pid_names: dict[int, str] | None = None,
    threshold: float = _CONTENTION_THRESHOLD,
) -> dict[str, Any]:
    """Aggregate per-engine rows into per-process utilization (pure)."""
    names = pid_names or {}
    totals: dict[int, float] = {}
    engines: dict[int, int] = {}
    for row in (rows or [])[:_MAX_ROWS]:
        if not isinstance(row, dict):
            continue
        match = _PID_RE.search(str(row.get("Name") or ""))
        if not match:
            continue
        try:
            pid = int(match.group(1))
            util = float(row.get("UtilizationPercentage") or 0)
        except (TypeError, ValueError):
            continue
        if util <= 0:
            continue
        totals[pid] = totals.get(pid, 0.0) + util
        engines[pid] = engines.get(pid, 0) + 1

    items: list[dict[str, Any]] = []
    for pid, util in totals.items():
        name = names.get(pid) or f"pid {pid}"
        low = name.lower()
        is_game = any(low.startswith(prefix) or prefix in low for prefix in _GAME_PREFIXES)
        items.append({
            "pid": pid,
            "process": name,
            "utilization": round(util, 1),
            "engine_count": engines.get(pid, 0),
            "is_game": is_game,
        })
    items.sort(key=lambda i: i["utilization"], reverse=True)

    background = [i for i in items if not i["is_game"] and i["utilization"] >= threshold]
    return {
        "sample_count": len(rows or []),
        "process_count": len(items),
        "total_utilization": round(sum(totals.values()), 1),
        "top": items[:8],
        "background_consumers": background[:6],
        "contention_threshold": threshold,
        "contention_detected": bool(background),
    }


def collect_gpu_usage(raw_blocks: dict[str, Any] | None, timeout: float = 12.0) -> dict[str, Any]:
    """One read-only GPU-engine sample; never raises."""
    res = run_powershell_script(_PS_GPU_USAGE, timeout=timeout)
    if not res.get("ok"):
        return {
            "available": False,
            "reason": res.get("error") or "GPU 占用采样未完成",
            "note": "未能读取 GPU 引擎计数器（部分系统/驱动不提供该性能计数器）；不影响其余证据。",
            "contention_detected": False,
            "top": [],
            "background_consumers": [],
        }
    text = str(res.get("stdout") or "")
    brace = text.find("{")
    payload: dict[str, Any] = {}
    if brace >= 0:
        try:
            parsed = json.loads(text[brace:])
            payload = parsed if isinstance(parsed, dict) else {}
        except (json.JSONDecodeError, ValueError):
            payload = {}
    if not payload:
        return {
            "available": False,
            "reason": "GPU 占用输出不是有效 JSON",
            "note": "GPU 占用采样输出解析失败；不影响其余证据。",
            "contention_detected": False,
            "top": [],
            "background_consumers": [],
        }

    if payload.get("error") and not payload.get("rows"):
        return {
            "available": False,
            "reason": f"GPU 计数器读取被系统拒绝：{payload.get('error')}",
            "note": "该性能计数器类别在部分系统上不可用；不影响其余证据。",
            "contention_detected": False,
            "top": [],
            "background_consumers": [],
        }

    rows = payload.get("rows")
    if isinstance(rows, dict):
        rows = [rows]
    summary = summarize_gpu_usage(rows if isinstance(rows, list) else [], _process_name_map(raw_blocks))
    note = "单次瞬时只读采样（非持续监控），用于判断“是否还有别的程序在抢显卡”，不构成根因结论。"
    if summary["contention_detected"]:
        names = "、".join(f'{i["process"]}（{i["utilization"]}%）' for i in summary["background_consumers"])
        note += f" 采样时检测到后台 3D 占用：{names}。"
    return {
        "available": True,
        "reason": None,
        "sample_window": "单次瞬时采样",
        **summary,
        "note": note,
    }