"""Read-only runtime in-place detection (VC++ 2015-2022 / .NET Framework / system DLLs).

Reuse over reinvention:
- The VC++ registry layout (`HKLM\\SOFTWARE\\Microsoft\\VisualStudio\\14.0\\VC\\Runtimes\\<arch>`)
  is the same key Microsoft's own redistributable installers write and that established
  community detectors (abbodi1406's VC_redist checks, multiple open-source RuntimeChecker
  tools) read. We read it, we never write it.
- The .NET Framework release-number mapping follows Microsoft's official
  "Determine which .NET Framework versions are installed" release table.
- The system DLL whitelist is limited to the DirectX / XInput / XAudio2 components that
  Unreal Engine 5 titles actually import, instead of scanning every DLL on the box.

Safety: pure read. No install, no download, no registry write, no process start.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

# Microsoft official release-number table (lowest release number for each version).
_DOTNET_RELEASES: tuple[tuple[int, str], ...] = (
    (533320, "4.8.1"),
    (528040, "4.8"),
    (461808, "4.7.2"),
    (461308, "4.7.1"),
    (460798, "4.7"),
    (394802, "4.6.2"),
    (394254, "4.6.1"),
    (393295, "4.6"),
    (379893, "4.5.2"),
    (378675, "4.5.1"),
    (378389, "4.5"),
)

# UE5 titles import these from the OS; absence is a concrete, checkable defect.
SYSTEM_DLLS: tuple[tuple[str, str], ...] = (
    ("d3d12.dll", "DirectX 12 运行时"),
    ("d3d11.dll", "DirectX 11 运行时"),
    ("d3dcompiler_47.dll", "D3D 着色器编译器 47"),
    ("dxgi.dll", "DXGI 图形接口"),
    ("xinput1_4.dll", "XInput 1.4（手柄支持）"),
    ("xaudio2_9.dll", "XAudio 2.9（音频）"),
)

_ARCH_DIRS: tuple[tuple[str, str], ...] = (
    ("x64", "System32"),
    ("x86", "SysWOW64"),
)


def dotnet_version_from_release(release: int | None) -> str | None:
    """Map an NDP\\v4\\Full Release number to a .NET Framework version string."""
    if isinstance(release, bool) or not isinstance(release, int):
        return None
    if release <= 0:
        return None
    for threshold, label in _DOTNET_RELEASES:
        if release >= threshold:
            return label
    return None


def _to_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        s = value.strip()
        if s.isdigit() or (s.startswith("-") and s[1:].isdigit()):
            try:
                return int(s)
            except ValueError:
                return None
    return None


def _normalize_arch_map(value: Any) -> dict[str, dict[str, Any]]:
    """Accept either {'x64': {...}} or [{arch: 'x64', ...}] shapes from PowerShell JSON."""
    out: dict[str, dict[str, Any]] = {}
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, dict):
                out[str(key).lower()] = item
            elif isinstance(item, list) and item and isinstance(item[0], dict):
                out[str(key).lower()] = item[0]
    elif isinstance(value, list):
        for item in value:
            if not isinstance(item, dict):
                continue
            arch = str(item.get("arch") or item.get("Arch") or "").lower()
            if arch in ("x64", "x86"):
                out[arch] = item
    return out


def _build_vc(raw_blocks: dict[str, Any]) -> dict[str, Any]:
    arch_map = _normalize_arch_map(raw_blocks.get("vc_runtimes"))
    result: dict[str, Any] = {}
    for arch in ("x64", "x86"):
        item = arch_map.get(arch, {})
        state = _to_int(item.get("Installed"))
        version = str(item.get("Version") or "").strip() or None
        if state not in (0, 1):
            result[arch] = {
                "installed": False,
                "version": version,
                "status": "unknown",
                "label": "安装状态未知（未读到有效的 Installed 值）",
            }
            continue
        installed = state == 1
        result[arch] = {
            "installed": installed,
            "version": version,
            "status": "ok" if installed else "not_installed",
            "label": "已安装" if installed else "未检测到 VC++ 2015-2022 运行库",
        }
    return result


def _build_dotnet(raw_blocks: dict[str, Any]) -> dict[str, Any]:
    raw = raw_blocks.get("dotnet_release")
    if isinstance(raw, list) and raw:
        raw = raw[0] if isinstance(raw[0], dict) else None
    release = _to_int(raw.get("Release") or raw.get("release")) if isinstance(raw, dict) else None
    if release is None:
        return {
            "release": None,
            "version": None,
            "installed": False,
            "status": "unknown",
            "label": "未查询到 .NET Framework 4.x Release 值",
        }
    mapped = dotnet_version_from_release(release)
    return {
        "release": release,
        "version": mapped,
        "installed": release >= 378389,
        "status": "ok",
        "label": f".NET Framework {mapped}" if mapped else f"Release {release}（低于 4.5）",
    }


def _system_root(system_root: str | Path | None) -> Path:
    if system_root:
        return Path(system_root)
    return Path(os.environ.get("SystemRoot", r"C:\Windows"))


def _build_system_dlls(system_root: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    items: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    for arch, dirname in _ARCH_DIRS:
        base = system_root / dirname
        for name, component in SYSTEM_DLLS:
            present = False
            try:
                present = (base / name).is_file()
            except OSError:
                present = False
            entry = {
                "name": name,
                "arch": arch,
                "component": component,
                "present": present,
                "dir": dirname,
            }
            items.append(entry)
            if not present:
                missing.append({"name": name, "arch": arch, "component": component})
    return items, missing


def build_runtime_report(
    raw_blocks: dict[str, Any] | None,
    system_root: str | Path | None = None,
) -> dict[str, Any]:
    """Assemble the runtime-libs section from already-collected CIM blocks (pure).

    Never raises: missing blocks degrade to `status="unknown"` per item.
    """
    blocks = raw_blocks if isinstance(raw_blocks, dict) else {}
    if not blocks:
        return {
            "available": False,
            "reason": "系统信息采集未返回数据，运行库在位检测未执行",
            "vc_runtime": {},
            "dotnet": {},
            "system_dlls": [],
            "missing_critical": [],
            "status": "unavailable",
            "note": "运行库检测为只读：仅读取注册表与系统目录文件是否存在，不安装、不下载。",
        }

    vc = _build_vc(blocks)
    dotnet = _build_dotnet(blocks)
    items, missing = _build_system_dlls(_system_root(system_root))

    vc_ok = all(v.get("status") == "ok" for v in vc.values())
    dll_ok = not missing
    status = "ok" if (vc_ok and dll_ok and dotnet.get("status") == "ok") else "partial"
    if all(v.get("status") == "unknown" for v in vc.values()) and dotnet.get("status") == "unknown":
        status = "unavailable"

    return {
        "available": status != "unavailable",
        "reason": None if status != "unavailable" else "注册表查询整体降级，无法判定运行库在位状态",
        "vc_runtime": vc,
        "dotnet": dotnet,
        "system_dlls": items,
        "missing_critical": missing,
        "missing_count": len(missing),
        "status": status,
        "note": (
            "只读检测：VC++ 读 HKLM\\SOFTWARE\\Microsoft\\VisualStudio\\14.0\\VC\\Runtimes，"
            ".NET 读 NDP\\v4\\Full\\Release，系统 DLL 仅核对 System32/SysWOW64 是否存在；"
            "不安装、不下载、不修改注册表。核对缺失项的名称与架构，系统 DLL 缺失不等于缺少 VC++。"
        ),
    }
