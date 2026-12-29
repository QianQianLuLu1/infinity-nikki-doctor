"""Read only explicitly selected, bounded monitor exports. No execution or raw text in output."""
from __future__ import annotations

import csv
import io
import json
import os
import re
import stat
from datetime import datetime, timezone

from scripts.monitor_metrics import COUNTERS, MAX_SAMPLES, Trace, measured
from scripts.game_timing import channels, pair_channels
from scripts.collect_win_cim import run_powershell_script
from scripts.player_context import normalize_observations, timestamp
from scripts.validate import ValidationError, validate_output_target


MAX_BYTES = 32 * 1024 * 1024
MAX_JSON_BYTES = 4 * 1024 * 1024
MAX_COLUMNS = 2048
MAX_CELLS = 8_000_000

_LIVE = r"""
$OutputEncoding = [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$ProgressPreference = 'SilentlyContinue'
$ErrorActionPreference = 'SilentlyContinue'
$timer = [Diagnostics.Stopwatch]::StartNew()
$until = __DURATION__ * 1000
$samples = @(
    while ($timer.ElapsedMilliseconds -lt $until) {
        $tick = $timer.ElapsedMilliseconds
        $row = [ordered]@{at=[datetime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ss.ffffffZ')}
        $cpu = Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'"
        $freq = Get-CimInstance Win32_PerfFormattedData_Counters_ProcessorInformation -Filter "Name='_Total'"
        $m = Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory
        $pf = Get-CimInstance Win32_PerfFormattedData_PerfOS_PagingFile -Filter "Name='_Total'"
        $d = Get-CimInstance Win32_PerfFormattedData_PerfDisk_PhysicalDisk -Filter "Name='_Total'"
        $engines = Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine
        $adapters = @(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory)
        $row.cpu_pct = $cpu.PercentProcessorTime
        $row.cpu_mhz = $freq.ProcessorFrequency
        $row.available_mb = $m.AvailableMBytes
        $row.pages_sec = $m.PagesPerSec
        $row.pagefile_pct = $pf.PercentUsage
        $row.disk_queue = $d.AvgDiskQueueLength
        if ($engines) { $row.engine_pct = ($engines | Measure-Object -Property UtilizationPercentage -Maximum).Maximum }
        if ($adapters.Count -eq 1 -and $null -ne $adapters[0].DedicatedUsage) {
            $row.vram_mb = $adapters[0].DedicatedUsage / 1MB
        } elseif ($adapters.Count -gt 1) { $row.ambiguous = $true }
        [pscustomobject]$row
        $wait = [Math]::Min([long]($tick + 2000),[long]$until) - $timer.ElapsedMilliseconds
        if ($wait -gt 0) { Start-Sleep -Milliseconds $wait }
    }
)
ConvertTo-Json -InputObject $samples -Compress -Depth 4
"""
LIVE_KEYS = ("cpu_pct", "cpu_mhz", "available_mb", "pages_sec", "pagefile_pct", "disk_queue", "engine_pct", "vram_mb")


def validate_duration(seconds):
    if type(seconds) is not int or not 2 <= seconds <= 600:
        raise ValidationError("限时监测应为 2 至 600 秒之间的整数")
    return seconds


def collect_live(seconds=120):
    """Run one bounded read-only PowerShell query. The host owns approval."""
    script = _LIVE.replace("__DURATION__", str(validate_duration(seconds)))
    response = run_powershell_script(script, timeout=seconds + 20)
    trace = Trace("windows")
    try:
        rows = json.loads(response["stdout"]) if response.get("ok") else []
        if not isinstance(rows, list) or len(rows) > seconds // 2 + 2:
            raise ValueError()
        for row in rows:
            at = timestamp(row.get("at"))
            if not at:
                continue
            trace.origin = trace.origin or at
            if row.get("ambiguous") is True:
                trace.warnings.add("ambiguous")
            trace.append((at - trace.origin).total_seconds(),
                         {k: v for k in LIVE_KEYS if (v := measured(k, row.get(k))) is not None})
        return dict(trace.finish(), requested_s=seconds)
    except (ValueError, TypeError, KeyError, AttributeError, ValidationError):
        return {"source": "windows", "start_utc": None, "requested_s": seconds, "duration_s": 0, "sample_count": 0,
                "skipped": 0, "warnings": ["unavailable"], "metrics": {}, "frames": {}}


# The provider already has to be running. No shared memory, driver or service access.
SENSOR_PROVIDERS = {"lhm": "LibreHardwareMonitor", "ohm": "OpenHardwareMonitor"}
_SENSOR_SCRIPT = r"""
$OutputEncoding = [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$ErrorActionPreference = 'Stop'
$timer = [Diagnostics.Stopwatch]::StartNew()
$until = __DURATION__ * 1000
$samples = @(
    while ($timer.ElapsedMilliseconds -lt $until) {
        $tick = $timer.ElapsedMilliseconds
        try {
            $items = @(Get-CimInstance -Namespace 'root\__PROVIDER__' -ClassName Sensor -OperationTimeoutSec 4 |
                Where-Object { $_.SensorType -in @('Temperature','Clock','Power','Load','SmallData') } |
                Select-Object -First 256 -Property Identifier,Name,Value)
        } catch { break }
        if (-not $items.Count) { break }
        [pscustomobject]@{at=[datetime]::UtcNow.ToString('o'); readings=$items}
        $wait = [Math]::Min([long]($tick + 2000),[long]$until) - $timer.ElapsedMilliseconds
        if ($wait -gt 0) { Start-Sleep -Milliseconds $wait }
    }
)
ConvertTo-Json -InputObject $samples -Compress -Depth 4
"""

_SENSOR_PATTERN = re.compile(
    r"/(amdcpu|intelcpu|cpu|gpu-nvidia|gpu-amd|gpu-intel|nvidiagpu|atigpu)/(\d{1,3})/"
    r"(temperature|clock|power|load|smalldata)/\d{1,4}")
_SENSOR_LABELS = {
    ("cpu", "temperature"): {"cpu package": "cpu_c", "cpu core": "cpu_c", "core (tctl/tdie)": "cpu_c",
                             "cpu (tctl/tdie)": "cpu_c", "core average": "cpu_c"},
    ("cpu", "power"): {"cpu package": "cpu_w", "package": "cpu_w"},
    ("cpu", "clock"): {"cpu core average": "cpu_mhz", "core average": "cpu_mhz", "cpu cores": "cpu_mhz"},
    ("cpu", "load"): {"cpu total": "cpu_pct"},
    ("gpu", "temperature"): {"gpu core": "gpu_c", "gpu hot spot": "hotspot_c", "gpu hotspot": "hotspot_c",
                             "gpu junction": "hotspot_c"},
    ("gpu", "clock"): {"gpu core": "gpu_mhz"},
    ("gpu", "power"): {"gpu package": "gpu_w", "gpu power": "gpu_w", "gpu board": "gpu_w"},
    ("gpu", "load"): {"gpu core": "gpu_pct"},
    ("gpu", "smalldata"): {"gpu memory used": "vram_mb", "gpu dedicated memory used": "vram_mb"},
}


def _sensor_columns(identities, names, trace, gpu_index=None):
    """Resolve device identity before looking for matching metrics. Never combine two GPUs."""
    devices = {"cpu": [], "gpu": []}
    choices = {}
    for i, (identifier, name) in enumerate(zip(identities, names)):
        match = _SENSOR_PATTERN.fullmatch(str(identifier).strip().lower())
        if not match:
            continue
        family, number, kind = match.groups()
        chip = "cpu" if family.endswith("cpu") else "gpu"
        device = family, number
        if device not in devices[chip]:
            devices[chip].append(device)
        field = _SENSOR_LABELS.get((chip, kind), {}).get(str(name).strip().lower())
        if field:
            choices.setdefault((chip, device, field), []).append(i)
    if gpu_index and gpu_index > len(devices["gpu"]):
        raise ValidationError("传感器显卡序号超出范围")
    selected = {}
    for (chip, device, field), columns in choices.items():
        if chip == "gpu" and gpu_index:
            if device != devices["gpu"][gpu_index - 1]:
                continue
        elif len(devices[chip]) > 1:
            trace.warnings.add("ambiguous")
            continue
        if len(columns) != 1:
            trace.warnings.add("ambiguous")
            continue
        selected[columns[0]] = field
    return selected


def collect_sensors(source, seconds=120, *, incident_at=None):
    if source not in SENSOR_PROVIDERS:
        raise ValidationError("传感器来源仅支持 lhm 或 ohm")
    script = _SENSOR_SCRIPT.replace("__PROVIDER__", SENSOR_PROVIDERS[source])
    response = run_powershell_script(script.replace("__DURATION__", str(validate_duration(seconds))), timeout=seconds + 12)
    trace = Trace(source)
    try:
        rows = json.loads(response["stdout"]) if response.get("ok") else []
        if not isinstance(rows, list) or len(rows) > seconds // 2 + 2:
            raise ValueError()
        first_devices = None
        for row in rows:
            at, sensors = timestamp(row.get("at")), row.get("readings")
            if not at or not isinstance(sensors, list) or len(sensors) > 256:
                raise ValueError()
            columns = _sensor_columns([x.get("Identifier") for x in sensors], [x.get("Name") for x in sensors], trace)
            devices = {k: sensors[i]["Identifier"] for i, k in columns.items()}
            if first_devices is not None and devices != first_devices:
                trace.warnings.add("ambiguous")
                break
            first_devices = devices
            trace.origin = trace.origin or at
            trace.append((at - trace.origin).total_seconds(), {k: v for i, k in columns.items()
                         if (v := measured(k, sensors[i].get("Value"))) is not None})
        if trace.count and trace.duration < seconds - 5:
            trace.warnings.add("incomplete")
        return dict(trace.finish(incident_at), requested_s=seconds)
    except (ValueError, TypeError, KeyError, AttributeError, ValidationError):
        return {"source": source, "start_utc": None, "requested_s": seconds, "duration_s": 0, "sample_count": 0,
                "skipped": 0, "warnings": sorted(trace.warnings | {"sensor_unavailable"}), "metrics": {}, "frames": {}}


def _sensor_csv(header, rows, zone, gpu_index, incident_at):
    # LibreHardwareMonitor's logger uses InvariantCulture "G", then sensor values.
    trace = Trace("lhm_csv")
    names = next(rows)
    if len(header) != len(names) or names[0].strip() != "Time":
        raise ValidationError("LibreHardwareMonitor 记录需保留设备标识和名称两行表头")
    columns = _sensor_columns(header, names, trace, gpu_index)
    first = None
    for row in rows:
        if not row:
            continue
        if len(row) != len(header):
            raise ValidationError("传感器列数变化，请按设备分段导出")
        at = datetime.strptime(row[0].strip(), "%m/%d/%Y %H:%M:%S")
        first = first or at
        if zone:
            trace.origin = first.replace(tzinfo=zone).astimezone(timezone.utc)
        elapsed = (at - first).total_seconds()
        if trace.count and elapsed == trace.duration:
            raise ValidationError("监测时间重复，请选择秒级采样的连续片段")
        trace.append(elapsed, {k: v for i, k in columns.items() if (v := measured(k, row[i])) is not None})
    return trace.finish(incident_at)


def _read(path, game_root, steam_libraries):
    try:
        file = validate_output_target(str(path), game_root=game_root, steam_libraries=steam_libraries,
                                      force=True, fmt="monitor", local_appdata=os.environ.get("LOCALAPPDATA"))
        limit = MAX_JSON_BYTES if file.suffix.lower() == ".json" else MAX_BYTES
        before = file.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or not 0 < before.st_size <= limit:
            raise ValueError()
        with open(file, "rb") as stream:
            if not os.path.samestat(before, os.fstat(stream.fileno())):
                raise ValueError()
            data = stream.read(limit + 1)
            after = os.fstat(stream.fileno())
        if len(data) != before.st_size or before.st_mtime_ns != after.st_mtime_ns:
            raise ValueError()
        return data, file.suffix.lower()
    except (OSError, ValueError, RuntimeError, ValidationError):
        raise ValidationError("请选择已停止写入的本机普通监测文件，CSV 最多 32 MB，JSON 最多 4 MB，不能使用链接或受保护目录") from None


def _key(text):
    return re.sub(r"[\s\[\]()（）_\-°℃%]", "", text.casefold().replace("℃", "c"))


_ALIASES = {_key(k): (k, 1) for k in COUNTERS}
for _metric, (_zh, _en, _unit, _) in COUNTERS.items():
    for _label in (_zh, _en):
        _ALIASES[_key(_label + _unit)] = (_metric, 1)
        if _unit == "MB":
            _ALIASES[_key(_label + "GB")] = (_metric, 1024)
_ALIASES.update({"fps": ("fps", 1), "帧率": ("fps", 1), "frametimems": ("frame_ms", 1)})
for _label in ("游戏内延迟(ms)", "游戏网络延迟(ms)", "In-game ping (ms)", "Game ping (ms)"):
    _ALIASES[_key(_label)] = ("game_ping_ms", 1)
for _label in ("游戏丢包率(%)", "游戏内丢包率(%)", "Packet loss rate (%)", "Packet loss (%)"):
    _ALIASES[_key(_label)] = ("packet_loss_pct", 1)
for _code, _names in {
    "cpu_c": ("CPU Package [°C]", "CPU (Tctl/Tdie) [°C]", "CPU Die (average) [°C]", "CPU 封装 [°C]"),
    "cpu_mhz": ("Core Clocks (avg) [MHz]", "Core Effective Clocks (avg) [MHz]", "核心频率 (平均) [MHz]"),
    "cpu_pct": ("Total CPU Usage [%]", "CPU 总使用率 [%]"),
    "cpu_w": ("CPU Package Power [W]", "CPU 封装功耗 [W]"),
    "gpu_c": ("GPU Temperature [°C]", "GPU 温度 [°C]"),
    "hotspot_c": ("GPU Hot Spot Temperature [°C]", "GPU 热点温度 [°C]"),
    "gpu_mhz": ("GPU Clock [MHz]", "GPU 时钟 [MHz]", "GPU 核心频率 [MHz]"),
    "gpu_pct": ("GPU Core Load [%]", "GPU 核心负载 [%]"),
    "gpu_w": ("GPU Power [W]", "GPU Board Power [W]", "GPU Total Board Power [W]", "GPU 总板卡功耗 [W]", "GPU 功率 [W]"),
    "vram_mb": ("GPU Memory Allocated [MB]", "GPU Memory Usage [MB]", "GPU 已分配内存 [MB]", "显存使用量 [MB]"),
    "ram_mb": ("Physical Memory Used [MB]", "已用物理内存 [MB]"),
    "available_mb": ("Physical Memory Available [MB]", "可用物理内存 [MB]"),
}.items():
    for _name in _names:
        _ALIASES[_key(_name)] = (_code, 1)


def _decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    for codec in ("utf-8-sig", "cp1252" if b"\xb0C" in data else "gb18030", "cp1252"):
        try:
            return data.decode(codec)
        except UnicodeError:
            continue
    raise ValidationError("无法识别监测表编码，请用 UTF-8 重新导出")


def _zone(offset):
    if offset is None:
        return None
    if not re.fullmatch(r"[+\-](?:(?:0\d|1[0-3]):[0-5]\d|14:00)", offset):
        raise ValidationError("监测时区请填写 UTC 偏移量，如 +08:00")
    return datetime.fromisoformat("2000-01-01T00:00:00" + offset).tzinfo


def _local_clock(date, clock):
    date = date.strip()
    clock = clock.strip().replace(",", ".")
    match = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", date)
    if match:
        d, m, y = map(int, match.groups())
        date = f"{y:04d}-{m:02d}-{d:02d}"
    elif re.fullmatch(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", date):
        y, m, d = map(int, re.split("[-/]", date))
        date = f"{y:04d}-{m:02d}-{d:02d}"
    elif not re.fullmatch(r"\d{4}-\d\d-\d\d", date):
        raise ValidationError("日期顺序不明确，请改为 YYYY-MM-DD 后重试")
    if re.match(r"^\d:", clock):
        clock = "0" + clock
    if not re.fullmatch(r"\d\d:\d\d:\d\d(?:\.\d{1,9})?", clock):
        raise ValidationError("本地时间需使用时、分、秒，时区另由监测参数指定")
    if "." in clock:  # Python 3.10 accepts three or six fractional digits.
        clock = clock[:15].ljust(15, "0")
    return datetime.fromisoformat(date + "T" + clock)


def _finish_import(trace, incident_at, streams=None):
    data = trace.finish(incident_at)
    row = channels(trace)
    if streams is not None:
        streams.append(row)
    elif row[1] and row[2]:
        paired = pair_channels([row], incident_at)
        if paired:
            data["game_timing"] = paired
    return data


def _tabular(header, rows, *, start=None, zone=None, gpu_index=None, incident_at=None, streams=None):
    names = [str(h).strip().casefold() for h in header]
    hw = names[:2] in (["date", "time"], ["日期", "时间"])
    trace = Trace("hwinfo" if hw else "table")
    aliases = [_ALIASES.get(_key(h)) for h in header]
    # A count or fraction without an explicit unit is not a percentage.
    for i, pair in enumerate(aliases):
        if pair and pair[0] == "packet_loss_pct" and "%" not in names[i] and not names[i].endswith("pct"):
            aliases[i] = None
    by_key = {}
    for i, pair in enumerate(aliases):
        if pair:
            by_key.setdefault(pair[0], []).append((i, *pair))
    gpu_keys = ("gpu_", "hotspot_", "vram_")
    sizes = {len(group) for key, group in by_key.items() if key.startswith(gpu_keys)}
    if hw and gpu_index and sizes and gpu_index > max(sizes):
        raise ValidationError("显卡序号超出可识别的同名列范围，请检查导出表头")
    if len(sizes) > 1:
        trace.warnings.add("mixed_gpu")
    columns = []
    for key, group in by_key.items():
        if len(group) == 1:
            columns.append(group[0])
        elif gpu_index and key.startswith(gpu_keys) and gpu_index <= len(group):
            columns.append(group[gpu_index - 1])
        else:
            trace.warnings.add("ambiguous")
    clocks = [1] if hw else [i for i, name in enumerate(names) if name in ("at", "timestamp", "时间戳", "时间", "elapsed_s")]
    if len(clocks) != 1 or not columns:
        raise ValidationError("监测表需要 at（含时区）或 elapsed_s 及带单位的读数列，重名指标须先选定来源")
    clock, = clocks
    first = None
    for row in rows:
        if len(row) <= clock:
            trace.skipped += 1
            continue
        if hw:
            if row[0].strip().casefold() == names[0]:
                if [h.strip().casefold() for h in row] != names:
                    raise ValidationError("监测中途更换了表头，请分段导入")
                continue
            if not row[0].strip():
                continue  # HWiNFO repeats its header and may append a hardware descriptor.
            at = _local_clock(row[0], row[clock])
            first = first or at
            if zone:
                trace.origin = first.replace(tzinfo=zone).astimezone(timezone.utc)
            elapsed = (at - first).total_seconds()
        elif names[clock] == "elapsed_s":
            elapsed = float(row[clock])
            trace.origin = start
        else:
            at = timestamp(row[clock])
            if not at:
                raise ValidationError("监测时间需要日期和时区，只有相对时间请使用 elapsed_s")
            first = trace.origin = first or at
            elapsed = (at - first).total_seconds()
        if trace.count and elapsed == trace.duration:
            raise ValidationError("监测时间重复，请保留同一次记录并核对时间精度")
        values = {}
        for i, key, scale in columns:
            if i >= len(row) or row[i] is None:
                continue
            number = measured(key, row[i], scale)
            if number is not None:
                values[key] = number
            elif key == "packet_loss_pct" and str(row[i]).strip().lower() not in ("", "na", "n/a", "-"):
                raise ValidationError("丢包率应为 0 到 100 的百分数，请核对记录和单位")
        trace.append(elapsed, values)
    return _finish_import(trace, incident_at, streams)


def _presentmon(header, rows, start, zone, incident_at=None, streams=None):
    """One process and swap chain only. Never export their identity."""
    names = [h.strip().lower() for h in header]
    if len(names) != len(set(names)):
        raise ValidationError("PresentMon 列名重复，请选择同一版导出格式")
    trace = Trace("presentmon")
    stream = None
    clock = next((v for v in ("cpustartdatetime", "timeindatetime", "cpustarttimeinseconds", "timeinseconds",
                              "cpustarttime", "cpustarttimeinms", "cpustartqpctime", "cpustartqpctimeinms",
                              "timeinms") if v in names), None)
    if not clock:
        raise ValidationError("缺少可换算的逐帧时间，原始 QPC 计数无法直接换算，请使用秒、毫秒或日期时间导出")
    first = None
    for row in rows:
        fields = dict(zip(names, row))
        app = re.split(r"[\\/]", fields.get("application", ""))[-1].strip().casefold()
        if app not in {"x6game.exe", "x6game-win64-shipping.exe", "infinitynikki.exe", "infinitynikki-win64-shipping.exe"}:
            continue
        identity = (app, fields.get("processid"), fields.get("swapchainaddress"))
        if stream is not None and identity != stream:
            raise ValidationError("有多个游戏进程或交换链，请只导入其中一组连续的游戏帧")
        stream = identity
        stamp = fields.get(clock, "").strip()
        if stamp.casefold() in ("", "na", "n/a"):
            trace.skipped += 1
            continue
        if clock.endswith("datetime"):
            at = _local_clock(*stamp.replace("T", " ").split(maxsplit=1))
            first = first or at
            elapsed = (at - first).total_seconds()
            if zone:
                trace.origin = first.replace(tzinfo=zone).astimezone(timezone.utc)
        elif "qpc" in clock or clock == "timeinms":
            value = float(stamp)
            if first is None:
                first = value
            elapsed = (value - first) / 1000
        else:
            trace.origin = start
            elapsed = float(stamp) / (1 if clock.endswith("seconds") else 1000)
        kind = fields.get("frametype", "").strip().lower()
        display = measured("frame_ms", fields.get("displayedtime", fields.get("msbetweendisplaychange")))
        application = measured("frame_ms", fields.get("frametime", fields.get("msbetweenappstart")))
        present = measured("frame_ms", fields.get("msbetweenpresents"))
        intervals = {}
        if display and fields.get("dropped", "").strip().lower() not in ("1", "true"):
            intervals["display"] = display
        if present:
            intervals["present"] = present
        if kind in ("intel xess-fg", "intel xefg", "amd afmf", "amd fsr-fg", "generated", "nvidia dlss-fg"):
            if "display" in intervals:
                intervals["generated"] = display
        elif kind != "repeated" and application:
            key = "application" if kind == "application" else "cpu"
            intervals[key] = application
            if key == "cpu":
                trace.warnings.add("frame_type")
        busy = measured("gpu_busy_ms", fields.get("gpubusy", fields.get("msgpuactive")))
        trace.append(elapsed, {"gpu_busy_ms": busy} if busy is not None else {}, intervals)
    return _finish_import(trace, incident_at, streams)


def _rows(reader):
    cells = 0
    for index, row in enumerate(reader):
        cells += len(row)
        if index >= MAX_SAMPLES or cells > MAX_CELLS or len(row) > MAX_COLUMNS:
            raise ValidationError("监测表太大，请只保留相关时段与指标")
        if row and any(row):
            yield row


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValidationError("JSON 出现重复字段")
    return result


def _bad_number(_):
    raise ValidationError("监测文件出现非有限数值")


def _json_table(content, start, incident_at=None, streams=None):
    payload = json.loads(content, object_pairs_hook=_unique, parse_constant=_bad_number)
    rows = payload.get("samples") if isinstance(payload, dict) else payload
    if not isinstance(rows, list) or not 0 < len(rows) <= MAX_SAMPLES or not all(isinstance(r, dict) for r in rows):
        raise ValidationError("监测 JSON 需要非空 samples 数组")
    clock = "at" if "at" in rows[0] else "elapsed_s"

    def projected():
        for row in rows:
            readings = row.get("readings", row)
            if (clock not in row or ("at" in row and "elapsed_s" in row) or
                    not isinstance(readings, dict) or isinstance(row[clock], bool)):
                raise ValidationError("请统一监测记录的时间列，并检查读数格式")
            yield [row[clock], *(readings.get(k) for k in COUNTERS)]
    return _tabular([clock, *COUNTERS], projected(), start=start, incident_at=incident_at, streams=streams)


def summarize_observations(rows, *, incident_at=None):
    """Player-verified readings transcribed from one source, without a temporary file."""
    if not isinstance(rows, list) or not 1 <= len(rows) <= 300:
        raise ValueError("每次只整理同一来源的 1 至 300 组有效读数")
    trace = None
    for row in rows:
        reading = normalize_observations({"monitor": row})["monitor"]
        when = timestamp(row.get("at"))
        if when is None:
            raise ValueError("多组读数请逐项确认日期、时间和时区")
        if trace is None:
            trace = Trace(reading["source"])
            trace.origin = when
        elapsed = (when - trace.origin).total_seconds()
        if reading["source"] != trace.source or (trace.count and elapsed <= trace.duration):
            raise ValueError("请按时间顺序整理同一来源的读数，不合并设备或重复时间")
        trace.append(elapsed, reading["readings"])
    return _finish_import(trace, incident_at)


def validate_monitor_options(*, start_at=None, offset=None, gpu_index=None):
    start = timestamp(start_at)
    zone = _zone(offset)
    if gpu_index is not None and (type(gpu_index) is not int or not 1 <= gpu_index <= 16):
        raise ValidationError("同名显卡列的序号应为 1 至 16")
    if start_at is not None and start is None:
        raise ValidationError("监测起点需包含日期与时区")
    return start, zone


def load_monitors(paths, *, incident_at=None, **options):
    """Pair channels in memory before reducing separate traces to public summaries."""
    streams = []
    traces = [load_monitor(path, incident_at=incident_at, _streams=streams, **options) for path in paths]
    paired = pair_channels(streams, incident_at)
    if paired:
        target = next(t for t in traces if "game_ping_ms" in t["metrics"]
                      and (paired["cross_file"] or "fps" in t["metrics"]))
        target["game_timing"] = paired
    return traces


def load_monitor(path, *, start_at=None, offset=None, gpu_index=None, game_root=None, steam_libraries=None,
                 incident_at=None, _streams=None):
    start, zone = validate_monitor_options(start_at=start_at, offset=offset, gpu_index=gpu_index)
    data, suffix = _read(path, game_root, steam_libraries)
    try:
        content = _decode(data)
        if suffix == ".json":
            return _json_table(content, start, incident_at, _streams)
        dialect = max((",", ";", "\t"), key=content.partition("\n")[0].count)
        reader = csv.reader(io.StringIO(content, newline=""), delimiter=dialect, strict=True)
        header = next(reader)
        if not 2 <= len(header) <= MAX_COLUMNS:
            raise ValidationError("监测表缺少列名或列数过多")
        if not header[0].strip() and any(_SENSOR_PATTERN.fullmatch(x.lower()) for x in header[1:]):
            return _sensor_csv(header, _rows(reader), zone, gpu_index, incident_at)
        if "application" in [h.strip().casefold() for h in header]:
            return _presentmon(header, _rows(reader), start, zone, incident_at, _streams)
        return _tabular(header, _rows(reader), start=start, zone=zone, gpu_index=gpu_index,
                        incident_at=incident_at, streams=_streams)
    except ValidationError:
        raise
    except (ValueError, TypeError, OverflowError, StopIteration, UnicodeError, RecursionError, csv.Error):
        raise ValidationError("监测文件格式或数值有误，请重新导出同一次连续记录") from None
