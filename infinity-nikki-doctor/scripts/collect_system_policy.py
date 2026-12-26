"""Read-only system policy snapshot (M4/T3).

What it is allowed to do: read a small, fixed set of registry values and reuse already-collected
snapshot fields. What it is never allowed to do: write a registry value, change a page file setting,
or touch a driver.

Registry values arrive through the single read-only PowerShell gateway (`win_cim`), because the
project red line forbids importing `winreg` (and any other direct system-writing module) here.

Findings feed the sixth crash dimension (`system_policy`) in `parse.blame_ranker`, so the report can
say "this machine has a configured risk" instead of guessing from symptoms.
"""

from __future__ import annotations

from typing import Any, Callable

GRAPHICS_DRIVERS_KEY_LABEL = r"HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers"

# TdrDelay is the seconds the GPU may stall before Windows resets the driver (default 2s, many
# guides raise it to 10s as a workaround). Only values that create a real risk become findings.
TDR_DELAY_DEFAULT = 2
TDR_DELAY_RELAXED = 10
_TDR_NAMES = ("TdrLevel", "TdrDelay", "TdrDdiDelay")


def _tdr_from_blocks(raw_blocks: dict[str, Any] | None) -> dict[str, Any]:
    """Return raw registry values or an explicit reason the probe is unavailable."""
    blocks = raw_blocks if isinstance(raw_blocks, dict) else {}
    if "graphics_drivers" not in blocks:
        return {"status": "unavailable", "reason": "本次未采集显示驱动策略注册表项", "values": {}}
    block = blocks.get("graphics_drivers")
    if not isinstance(block, dict):
        return {"status": "unavailable", "reason": "显示驱动策略注册表项读取失败（可能有读取权限限制）", "values": {}}
    # The registry reader also returns an empty map on access failure.
    return {"values": block}


def _finding(code: str, label: str, severity: str, detail: str, evidence_level: str = "技术推断") -> dict[str, Any]:
    return {
        "code": code,
        "label": label,
        "severity": severity,
        "detail": detail,
        "evidence_level": evidence_level,
    }


def build_system_policy(
    snapshot: dict[str, Any] | None,
    raw_blocks: dict[str, Any] | None = None,
    tdr_reader: Callable[[], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Assemble read-only policy checks and findings from a (partial) snapshot."""
    snap = snapshot if isinstance(snapshot, dict) else {}
    reader = tdr_reader or (lambda: _tdr_from_blocks(raw_blocks))

    findings: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []

    # ---- 1) TDR (display driver timeout) policy ----
    try:
        result = reader()
        tdr = result if isinstance(result, dict) else {}
    except Exception as exc:  # never let a read failure break the diagnosis
        tdr = {"status": "unavailable", "reason": f"读取失败（{type(exc).__name__}）", "values": {}}
    values = tdr.get("values") if isinstance(tdr.get("values"), dict) else {}
    tdr_values: dict[str, int] = {}
    if tdr.get("status", "ok") == "ok":
        for name in _TDR_NAMES:
            raw = values.get(name)
            if type(raw) is int and raw >= 0:
                tdr_values[name] = raw
            elif isinstance(raw, str) and raw.isdecimal() and len(raw) <= 10:
                tdr_values[name] = int(raw)
    tdr_ok = bool(tdr_values) or (tdr.get("status") == "ok" and not values)
    checks.append({
        "name": "TDR 注册表策略（TdrLevel / TdrDelay）",
        "status": "ok" if tdr_ok else "unavailable",
        "value": tdr_values or None,
        "note": (f"读取 {GRAPHICS_DRIVERS_KEY_LABEL}，未修改任何注册表值" if tdr_ok
                 else tdr.get("reason") or "未取得有效的 TDR 策略值，无法区分未配置和读取失败"),
    })
    level = tdr_values.get("TdrLevel")
    delay = tdr_values.get("TdrDelay")
    if isinstance(level, int) and level == 0:
        findings.append(_finding(
            "tdr_detection_disabled",
            "TDR 超时检测被关闭（TdrLevel=0）",
            "high",
            "请与管理员核对 TdrLevel=0 的设置来源。关闭超时检测可能影响显卡卡住时的自动恢复，仅凭此项无法确认闪退原因。",
        ))
    if isinstance(delay, int) and delay < TDR_DELAY_DEFAULT:
        findings.append(_finding(
            "tdr_delay_too_low",
            f"TDR 超时阈值被调低（TdrDelay={delay} 秒）",
            "high",
            "该值低于默认的 2 秒，可能更容易触发显卡超时。请与管理员核对 TdrDelay 的设置来源。",
        ))
    elif isinstance(delay, int) and delay >= TDR_DELAY_RELAXED:
        findings.append(_finding(
            "tdr_delay_relaxed",
            f"TDR 超时阈值被放宽（TdrDelay={delay} 秒）",
            "low",
            "较长的超时阈值可能延迟系统恢复。请与管理员核对 TdrDelay 的设置来源。",
        ))

    # ---- 2) Page file policy (reuses already-collected system block) ----
    system = snap.get("system") if isinstance(snap.get("system"), dict) else {}
    pagefile = system.get("pagefile") if isinstance(system.get("pagefile"), dict) else {}
    policy = str(pagefile.get("policy") or "")
    known_policy = policy in ("auto", "manual", "disabled")
    total_ram_gb = system.get("total_ram_gb")
    checks.append({
        "name": "页面文件策略",
        "status": "ok" if known_policy else "unavailable",
        "value": policy if known_policy else None,
        "note": "根据 Windows 的虚拟内存设置判断。" if known_policy else "本次未取得足以判断页面文件策略的系统信息",
    })
    if policy == "disabled":
        ram = total_ram_gb if isinstance(total_ram_gb, (int, float)) else None
        severity = "medium" if (ram is None or ram < 32) else "low"
        findings.append(_finding(
            "pagefile_disabled",
            "页面文件（虚拟内存）被关闭",
            severity,
            "关闭页面文件可能限制可提交内存。请结合闪退时的内存余量和错误记录核对。"
            + (f"当前物理内存 {round(float(ram))} GB。" if ram else ""),
        ))
    configured_max = pagefile.get("configured_max_total_mb")
    if (policy == "manual" and isinstance(configured_max, (int, float)) and configured_max > 0
            and isinstance(total_ram_gb, (int, float)) and total_ram_gb > 0):
        if configured_max < total_ram_gb * 1024 * 0.5:
            findings.append(_finding(
                "pagefile_max_too_small",
                f"页面文件手动上限偏小（合计约 {round(configured_max / 1024, 1)} GB）",
                "low",
                "上限低于物理内存的一半时，峰值提交容易触顶；建议改为系统托管或适度提高上限。",
            ))

    # ---- 3) Windows GPU preference (hybrid laptops) ----
    gpu = snap.get("gpu") if isinstance(snap.get("gpu"), dict) else {}
    pref = gpu.get("user_gpu_preference") if isinstance(gpu.get("user_gpu_preference"), dict) else {}
    high_performance = pref.get("explicit_high_performance_found")
    known_pref = isinstance(high_performance, bool)
    hybrid = bool(gpu.get("has_integrated_gpu")) and bool(gpu.get("has_discrete_gpu"))
    checks.append({
        "name": "Windows 显卡首选项（是否为游戏指定高性能 GPU）",
        "status": "ok" if known_pref else "unavailable",
        "value": high_performance if known_pref else None,
        "note": "只显示是否指定了高性能显卡，实际使用的显卡请对照游戏日志。" if known_pref else "本次未取得 Windows 图形首选项",
    })
    if hybrid and high_performance is False:
        findings.append(_finding(
            "gpu_preference_not_set",
            "双显卡机型未为游戏显式指定高性能 GPU",
            "medium",
            "未指定高性能偏好不能证明游戏使用了核显。请先核对游戏实际使用的显卡和 Windows 图形设置。",
        ))

    return {
        "available": any(check["status"] == "ok" for check in checks),
        "registry_read_only": True,
        "checks": checks,
        "findings": findings,
        "finding_count": len(findings),
        "dimension_hint": "system_policy" if findings else None,
        "note": (
            "本模块只读：仅读取 TDR 注册表值并复用已采集的系统信息，不写入注册表、不修改页面文件、不安装或卸载驱动。"
            "发现项用于解释“配置层面的风险”，不等同于确认根因。"
        ),
    }
