"""Read-only monthly medians of comparable, validated health history measurements."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from statistics import median
from typing import NamedTuple

from scripts.player_context import timestamp
from scripts.scene_guidance import SCENES
from scripts.triage_symptom_branches import NETWORK_BRANCHES


class _Series(NamedTuple):
    metric: str
    source: str
    basis: str
    device: tuple
    scenario: str
    version: str
    resolution: tuple
    target_fps: int
    branch: str
    settings: tuple


def _measurement_time(row, since, now):
    """An undated recording is grouped by report month, apart from timed series."""
    diagnosed = timestamp(row.get("diagnosed_at"))
    if not diagnosed or not since <= diagnosed <= now:
        return None
    test = row["test"]
    start, end = timestamp(test.get("test_at")), diagnosed
    if test.get("test_at") is not None:
        if not start or not test.get("minutes") or not since <= start <= diagnosed:
            return None
        duration = timedelta(minutes=test["minutes"])
        if diagnosed - start < duration:
            return None
        end = start + duration
    if row.get("incident_at") is not None:
        # A hang or stalled loading screen may have inherited an unrelated old crash time.
        if not (row["branch"].startswith("crash_") or row["branch"] in ("performance", *NETWORK_BRANCHES)):
            return None
        at = timestamp(row["incident_at"])
        if not at or not (start or since) <= at <= end:
            return None
        return at, "incident"
    return (start, "test") if start else (diagnosed, "report")


def _measurements(row):
    perf, device, test = row["performance"], row["device"], row["test"]
    if (not all(device.get(k) for k in ("cpu", "gpu", "driver_version", "ram_gb", "os_build"))
            or not perf.get("target_fps") or not perf.get("resolution") or not test.get("game_version")
            or test.get("scenario") not in SCENES or test["scenario"] == "unknown" or test.get("same_scene") is False):
        return
    if "display_fps" in perf:
        yield "display_fps", "display", perf["display_fps"]
    for metric, field in (("sample_fps", "fps"), ("vram_mb", "vram_mb")):
        if metric not in perf:
            continue
        matches = [r for r in row["readings"] if field in r["values"]]
        if len(matches) == 1 and matches[0]["values"][field] == perf[metric]:
            yield metric, matches[0]["source"], perf[metric]


def performance_series(rows, *, since, now):
    """Count each measurement once, with an explicit gap between nonadjacent months."""
    measurements = {}
    for row in rows:
        if row.get("kind") != "diagnosis" or row.get("system_stop"):
            continue
        timing = _measurement_time(row, since, now)
        if not timing:
            continue
        at, basis = timing
        perf, test = row["performance"], row["test"]
        for metric, source, value in _measurements(row):
            group = _Series(metric, source, basis, tuple(sorted(row["device"].items())), test["scenario"],
                            test["game_version"], tuple(perf["resolution"]), perf["target_fps"],
                            row["branch"], tuple(sorted(row["settings"].items())))
            key = (at, basis, metric)
            # Contradictory reports cannot establish which value or context is correct.
            if measurements.setdefault(key, (group, value)) != (group, value):
                measurements[key] = None

    series = defaultdict(lambda: defaultdict(list))
    for (at, _, _), item in measurements.items():
        if item is not None:
            group, value = item
            series[group][at.astimezone().strftime("%Y-%m")].append(value)
    result = []
    for group, monthly in sorted(series.items()):
        if len(monthly) < 2:
            continue
        points = [dict(month=m, median=median(values), count=len(values)) for m, values in sorted(monthly.items())]
        result.append(dict(group._asdict(), points=points, window="before" if group.basis == "incident" else "whole",
                           resolution=list(group.resolution), device=dict(group.device), settings=dict(group.settings)))
    return result
