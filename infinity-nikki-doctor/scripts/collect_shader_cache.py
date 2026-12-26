"""Read-only shader cache directory scanner (LIST only, never cleans).

Path catalog and vendor grouping follow the factual catalog documented in the
feasibility report [4][18] (referencing N8's Windows-Shader-Cache-Cleaner).
No source code is copied and no deletion code exists in this module.
"""

from __future__ import annotations

import os
import stat as stat_module
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.validate import is_protected_dirname, is_protected_path

_REPARSE_POINT_FLAG = 0x400
DEFAULT_MAX_ENTRIES = 50000
DEFAULT_TIME_BUDGET_SEC = 5.0
# M4/T10: the catalog grew from 5 to 9 locations, so the per-target window is clamped and the
# whole catalog shares one budget — a slow disk can never turn a read-only LIST into a hang.
TOTAL_TIME_BUDGET_SEC = 6.0
PER_TARGET_MAX_SEC = 1.5


def _iso_utc_from_ts(ts: float | None) -> str | None:
    if ts is None:
        return None
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OSError, OverflowError):
        return None


def scan_directory_readonly(
    root_dir: Path | str,
    max_entries: int = DEFAULT_MAX_ENTRIES,
    time_budget_sec: float = DEFAULT_TIME_BUDGET_SEC,
) -> dict[str, Any]:
    """Walk a directory read-only with strict link/reparse-point and budget guards.

    Never follows symlinks or junctions/reparse points, never descends into
    anti-cheat named directories, and tolerates per-entry OSError/PermissionError.
    """
    root = Path(root_dir)
    start = time.monotonic()

    result: dict[str, Any] = {
        "exists": False,
        "file_count": 0,
        "total_bytes": 0,
        "latest_mtime_utc": None,
        "status": "not_found",
        "skipped_links": 0,
        "skipped_protected": 0,
        "errors_count": 0,
        "truncated": False,
        "elapsed_ms": 0,
    }

    try:
        if root.is_symlink():
            result["exists"] = True
            result["status"] = "skipped_link"
            result["note"] = "目标目录本身是符号链接，按安全策略不进入遍历"
            result["elapsed_ms"] = int((time.monotonic() - start) * 1000)
            return result
        if not root.exists() or not root.is_dir():
            result["elapsed_ms"] = int((time.monotonic() - start) * 1000)
            return result
    except OSError:
        result["elapsed_ms"] = int((time.monotonic() - start) * 1000)
        return result

    result["exists"] = True
    had_errors = False
    latest_ts: float | None = None
    processed_entries = 0

    stack = [root]
    stop_walking = False

    while stack and not stop_walking:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    processed_entries += 1

                    if is_protected_dirname(entry.name):
                        result["skipped_protected"] += 1
                        continue

                    try:
                        if entry.is_symlink():
                            result["skipped_links"] += 1
                            continue
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        result["errors_count"] += 1
                        had_errors = True
                        continue

                    attrs = getattr(st, "st_file_attributes", 0) or 0
                    if attrs & _REPARSE_POINT_FLAG or stat_module.S_ISLNK(st.st_mode):
                        result["skipped_links"] += 1
                        continue

                    if stat_module.S_ISDIR(st.st_mode):
                        stack.append(Path(entry.path))
                    elif stat_module.S_ISREG(st.st_mode):
                        result["file_count"] += 1
                        result["total_bytes"] += st.st_size
                        if latest_ts is None or st.st_mtime > latest_ts:
                            latest_ts = st.st_mtime

                    if processed_entries >= max_entries or (time.monotonic() - start) >= time_budget_sec:
                        result["truncated"] = True
                        stop_walking = True
                        break
        except (PermissionError, OSError):
            result["errors_count"] += 1
            had_errors = True
            continue

    result["latest_mtime_utc"] = _iso_utc_from_ts(latest_ts)
    if result["truncated"]:
        result["status"] = "truncated"
    elif had_errors:
        result["status"] = "partial"
    else:
        result["status"] = "ok"
    result["elapsed_ms"] = int((time.monotonic() - start) * 1000)
    return result


def build_shader_cache_targets(
    local_appdata: str,
    steam_libraries: list[str] | None = None,
    program_data: str | None = None,
) -> list[dict[str, Any]]:
    """Build the ordered list of general shader cache targets to LIST.

    `cleanable=True` marks the locations that also exist in the M1 clean whitelist (see
    scripts/clean_safety.py). Everything else is LIST-only: the Steam shader cache belongs to
    the platform, NV_Cache/DDC live outside LOCALAPPDATA, and none of them are ever deleted
    by this skill.
    """
    la = Path(local_appdata)
    targets: list[dict[str, Any]] = [
        {
            "vendor_group": "DirectX",
            "name": "DirectX 通用着色器缓存 (D3DSCache)",
            "path": str(la / "D3DSCache"),
            "steam_lib_index": None,
            "cleanable": True,
        },
        {
            "vendor_group": "NVIDIA",
            "name": "NVIDIA DirectX 着色器缓存 (DXCache)",
            "path": str(la / "NVIDIA" / "DXCache"),
            "steam_lib_index": None,
            "cleanable": True,
        },
        {
            "vendor_group": "NVIDIA",
            "name": "NVIDIA Vulkan 着色器缓存 (VkCache)",
            "path": str(la / "NVIDIA" / "VkCache"),
            "steam_lib_index": None,
            "cleanable": True,
        },
        {
            "vendor_group": "NVIDIA",
            "name": "NVIDIA OpenGL 着色器缓存 (GLCache)",
            "path": str(la / "NVIDIA" / "GLCache"),
            "steam_lib_index": None,
            "cleanable": True,
        },
        {
            "vendor_group": "AMD",
            "name": "AMD DirectX 着色器缓存 (DXCache)",
            "path": str(la / "AMD" / "DXCache"),
            "steam_lib_index": None,
            "cleanable": True,
        },
        {
            "vendor_group": "AMD",
            "name": "AMD OpenGL 着色器缓存 (GLCache)",
            "path": str(la / "AMD" / "GLCache"),
            "steam_lib_index": None,
            "cleanable": True,
        },
        {
            "vendor_group": "Intel",
            "name": "Intel 着色器缓存 (ShaderCache)",
            "path": str(la / "Intel" / "ShaderCache"),
            "steam_lib_index": None,
            "cleanable": True,
        },
        {
            "vendor_group": "UnrealEngine",
            "name": "Unreal Engine 本地派生数据缓存 (DDC)",
            "path": str(la / "UnrealEngine" / "Common" / "DerivedDataCache"),
            "steam_lib_index": None,
            "cleanable": False,
            "note": "仅列出：DDC 由引擎共享给多个 UE 项目，本工具不删除",
        },
    ]

    seen_paths = {os.path.normcase(os.path.normpath(t["path"])) for t in targets}

    if program_data:
        pdata_cache = Path(program_data) / "NVIDIA Corporation" / "NV_Cache"
        norm = os.path.normcase(os.path.normpath(str(pdata_cache)))
        if norm not in seen_paths and not is_protected_path(str(pdata_cache))[0]:
            seen_paths.add(norm)
            targets.append({
                "vendor_group": "NVIDIA",
                "name": "NVIDIA 磁盘着色器缓存 (NV_Cache)",
                "path": str(pdata_cache),
                "steam_lib_index": None,
                "cleanable": False,
                "note": "仅列出：位于 ProgramData，不在 M1 清理白名单内",
            })

    for idx, lib in enumerate(steam_libraries or [], start=1):
        if not lib or is_protected_path(lib)[0]:
            continue
        sc = Path(lib) / "steamapps" / "shadercache"
        norm = os.path.normcase(os.path.normpath(str(sc)))
        if norm in seen_paths:
            continue
        seen_paths.add(norm)
        targets.append({
            "vendor_group": "Steam",
            "name": f"Steam 游戏着色器缓存（库 {idx}）",
            "path": str(sc),
            "steam_lib_index": idx,
            "cleanable": False,
            "note": "仅列出：Steam 平台缓存请用客户端自身的清理功能",
        })

    return targets


def scan_shader_caches(
    local_appdata: str,
    steam_libraries: list[str] | None = None,
    max_entries: int = DEFAULT_MAX_ENTRIES,
    time_budget_sec: float = DEFAULT_TIME_BUDGET_SEC,
    program_data: str | None = None,
) -> list[dict[str, Any]]:
    """LIST all general shader caches with size/count/timestamp metadata (zero deletion)."""
    results: list[dict[str, Any]] = []
    targets = build_shader_cache_targets(local_appdata, steam_libraries, program_data=program_data)
    start_all = time.monotonic()
    for target in targets:
        remaining = max(0.2, float(time_budget_sec) - (time.monotonic() - start_all))
        stats = scan_directory_readonly(
            target["path"],
            max_entries=max_entries,
            time_budget_sec=min(PER_TARGET_MAX_SEC, remaining),
        )
        item = dict(target)
        item.update(stats)
        item["total_mb"] = round(stats["total_bytes"] / (1024 ** 2), 2)
        item["total_gb"] = round(stats["total_bytes"] / (1024 ** 3), 3)
        results.append(item)

    for item in results:
        if item["status"] == "not_found":
            item["total_mb"] = 0
            item["total_gb"] = 0.0

    return results
