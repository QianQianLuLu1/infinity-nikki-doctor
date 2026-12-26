"""No-admin performance sampling for `--deep` (M3/T5).

Reuse over reinvention: Windows already exposes language-neutral performance data through
the `Win32_PerfFormattedData_*` CIM classes (the same source PDH-based tools such as ALPA
read). We sample those classes instead of hand-rolling ETW capture, which would require
administrator rights and writing an ETL file.

Deliberately NOT done (kept in the red lines): kernel ETW tracing, driver loading, service
control, counter-DLL registration. Sampling is read-only, bounded to 1-15 seconds, and
never persists a trace file.
"""

from __future__ import annotations

import json
import time
from typing import Any

from scripts.collect_win_cim import run_powershell_script

_PS_TEMPLATE = r"""
$OutputEncoding = [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$ProgressPreference = 'SilentlyContinue'
$ErrorActionPreference = 'Continue'

$samples = @()
for ($i = 0; $i -lt __SAMPLES__; $i++) {
    $row = [ordered]@{}
    try {
        $c = Get-CimInstance -ClassName Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'" -ErrorAction Stop
        $row.cpu_percent = [double]$c.PercentProcessorTime
    } catch { $row.cpu_percent = $null }
    try {
        $m = Get-CimInstance -ClassName Win32_PerfFormattedData_PerfOS_Memory -ErrorAction Stop
        $row.available_mb = [double]$m.AvailableMBytes
        $row.pages_per_sec = [double]$m.PagesPerSec
    } catch { $row.available_mb = $null; $row.pages_per_sec = $null }
    try {
        $pf = Get-CimInstance -ClassName Win32_PerfFormattedData_PerfOS_PagingFile -Filter "Name='_Total'" -ErrorAction Stop
        $row.pagefile_percent = [double]$pf.PercentUsage
    } catch { $row.pagefile_percent = $null }
    try {
        $d = Get-CimInstance -ClassName Win32_PerfFormattedData_PerfDisk_PhysicalDisk -Filter "Name='_Total'" -ErrorAction Stop
        $row.disk_queue = [double]$d.AvgDiskQueueLength
    } catch { $row.disk_queue = $null }
    try {
        $g = Get-CimInstance -ClassName Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine -ErrorAction Stop
        $row.gpu_max_percent = [double](($g | Measure-Object -Property UtilizationPercentage -Maximum).Maximum)
    } catch { $row.gpu_max_percent = $null }
    $samples += [pscustomobject]$row
    if ($i -lt (__SAMPLES__ - 1)) { Start-Sleep -Seconds __INTERVAL__ }
}

$payload = [ordered]@{
    samples = $samples
    sample_count = $samples.Count
}
ConvertTo-Json -InputObject $payload -Depth 5 -Compress
""".strip()

_THRESHOLDS = {
    "pagefile_percent": (80.0, "pagefile_pressure", "high", "页文件使用率峰值达到 {value}%（≥80%）：物理内存可能已被大世界流式加载吃紧，换页会放大 GPU 超时风险"),
    "disk_queue": (4.0, "disk_queue_pressure", "medium", "磁盘平均队列长度峰值 {value}（≥4）：资源包/着色器读取出现排队，可能拉长加载并触发看门狗"),
    "gpu_max_percent": (95.0, "gpu_saturation", "medium", "GPU 引擎占用峰值 {value}%（≥95%）：渲染管线已接近满载，降画质/关光追对照更有意义"),
    "cpu_percent": (90.0, "cpu_saturation", "low", "CPU 占用峰值 {value}%（≥90%）：需排查后台任务与反作弊扫描之外的常驻程序"),
}
_LOW_AVAILABLE_MB = 1024.0


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def build_sampler_script(seconds: int) -> str:
    """Build the all-ASCII sampling script for a validated 1..15 second window."""
    s = int(seconds)
    if s < 1 or s > 15:
        raise ValueError("seconds must be within 1..15")
    return _PS_TEMPLATE.replace("__SAMPLES__", str(s)).replace("__INTERVAL__", "1")


def _stats(values: list[float]) -> dict[str, Any] | None:
    if not values:
        return None
    return {"min": round(min(values), 2), "max": round(max(values), 2), "avg": round(sum(values) / len(values), 2)}


def summarize_samples(samples: list[dict[str, Any]], seconds: int = 5) -> dict[str, Any]:
    """Turn raw samples into counters + threshold findings (pure, never raises)."""
    keys = ("cpu_percent", "available_mb", "pages_per_sec", "pagefile_percent", "disk_queue", "gpu_max_percent")
    counters: list[dict[str, Any]] = []
    maxima: dict[str, float] = {}
    minima: dict[str, float] = {}

    for key in keys:
        vals = [v for v in (_to_float(s.get(key)) for s in samples if isinstance(s, dict)) if v is not None]
        stats = _stats(vals)
        if not stats:
            continue
        counters.append({"counter": key, **stats})
        maxima[key] = stats["max"]
        minima[key] = stats["min"]

    findings: list[dict[str, Any]] = []
    for key, (threshold, code, severity, template) in _THRESHOLDS.items():
        peak = maxima.get(key)
        if peak is None or peak < threshold:
            continue
        findings.append({
            "code": code,
            "severity": severity,
            "counter": key,
            "value": peak,
            "threshold": threshold,
            "message": template.format(value=peak),
            "evidence_level": "技术推断",
        })
    low_mem = minima.get("available_mb")
    if low_mem is not None and low_mem < _LOW_AVAILABLE_MB:
        findings.append({
            "code": "low_available_memory",
            "severity": "medium",
            "counter": "available_mb",
            "value": low_mem,
            "threshold": _LOW_AVAILABLE_MB,
            "message": f"可用物理内存最低降至 {low_mem} MB（<1024 MB）：与 16 GB 推荐内存相比余量偏低，换页与 GPU 超时风险上升",
            "evidence_level": "技术推断",
        })

    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: (order.get(f["severity"], 3), f["code"]))

    return {
        "enabled": True,
        "status": "ok" if counters else "unavailable",
        "duration_sec": int(seconds),
        "sample_count": len([s for s in samples if isinstance(s, dict)]),
        "counters": counters,
        "findings": findings,
        "note": (
            "深挖模式只做 1-15 秒无管理员性能采样（Win32_PerfFormattedData_*），"
            "不做内核 ETW 追踪、不加载驱动、不落盘 ETL；采样结果只作技术推断，不构成根因结论。"
        ) if counters else "本次未采到任何有效性能样本（计数器类不可用或被系统禁用），不给出压力结论。",
    }


def collect_deep_profile(seconds: int = 5, timeout: float | None = None) -> dict[str, Any]:
    """Run bounded sampling through inbox PowerShell. Never raises."""
    try:
        secs = int(seconds)
    except (TypeError, ValueError):
        return {"enabled": True, "status": "error", "duration_sec": 0, "sample_count": 0, "counters": [], "findings": [], "note": "采样时长参数非法"}
    if isinstance(seconds, bool) or not (1 <= secs <= 15):
        return {"enabled": True, "status": "error", "duration_sec": 0, "sample_count": 0, "counters": [], "findings": [], "note": "采样时长必须是 1-15 秒之间的整数"}

    script = build_sampler_script(secs)
    if not script.isascii():
        return {"enabled": True, "status": "error", "duration_sec": secs, "sample_count": 0, "counters": [], "findings": [], "note": "采样脚本生成校验未通过（非 ASCII）"}

    budget = float(timeout) if timeout else secs + 20.0
    started = time.monotonic()
    env = run_powershell_script(script, timeout=budget)
    if not env.get("ok"):
        err = str(env.get("error") or "")
        status = "timeout" if "超时" in err else ("unavailable" if "无法启动" in err else "error")
        note = {
            "timeout": f"性能采样超时（>{budget:.0f} 秒），未采到可用样本",
            "unavailable": "无法启动系统自带的 Windows PowerShell，深挖采样未执行",
            "error": f"性能采样未完成（{err or 'PowerShell 未返回数据'}）",
        }[status]
        return {"enabled": True, "status": status, "duration_sec": secs, "sample_count": 0, "counters": [], "findings": [], "note": note}

    elapsed = round(time.monotonic() - started, 2)
    stdout_text = str(env.get("stdout") or "").strip()
    try:
        payload = json.loads(stdout_text[stdout_text.find("{"):])
    except (ValueError, json.JSONDecodeError):
        return {"enabled": True, "status": "error", "duration_sec": secs, "sample_count": 0, "counters": [], "findings": [], "note": "性能采样输出不是有效 JSON"}

    raw_samples = payload.get("samples") if isinstance(payload, dict) else None
    if isinstance(raw_samples, dict):
        raw_samples = [raw_samples]
    samples = [s for s in (raw_samples or []) if isinstance(s, dict)]
    result = summarize_samples(samples, secs)
    result["elapsed_sec"] = elapsed
    return result