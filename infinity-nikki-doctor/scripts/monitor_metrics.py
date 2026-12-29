"""Bounded time series for offline reports. No device IDs, file names or original rows."""
from __future__ import annotations

from array import array
from bisect import bisect_left, bisect_right
from math import ceil, isfinite
from statistics import fmean, median

from scripts.player_context import METRICS, timestamp
from scripts.validate import ValidationError


COUNTERS = {
    **METRICS,
    "gpu_busy_ms": ("GPU 工作时长", "GPU busy time", "ms", 60000),
    "available_mb": ("可用内存", "Available RAM", "MB", 4194304),
    "pages_sec": ("换页速率", "Paging", "pages/s", 1e9),
    "disk_queue": ("磁盘队列", "Disk queue", "", 1e6),
    "pagefile_pct": ("分页文件占用", "Page file", "%", 100),
    "engine_pct": ("最忙 GPU 引擎", "Busiest GPU engine", "%", 100),
}
MAX_SAMPLES = 250_000
MAX_POINTS = 96
WINDOW_SECONDS = 30
_PAIRS = {"gpu_fps": ("gpu_pct", "fps"), "gpu_thermal": ("gpu_c", "gpu_mhz"),
          "gpu_power": ("gpu_w", "fps"), "cpu_power": ("cpu_w", "fps"),
          "cpu_thermal": ("cpu_c", "cpu_mhz")}


def _aligned(times):
    return [code for code, (left, right) in _PAIRS.items()
            if left in times and right in times and times[left] == times[right]]


def measured(key, value, multiplier=1):
    if isinstance(value, bool):
        return None
    try:
        text = str(value).strip().replace(",", ".")
        if key == "packet_loss_pct":
            text = text.removesuffix("%")
        number = float(text) * multiplier
    except (ValueError, OverflowError):
        return None
    if isfinite(number) and (.001 if key == "frame_ms" else 0) <= number <= COUNTERS[key][3]:
        return number
    return None


def compact(times, values):
    """Preserve local extremes (including short spikes) in their original order."""
    if len(times) <= MAX_POINTS:
        indices = range(len(times))
    else:
        width = (len(times) - 2 + (MAX_POINTS - 2) // 2 - 1) // ((MAX_POINTS - 2) // 2)
        indices = [0]
        for start in range(1, len(times) - 1, width):
            window = range(start, min(start + width, len(times) - 1))
            indices.extend(sorted({min(window, key=values.__getitem__), max(window, key=values.__getitem__)}))
        indices.append(len(times) - 1)
    return [[round(times[i], 4), round(values[i], 3)] for i in indices]


def frame_stats(times, intervals, *, subset=False, chart=True):
    """Nearest-rank percentiles, 1% low = reciprocal of mean slowest 1% interval."""
    ordered = sorted(intervals)
    n = len(ordered)
    limit = max(50., 2 * median(ordered))
    return {
        "count": n, "avg_fps": None if subset else round(1000 / fmean(ordered), 2),
        "low_1": round(1000 / fmean(ordered[-ceil(n / 100):]), 2) if n >= 100 and not subset else None,
        "p95_ms": round(ordered[ceil(n * .95) - 1], 3) if n >= 20 else None,
        "p99_ms": round(ordered[ceil(n * .99) - 1], 3) if n >= 100 else None,
        "max_ms": round(ordered[-1], 3), "long_limit_ms": round(limit, 3),
        "long_count": sum(v > limit for v in ordered), **({"points": compact(times, intervals)} if chart else {}),
    }


def _stats(times, values, *, key=None, chart=False):
    stats = {"count": len(values), "min": round(min(values), 3), "max": round(max(values), 3),
             "avg": round(fmean(values), 3)}
    if chart:
        stats["points"] = compact(times, values)
    if key in ("game_ping_ms", "packet_loss_pct"):
        stats["last_s"] = round(times[-1], 4)
        stats["peak_s"] = round(times[values.index(max(values))], 4)
    if key == "game_ping_ms":
        # Short adjacent pairs only. Missing samples and a late restart cannot
        # be interpreted as a sudden jump or as a count of dropped packets.
        steps = [abs(values[i]-values[i-1]) for i in range(1, len(times))
                 if 0 < times[i] - times[i-1] <= 5]
        if steps:
            stats.update(step_count=len(steps), mean_step_ms=round(fmean(steps), 3),
                         max_step_ms=round(max(steps), 3))
    if key == "packet_loss_pct":
        spans, last, count, runs = [], None, 0, 0
        for when, pct in zip(times, values):
            if pct <= 0:
                last = None
                continue
            count += 1
            if last is None or when - last > 5:
                runs += 1
                if len(spans) < 6:
                    spans.append([round(when, 4), round(when, 4)])
            elif runs <= len(spans):
                spans[-1][1] = round(when, 4)
            last = when
        stats.update(positive_samples=count, span_count=runs, positive_spans_s=spans)
    if len(values) >= 6 and times[-1] - times[0] >= 10:
        edge = len(values) // 3
        stats["delta"] = round(median(values[-edge:]) - median(values[:edge]), 3)
    return stats


class Trace:
    def __init__(self, source):
        self.source = source
        self.origin = None
        self.first = None
        self.duration = 0.
        self.count = self.skipped = 0
        self.warnings = set()
        self.series = {}
        self.frames = {}
        self.intervals = {}

    def frame(self, key, seconds, interval):
        if key not in self.intervals:
            self.intervals[key] = (array("d"), array("d"))
        times, values = self.intervals[key]
        times.append(seconds)
        values.append(interval)

    def append(self, seconds, data, intervals=None):
        if self.count >= MAX_SAMPLES:
            raise ValidationError("监测样本过多，请只选故障前后的记录")
        if not isfinite(seconds) or not 0 <= seconds <= 86400 or seconds < self.duration:
            raise ValidationError("监测时间有倒序或跨度超过一天，请选择同一次监测的连续片段")
        if not data and not intervals:
            self.skipped += 1
            return
        if self.first is None:
            self.first = seconds
        self.count += 1
        self.duration = seconds
        for label, value in (intervals or {}).items():
            self.frame(label, seconds, value)
        for key, number in data.items():
            if key not in self.series:
                self.series[key] = (array("d"), array("d"))
            times, values = self.series[key]
            times.append(seconds)
            values.append(number)

    def _window(self, offset, *, after):
        """Summarize raw observations before chart decimation. The event belongs to the first window."""
        segment = {"metrics": {}, "frames": {}}
        sampled = {}
        for kind, source in (("metrics", self.series), ("frames", self.intervals)):
            for key, (times, values) in source.items():
                if kind == "frames" and key != "display":
                    continue
                split = bisect_right(times, offset)
                lo = split if after else bisect_left(times, offset - WINDOW_SECONDS)
                hi = bisect_right(times, offset + WINDOW_SECONDS) if after else split
                if lo < hi:
                    if kind == "metrics":
                        sampled[key] = times[lo:hi]
                    segment[kind][key] = (_stats(times[lo:hi], values[lo:hi], key=key) if kind == "metrics"
                                          else frame_stats(times[lo:hi], values[lo:hi], chart=False))
        segment["aligned_pairs"] = _aligned(sampled)
        return segment

    def finish(self, incident_at=None):
        for key, (times, values) in self.intervals.items():
            self.frames[key] = frame_stats(times, values, subset=key == "generated")
        if not self.count:
            raise ValidationError("没有可识别的有效监测读数，请核对列名、时间、单位与显卡选择")
        metrics = {key: _stats(*series, key=key, chart=True) for key, series in self.series.items()}
        window = {}
        when = timestamp(incident_at)
        if self.origin and when:
            offset = (when - self.origin).total_seconds()
            if self.first <= offset <= self.duration:
                streams = (*self.series.values(), *self.intervals.values())
                if any(bisect_left(ts, offset - 5) < bisect_right(ts, offset + 5) for ts, _ in streams):
                    window = {"window": {"at_utc": when.isoformat(), "seconds": WINDOW_SECONDS,
                                         "before": self._window(offset, after=False),
                                         "after": self._window(offset, after=True)}}
                else:
                    self.warnings.add("gap")
        if not self.origin:
            self.warnings.add("relative")
        return {"source": self.source, "start_utc": self.origin.isoformat() if self.origin else None,
                "first_s": round(self.first, 4), "duration_s": round(self.duration, 4),
                "aligned_pairs": _aligned({k: v[0] for k, v in self.series.items()}),
                "sample_count": self.count, "skipped": self.skipped,
                "warnings": sorted(self.warnings), "metrics": metrics, "frames": self.frames, **window}
