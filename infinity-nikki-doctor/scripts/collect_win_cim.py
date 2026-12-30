"""Single subprocess gateway: read-only Windows CIM/registry-value/process enumeration.

Safety properties:
- Uses fixed absolute path to Windows inbox Windows PowerShell 5.1 (powershell.exe).
- Local probes use fixed ASCII scripts via -Command. The separately approved website test
  uses the packaged check_network.ps1 via -File and respects the user's execution policy.
- Uses -NoLogo -NoProfile -NonInteractive so no profile code runs and no PSReadLine history is written.
- Every CIM block has its own try/catch in PowerShell; failures degrade gracefully per block.
- System data collection uses read-only commands. No file, registry or service modifications.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

# All-ASCII PowerShell script (UTF-8 console output configured on the first line).
_PS_SCRIPT = r"""
$OutputEncoding = [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$ProgressPreference = 'SilentlyContinue'
$ErrorActionPreference = 'Continue'

$result = [ordered]@{}
$errs = [ordered]@{}

function Invoke-Block([string]$name, [scriptblock]$block) {
    try {
        $result[$name] = & $block
    } catch {
        $errs[$name] = [string]$_.Exception.Message
        $result[$name] = $null
    }
}

Invoke-Block 'os' {
    @(Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop |
        Select-Object Caption, Version, BuildNumber, OSArchitecture, TotalVisibleMemorySize, FreePhysicalMemory)
}

Invoke-Block 'computer_system' {
    @(Get-CimInstance -ClassName Win32_ComputerSystem -ErrorAction Stop |
        Select-Object TotalPhysicalMemory, AutomaticManagedPagefile, Manufacturer, Model, PCSystemType)
}

Invoke-Block 'enclosure' {
    @(Get-CimInstance -ClassName Win32_SystemEnclosure -Property ChassisTypes -ErrorAction Stop |
        Select-Object ChassisTypes)
}

Invoke-Block 'portable_power' {
    $power = [ordered]@{}
    $manager = [Windows.System.Power.PowerManager,Windows.System.Power,ContentType=WindowsRuntime]
    try { $power.supply = [string]$manager::PowerSupplyStatus } catch {}
    try { $power.battery = [string]$manager::BatteryStatus } catch {}
    try { $power.saving = [string]$manager::EnergySaverStatus } catch {}
    $power
}

Invoke-Block 'cpu' {
    @(Get-CimInstance -ClassName Win32_Processor -ErrorAction Stop |
        Select-Object Name, NumberOfCores, NumberOfLogicalProcessors, MaxClockSpeed)
}

Invoke-Block 'physical_memory' {
    @(Get-CimInstance -ClassName Win32_PhysicalMemory -ErrorAction Stop |
        Select-Object Capacity, Speed, ConfiguredClockSpeed, Manufacturer)
}

Invoke-Block 'gpus' {
    @(Get-CimInstance -ClassName Win32_VideoController -ErrorAction Stop |
        Select-Object Name, PNPDeviceID, DriverVersion, DriverDate, AdapterRAM, VideoProcessor)
}

Invoke-Block 'logical_disks' {
    @(Get-CimInstance -ClassName Win32_LogicalDisk -Filter "DriveType=3" -ErrorAction Stop |
        Select-Object DeviceID, FileSystem, Size, FreeSpace)
}

Invoke-Block 'volumes' {
    @(Get-Volume -ErrorAction Stop |
        Where-Object { $_.DriveLetter } |
        Select-Object DriveLetter, FileSystemType, Size, SizeRemaining, HealthStatus)
}

Invoke-Block 'partitions' {
    @(Get-Partition -ErrorAction Stop |
        Where-Object { $_.DriveLetter } |
        Select-Object DriveLetter, DiskNumber)
}

Invoke-Block 'physical_disks' {
    @(Get-PhysicalDisk -ErrorAction Stop |
        Select-Object DeviceId, FriendlyName, MediaType, BusType, Size, HealthStatus)
}

Invoke-Block 'pagefile_setting' {
    ,@(Get-CimInstance -ClassName Win32_PageFileSetting -ErrorAction Stop |
        Select-Object Name, InitialSize, MaximumSize)
}

Invoke-Block 'pagefile_usage' {
    ,@(Get-CimInstance -ClassName Win32_PageFileUsage -ErrorAction Stop |
        Select-Object Name, AllocatedBaseSize, CurrentUsage, PeakUsage)
}

Invoke-Block 'processes' {
    @(Get-Process -ErrorAction Stop | Select-Object ProcessName, Id, MainWindowTitle)
}

Invoke-Block 'gpu_preferences' {
    $out = [ordered]@{}
    $key = Get-ItemProperty -Path 'HKCU:\Software\Microsoft\DirectX\UserGpuPreferences' -ErrorAction Stop
    foreach ($p in $key.PSObject.Properties) {
        if ($p.Name -match '(?i)(?:^|[\\/])(?:x6game|infinity\s?nikki)(?:-win64-shipping)?\.exe$') {
            $out[$p.Name] = [string]$p.Value
        }
    }
    $out
}

Invoke-Block 'graphics_drivers' {
    $out = [ordered]@{}
    try {
        $k = Get-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\GraphicsDrivers' -ErrorAction Stop
        foreach ($n in @('TdrLevel', 'TdrDelay', 'TdrDdiDelay', 'HwSchMode')) {
            $p = $k.PSObject.Properties[$n]
            if ($p -and $null -ne $p.Value) { $out[$n] = [int]$p.Value }
        }
    } catch { }
    $out
}

Invoke-Block 'steam_install' {
    $steamPath = $null
    try {
        $steamPath = (Get-ItemProperty -Path 'HKCU:\Software\Valve\Steam' -Name SteamPath -ErrorAction Stop).SteamPath
    } catch {}
    if (-not $steamPath) {
        try {
            $steamPath = (Get-ItemProperty -Path 'HKLM:\SOFTWARE\WOW6432Node\Valve\Steam' -Name InstallPath -ErrorAction Stop).InstallPath
        } catch {}
    }
    if ($steamPath) { [string]$steamPath } else { $null }
}

Invoke-Block 'vc_runtimes' {
    $out = [ordered]@{}
    foreach ($arch in @('x64', 'x86')) {
        $paths = @(
            "HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\$arch",
            "HKLM:\SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\$arch"
        )
        $entry = $null
        foreach ($p in $paths) {
            try {
                $k = Get-ItemProperty -Path $p -ErrorAction Stop
                # Casting an absent registry value to [int] would turn unknown into 0.
                # Try both views before giving up on this architecture.
                if ($k.Installed -isnot [int] -and $k.Installed -isnot [string]) { continue }
                if ([string]$k.Installed -notmatch '^[01]$') { continue }
                $entry = [ordered]@{
                    Installed = $k.Installed
                    Version = [string]$k.Version
                    Major = [int]$k.Major
                    Minor = [int]$k.Minor
                    Bld = [int]$k.Bld
                    Rbld = [int]$k.Rbld
                }
                break
            } catch { $entry = $null }
        }
        $out[$arch] = $entry
    }
    $out
}

Invoke-Block 'dotnet_release' {
    $out = [ordered]@{ Release = $null; Version = $null }
    try {
        $k = Get-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full' -ErrorAction Stop
        $out.Release = [int]$k.Release
        $out.Version = [string]$k.Version
    } catch { }
    $out
}

$payload = [ordered]@{
    blocks = $result
    block_errors = $errs
}
ConvertTo-Json -InputObject $payload -Depth 5 -Compress
""".strip()


def get_powershell_path() -> str:
    """Return absolute path to inbox Windows PowerShell 5.1 if present."""
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    candidate = Path(system_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    if candidate.is_file():
        return str(candidate)
    return "powershell.exe"


def as_list(value: Any) -> list[dict]:
    """Normalize ConvertTo-Json scalar/dict/null outputs into a list of dicts."""
    if value is None:
        return []
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


_PS_PROCESS_SCRIPT = r"""
$OutputEncoding = [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$ErrorActionPreference = 'Stop'
$names = @(Get-Process -ErrorAction Stop | Select-Object ProcessName)
if (-not $names.Count) { exit 2 }
ConvertTo-Json -InputObject @{blocks=@{processes=$names}} -Depth 4 -Compress
""".strip()


def collect_raw_cim(timeout: float = 20.0, *, processes_only: bool = False) -> dict[str, Any]:
    """Run the read-only PowerShell CIM batch and return parsed JSON envelope.

    Returns a dict with keys:
      ok (bool), blocks (dict), block_errors (dict), elapsed_ms (int), error (str | None).
    Never raises on subprocess/timeout/JSON failures.
    """
    started = time.monotonic()
    exe = get_powershell_path()
    cmd = [
        exe,
        "-NoLogo",
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        _PS_PROCESS_SCRIPT if processes_only else _PS_SCRIPT,
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "blocks": {},
            "block_errors": {},
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "error": f"只读系统信息采集超时（>{timeout:.0f} 秒）",
        }
    except OSError:
        return {
            "ok": False,
            "blocks": {},
            "block_errors": {},
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "error": "无法启动系统自带的 Windows PowerShell",
        }

    elapsed_ms = int((time.monotonic() - started) * 1000)
    stdout_text = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
    stderr_text = (proc.stderr or b"").decode("utf-8", errors="replace").strip()

    if proc.returncode != 0 or not stdout_text:
        detail = stderr_text[:300] if stderr_text else f"PowerShell 退出码 {proc.returncode}"
        return {
            "ok": False,
            "blocks": {},
            "block_errors": {"_process": detail},
            "elapsed_ms": elapsed_ms,
            "error": f"系统信息查询未完成：{detail}",
        }

    try:
        payload = json.loads(stdout_text)
    except json.JSONDecodeError:
        # Some PowerShell hosts prepend CLIXML progress noise; try to locate first '{' object.
        brace_idx = stdout_text.find("{")
        if brace_idx >= 0:
            try:
                payload = json.loads(stdout_text[brace_idx:])
            except json.JSONDecodeError as exc:
                return {
                    "ok": False,
                    "blocks": {},
                    "block_errors": {},
                    "elapsed_ms": elapsed_ms,
                    "error": f"系统信息输出解析失败：{exc.msg}",
                }
        else:
            return {
                "ok": False,
                "blocks": {},
                "block_errors": {},
                "elapsed_ms": elapsed_ms,
                "error": "系统信息输出不是有效的 JSON",
            }

    blocks = payload.get("blocks") if isinstance(payload, dict) else None
    block_errors = payload.get("block_errors") if isinstance(payload, dict) else None
    return {
        "ok": isinstance(blocks, dict) and bool(blocks),
        "blocks": blocks if isinstance(blocks, dict) else {},
        "block_errors": block_errors if isinstance(block_errors, dict) else {},
        "elapsed_ms": elapsed_ms,
        "error": None if isinstance(blocks, dict) and blocks else "未获取到系统信息块",
    }


# Read-only event log batch (isolated in its own PowerShell process and timeout so a slow
# event log never starves core CIM hardware probes). All-ASCII inline script.
# Placeholder __CRASH_DAYS__ is replaced by a validated integer in [1, 90] only.
_PS_EVENTS_SCRIPT = r"""
$OutputEncoding = [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$ProgressPreference = 'SilentlyContinue'
$ErrorActionPreference = 'Continue'
$start = (Get-Date).AddDays(-__CRASH_DAYS__)

$q1 = @()
try { $q1 = @(Get-WinEvent -FilterHashtable @{LogName='Application'; ProviderName='Application Error'; Id=1000; StartTime=$start} -MaxEvents 150 -ErrorAction Stop) } catch { $q1 = @() }
$q2 = @()
try { $q2 = @(Get-WinEvent -FilterHashtable @{LogName='Application'; ProviderName='Windows Error Reporting'; Id=1001; StartTime=$start} -MaxEvents 150 -ErrorAction Stop) } catch { $q2 = @() }
$q3 = @()
try { $q3 = @(Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Display'; Id=4101; StartTime=$start} -MaxEvents 100 -ErrorAction Stop) } catch { $q3 = @() }
$q4 = @()
try { $q4 = @(Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-Kernel-Power'; Id=41; StartTime=$start} -MaxEvents 30 -ErrorAction Stop) } catch { $q4 = @() }
$q5 = @()
$wheaAvailable = $true
try {
    $q5 = @(Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-WHEA-Logger'; StartTime=$start} -MaxEvents 40 -ErrorAction Stop)
} catch {
    if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') { $wheaAvailable = $false }
}

$memoryResult = $null
try {
    $mem = Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-MemoryDiagnostics-Results'; StartTime=(Get-Date).AddDays(-90)} -MaxEvents 1 -ErrorAction Stop
    if ($null -ne $mem.TimeCreated) {
        $memoryResult = @{id=[int]$mem.Id; level=[int]$mem.Level; at=$mem.TimeCreated.ToUniversalTime().ToString('o')}
    }
} catch {
    if ($_.FullyQualifiedErrorId -like 'NoMatchingEventsFound*') { $memoryResult = @{empty=$true} }
}
$net = $null
$partialNet = $false
if (__INCLUDE_NETWORK__) {
    $net = @()
    try {
        $dns = @(Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-DNS-Client'; Id=1014; StartTime=$start} -MaxEvents 40 -ErrorAction Stop)
        foreach ($ev in $dns) {
            if ($ev.Properties.Count -gt 0 -and $null -ne $ev.TimeCreated) {
                $name = ([string]$ev.Properties[0].Value).TrimEnd('.')
                $kind = $null
                if ($name -eq 'infinitynikki.nuanpaper.com') { $kind = 'dns_cn' }
                if ($name -eq 'infinitynikki.infoldgames.com') { $kind = 'dns_global' }
                if ($kind) { $net += @{kind=$kind; at=$ev.TimeCreated.ToUniversalTime().ToString('o')} }
            }
        }
    } catch { if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') { $partialNet=$true } }
    try {
        $wifi = @(Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-WLAN-AutoConfig/Operational'; Id=8003; StartTime=$start} -MaxEvents 40 -ErrorAction Stop)
        foreach ($ev in $wifi) {
            if ($null -ne $ev.TimeCreated) { $net += @{kind='wifi'; at=$ev.TimeCreated.ToUniversalTime().ToString('o')} }
        }
    } catch { if ($_.FullyQualifiedErrorId -notlike 'NoMatchingEventsFound*') { $partialNet=$true } }
}
$q6 = @()
try { $q6 = @(Get-WinEvent -FilterHashtable @{LogName='Application'; ProviderName='Application Hang'; Id=1002; StartTime=$start} -MaxEvents 100 -ErrorAction Stop) } catch { $q6 = @() }
$all = @($q1) + @($q2) + @($q3) + @($q4) + @($q5) + @($q6)
$rows = @()
foreach ($ev in $all) {
    $msg = [string]$ev.Message
    if ($null -eq $msg) { $msg = '' }
    if ($msg.Length -gt 2000) { $msg = $msg.Substring(0, 2000) }
    $tc = $null
    if ($null -ne $ev.TimeCreated) { $tc = $ev.TimeCreated.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ') }
    $rows += [pscustomobject]@{
        LogName = [string]$ev.LogName
        ProviderName = [string]$ev.ProviderName
        HangApp = $(if ($ev.Id -eq 1002 -and $ev.Properties.Count -gt 0) { [string]$ev.Properties[0].Value } else { $null })
        Id = [int]$ev.Id
        TimeCreated = $tc
        Message = $msg
    }
}

$payload = [ordered]@{
    events = $rows
    network = $net
    network_partial = $partialNet
    memory_result = $memoryResult
    whea_available = $wheaAvailable
    counts = [ordered]@{
        application_error_1000 = $q1.Count
        application_hang_1002 = $q6.Count
        wer_1001 = $q2.Count
        display_4101 = $q3.Count
        kernel_power_41 = $q4.Count
        whea_logger = $(if ($wheaAvailable) { $q5.Count } else { $null })
    }
}
ConvertTo-Json -InputObject $payload -Depth 4 -Compress
""".strip()


def run_powershell_script(script: str, timeout: float = 20.0) -> dict[str, Any]:
    """Single read-only subprocess gateway for auxiliary all-ASCII PowerShell probes.

    Keeps every `subprocess` call in this one module (enforced by the red-line test).
    Never raises; returns an envelope with ok/stdout/returncode/error.
    """
    if not isinstance(script, str) or not script.strip():
        return {"ok": False, "stdout": "", "returncode": None, "elapsed_ms": 0, "error": "脚本为空"}
    if not script.isascii():
        return {"ok": False, "stdout": "", "returncode": None, "elapsed_ms": 0, "error": "脚本必须为纯 ASCII"}
    started = time.monotonic()
    try:
        proc = subprocess.run(
            [get_powershell_path(), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            timeout=timeout,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "stdout": "",
            "returncode": None,
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "error": f"只读脚本执行超时（>{timeout:.0f} 秒）",
        }
    except OSError:
        return {
            "ok": False,
            "stdout": "",
            "returncode": None,
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "error": "无法启动系统自带的 Windows PowerShell",
        }
    stdout_text = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
    return {
        "ok": proc.returncode == 0 and bool(stdout_text),
        "stdout": stdout_text,
        "returncode": proc.returncode,
        "elapsed_ms": int((time.monotonic() - started) * 1000),
        "error": None if proc.returncode == 0 else f"PowerShell 退出码 {proc.returncode}",
    }


def _extract_json_object(text: str) -> dict | None:
    """Parse a JSON object from PowerShell stdout (tolerating optional CLIXML prefix)."""
    try:
        val = json.loads(text)
        return val if isinstance(val, dict) else None
    except json.JSONDecodeError:
        brace_idx = text.find("{")
        if brace_idx >= 0:
            try:
                val = json.loads(text[brace_idx:])
                return val if isinstance(val, dict) else None
            except json.JSONDecodeError:
                return None
        return None


# A separate query keeps independent graphics advice away from processes,
# the registry, disks, event logs, page files and crash evidence.
_PS_QUALITY_SCRIPT = r"""
$OutputEncoding = [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$ProgressPreference = 'SilentlyContinue'
$ErrorActionPreference = 'SilentlyContinue'
[ordered]@{
    os = @(Get-CimInstance -ClassName Win32_OperatingSystem -Property Caption,BuildNumber |
        Select-Object Caption,BuildNumber)
    computer_system = @(Get-CimInstance -ClassName Win32_ComputerSystem -Property TotalPhysicalMemory |
        Select-Object TotalPhysicalMemory)
    cpu = @(Get-CimInstance -ClassName Win32_Processor -Property Name,NumberOfCores,NumberOfLogicalProcessors |
        Select-Object Name,NumberOfCores,NumberOfLogicalProcessors)
    gpus = @(Get-CimInstance -ClassName Win32_VideoController -Property Name,PNPDeviceID,DriverVersion |
        Select-Object Name,PNPDeviceID,DriverVersion)
} | ConvertTo-Json -Depth 4 -Compress
"""


def collect_quality_hardware(timeout: float = 15.0) -> dict[str, Any]:
    result = run_powershell_script(_PS_QUALITY_SCRIPT, timeout=timeout)
    return (_extract_json_object(str(result.get("stdout") or "")) or {}) if result.get("ok") else {}


def collect_crash_events(days: int = 7, timeout: float = 20.0, *, network: bool = False) -> dict[str, Any]:
    """Read-only query of crash/GPU-relevant Windows Event Log providers via Get-WinEvent.

    - days is strictly validated to an integer in [1, 90] before substitution.
    - Uses fixed inbox PowerShell path, -NoLogo -NoProfile -NonInteractive, shell=False.
    - Never raises on timeout/OSError/non-zero exit/invalid JSON; returns ok=False envelope.
    """
    started = time.monotonic()
    if isinstance(days, bool):
        return {"ok": False, "events": [], "counts": {}, "elapsed_ms": 0, "error": "days 参数必须是 1-90 的整数"}
    try:
        d = int(days)
    except (TypeError, ValueError):
        return {"ok": False, "events": [], "counts": {}, "elapsed_ms": 0, "error": "days 参数必须是 1-90 的整数"}
    if d < 1 or d > 90:
        return {"ok": False, "events": [], "counts": {}, "elapsed_ms": 0, "error": "days 必须在 1 到 90 之间"}

    script = _PS_EVENTS_SCRIPT.replace("__CRASH_DAYS__", str(d))
    script = script.replace("__INCLUDE_NETWORK__", "$true" if network is True else "$false")
    # Post-substitution guard: no unresolved placeholders or non-ASCII characters.
    if "__CRASH_DAYS__" in script or not script.isascii():
        return {
            "ok": False,
            "events": [],
            "counts": {},
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "error": "事件查询脚本生成校验未通过（非 ASCII 或占位符未替换）",
        }

    exe = get_powershell_path()
    cmd = [exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "events": [],
            "counts": {},
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "error": f"只读事件日志查询超时（>{timeout:.0f} 秒）",
        }
    except OSError:
        return {
            "ok": False,
            "events": [],
            "counts": {},
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "error": "无法启动系统自带的 Windows PowerShell 进行事件查询",
        }

    elapsed_ms = int((time.monotonic() - started) * 1000)
    stdout_text = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
    stderr_text = (proc.stderr or b"").decode("utf-8", errors="replace").strip()

    if proc.returncode != 0 or not stdout_text:
        detail = stderr_text[:240] if stderr_text else f"PowerShell 退出码 {proc.returncode}"
        return {
            "ok": False,
            "events": [],
            "counts": {},
            "elapsed_ms": elapsed_ms,
            "error": f"事件日志查询未完成：{detail}",
        }

    payload = _extract_json_object(stdout_text)
    if not isinstance(payload, dict) or "events" not in payload:
        return {
            "ok": False,
            "events": [],
            "counts": {},
            "elapsed_ms": elapsed_ms,
            "error": "事件日志输出不是有效的 JSON 结构",
        }

    raw_events = payload.get("events")
    if isinstance(raw_events, dict):
        ev_list = [raw_events]
    elif isinstance(raw_events, list):
        ev_list = [e for e in raw_events if isinstance(e, dict)]
    else:
        ev_list = []

    counts = payload.get("counts") if isinstance(payload.get("counts"), dict) else {}
    return {
        "ok": True,
        "events": ev_list,
        "network": payload.get("network") if network else None,
        "network_partial": payload.get("network_partial") is True,
        "memory_result": payload.get("memory_result"),
        "whea_available": payload.get("whea_available") is not False,
        "counts": counts,
        "elapsed_ms": elapsed_ms,
        "error": None,
    }


def check_official_connection(region: str) -> dict:
    """Called only from an approved, region-bound action. No command supplied by a report."""
    if region not in ("cn", "global"):
        return {}
    script = Path(__file__).with_name("check_network.ps1")
    try:
        result = subprocess.run(
            [get_powershell_path(), "-NoLogo", "-NoProfile", "-NonInteractive",
             "-File", str(script), "-Region", region, "-Approve"],
            capture_output=True, timeout=12, shell=False, check=False)
        if result.returncode == 0 and len(result.stdout) <= 512:
            return _extract_json_object(result.stdout.decode("ascii", errors="replace").strip()) or {}
    except (OSError, subprocess.TimeoutExpired):
        pass
    return {}
