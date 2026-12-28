"""Supplemental citations are read-only leads. They never participate in game tier verification."""
from __future__ import annotations

import re
from datetime import date, timedelta

from scripts.parse_driver_versions import matches
from scripts.parse_official_snapshot import publication_host, _valid_date_str, _retrieved_time, _version_number


_VENDOR = {"nvidia.com": "NVIDIA", "nvidia.cn": "NVIDIA", "amd.com": "AMD",
           "intel.com": "Intel", "intel.cn": "Intel", "learn.microsoft.com": "Microsoft",
           "support.microsoft.com": "Microsoft", "dev.epicgames.com": "Epic", "issues.unrealengine.com": "Epic"}
_SOURCE_LIMIT = 24
_INTERESTS = {
    "login_fail": {"network"}, "disconnect": {"network"}, "high_latency": {"network"},
    "launch_fail": {"graphics", "runtime", "overlay"}, "update_fail": {"network", "loading"},
    "loading_stall": {"loading", "network", "performance"}, "crash_scene": {"loading", "graphics", "overlay"},
    "performance": {"performance", "graphics", "loading", "overlay"},
    "app_hang": {"performance", "graphics", "loading", "overlay"},
    "crash_on_exit": {"graphics", "overlay"},
}


def vendor_publisher(url):
    """An allowed domain may also host public forums and player-authored Q&A."""
    host = publication_host(url)
    if not host or any(char in url for char in "?#"):
        return None
    return next((label for suffix, label in _VENDOR.items()
                 if host == suffix or host.endswith("." + suffix)), None)


def reviewed_vendor_sources(rows):
    """Re-check pre-upgrade normalized citations before displaying or reusing them."""
    if not isinstance(rows, list):
        return []
    return [row for row in rows[:_SOURCE_LIMIT]
            if isinstance(row, dict) and row.get("kind") == "vendor"
            and row.get("publisher") and vendor_publisher(row.get("url")) == row["publisher"]]


def _normal(row, checked, observed, adapter):
    kind, url, title = row.get("kind"), row.get("url"), row.get("title")
    vendor = vendor_publisher(url)
    if (kind != "vendor" or not vendor or not isinstance(title, str)
            or not 1 <= len(title.strip()) <= 160 or re.search(r"[\x00-\x1f<>\x60\\]|https?://", title, re.I)):
        return
    retrieved = _retrieved_time(row.get("retrieved_at"))
    if (not retrieved or not re.search(r"(?:Z|[+-]\d{2}:\d{2})$", row["retrieved_at"])
            or row.get("content_access") not in ("full_text", "snippet_only")):
        return
    published = _valid_date_str(row.get("published_at"))
    if not checked or not published or retrieved > checked or retrieved.date().isoformat() < published:
        return
    game, driver = row.get("game_version"), row.get("driver_version")
    for version in (game, driver):
        if version is not None and (not isinstance(version, str) or not re.fullmatch(r"\d{1,5}(?:\.\d{1,5}){1,4}", version)):
            return
    state = "matched"
    if row.get("content_access") != "full_text":
        state = "snippet"
    elif checked - retrieved > timedelta(days=30):
        state = "stale"
    elif (game and observed and game != observed and not observed.startswith(game + ".")
          or vendor in ("Intel", "NVIDIA", "AMD") and adapter.get("vendor") not in (vendor, None, "unknown")
          or driver and matches(adapter.get("vendor"), driver, adapter.get("driver_version")) is False):
        state = "conflict"
    elif ((not game and not driver) or (game and not observed) or (driver and matches(adapter.get("vendor"), driver, adapter.get("driver_version")) is None)
          or (vendor in ("Intel", "NVIDIA", "AMD") and (not driver or adapter.get("vendor") != vendor))):
        state = "unconfirmed"
    return {"kind": kind, "publisher": vendor, "title": title.strip(), "url": url, "topic": row["topic"],
            "state": state, "game_version": game, "driver_version": driver,
            "published_at": published, "retrieved_at": retrieved.isoformat()}


def review_references(snapshot, official, *, branch, game_version=None, adapter=None):
    """Reject unrelated or misleading sources. Only the host has access to live web content."""
    checked = _retrieved_time(official.get("checked_at"))
    data = snapshot or {}
    online = data.get("verification_status") in ("verified", "partial")
    raw_version = data.get("game_version_observed")
    observed = game_version or (_version_number(raw_version[:100]) if online and isinstance(raw_version, str) else None)
    wanted = _INTERESTS.get(branch, {"graphics", "overlay", "performance"}) | {"system"}
    sources, seen = [], set()
    raw = data.get("reference_sources")
    for item in raw[:_SOURCE_LIMIT] if online and isinstance(raw, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("topic"), str) or item["topic"] not in wanted:
            continue
        clean = _normal(item, checked, observed, adapter or {})
        if clean and clean["url"] not in seen:
            seen.add(clean["url"])
            sources.append(clean)
    base = official.get("tier_source") or {}
    version = _version_number(base.get("applicable_version"))
    published = _valid_date_str(base.get("published_at"))
    reviewed = _valid_date_str(base.get("reviewed_on"))
    if not (reviewed and published and checked and published <= reviewed <= checked.date().isoformat()):
        reviewed = None
    needs_check = bool(base.get("origin") == "builtin_baseline" and checked and published and
                       (checked.date() - date.fromisoformat(reviewed or published)).days > 30)
    return {"sources": sources, "version_mismatch": bool(observed and version and
            observed.split(".")[:2] != version.split(".")[:2]), "baseline_review_due": needs_check,
            "baseline_reviewed_on": reviewed, "game_version": observed, "topics": sorted(wanted)}
