"""Read-only counts from the selected, validated health history. Never access the store."""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import timedelta
from math import ceil

from scripts.player_context import timestamp
from scripts.scene_guidance import SCENES
from scripts.triage_symptom_branches import BRANCHES, NETWORK_BRANCHES


# Other branches can carry a timestamp from an unrelated earlier crash.
_TYPES = {name: "crash" for name in BRANCHES if name.startswith("crash_")}
_TYPES.update({name: name for name in ("performance", *NETWORK_BRANCHES)})


def history_events(entries, *, since, now):
    """One incident per symptom family and UTC second, regardless of report order."""
    scenes = defaultdict(set)
    for entry in entries:
        family = _TYPES.get(entry.get("branch"))
        if not family or entry.get("kind") != "diagnosis" or entry.get("system_stop"):
            continue
        at = timestamp(entry.get("incident_at"))
        diagnosed = timestamp(entry.get("diagnosed_at"))
        if not at or not diagnosed or not since <= at <= diagnosed <= now:
            continue
        known = scenes[at.isoformat(timespec="seconds"), family]
        scene = entry["test"]["scenario"]
        if scene in SCENES and scene != "unknown":
            known.add(scene)
    return [dict(type=family, at=at, scenario=next(iter(known)) if len(known) == 1 else "unknown")
            for (at, family), known in sorted(scenes.items())]


def recurrence_notes(events, *, now, since, current=None):
    """Show all recurring symptoms on request, or only a newly observed symptom in a diagnosis."""
    since = max(since, now - timedelta(days=30))
    days = max(1, ceil((now - since) / timedelta(days=1)))
    groups = defaultdict(list)
    for event in events:
        if since <= timestamp(event["at"]) <= now:
            groups[event["type"]].append(event)
    if current is not None:
        fresh = history_events([current], since=since, now=now)
        if not fresh:
            return []
        latest = fresh[0]
        family = latest["type"]
        previous = groups[family]
        if not previous or latest["at"] <= previous[-1]["at"]:
            return []
        groups = {family: [*previous, latest]}

    notes = []
    for family, rows in groups.items():
        if len(rows) < 2:
            continue
        # A tie between repeated scenes favors the most recently reported one.
        scenes = Counter(row["scenario"] for row in reversed(rows) if row["scenario"] != "unknown")
        scene, count = scenes.most_common(1)[0] if scenes else ("unknown", 0)
        notes.append(dict(type=family, count=len(rows), days=days, dates=[row["at"] for row in reversed(rows[-3:])],
                          scenario=scene if count >= 2 else "unknown", scene_count=count if count >= 2 else 0))
    return sorted(notes, key=lambda row: row["dates"][0], reverse=True)


def retest_events(entries, *, since, now, events=None):
    """Merge retests by start time, optionally reusing history_events for this same selection."""
    if events is None:
        entries = list(entries)
        events = history_events(entries, since=since, now=now)
    faults = defaultdict(list)
    for event in events:
        faults[event["type"]].append(timestamp(event["at"]))
    tests = {}
    for row in entries:
        if row.get("kind") not in ("diagnosis", "feedback") or row.get("system_stop"):
            continue
        test = row["test"]
        outcome = test.get("outcome")
        if outcome not in ("recurred", "no_recurrence", "inconclusive"):
            continue
        start = timestamp(test.get("test_at"))
        diagnosed = timestamp(row.get("diagnosed_at"))
        if not start or not diagnosed or not since <= start <= diagnosed <= now:
            continue
        # A player may report a completed test without specifying a duration.
        # Do not stretch that window up to the (possibly much later) report time.
        duration = timedelta(minutes=test.get("minutes") or 0)
        if diagnosed - start < duration:
            continue
        if outcome == "no_recurrence":
            times = faults[_TYPES.get(row.get("branch"))]
            index = bisect_left(times, start)
            if index < len(times) and times[index] - start <= duration:
                outcome = "inconclusive"
        key = start.isoformat(timespec="seconds")
        if key in tests and tests[key] != outcome:
            outcome = "inconclusive"
        tests[key] = outcome
    return [dict(at=key, outcome=outcome) for key, outcome in sorted(tests.items())]
