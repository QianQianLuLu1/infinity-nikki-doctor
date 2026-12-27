"""Read-only, non-authoritative context. These references never enter the evidence or action planner."""
from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path
import re

from scripts.parse_driver_versions import release_version
from scripts.parse_official_snapshot import extract_https_host, _version_number
from scripts.parse_quality_budget import gpu_model
from scripts.player_context import timestamp
from scripts.triage_evidence import driver_target

_ASSETS = Path(__file__).resolve().parents[1] / "assets"
_HOSTS = {"driver_issues": {"us.download.nvidia.com", "www.amd.com", "www.intel.cn"},
          "version_notes": {"infinitynikki.nuanpaper.com", "infinitynikki.infoldgames.com"},
          "public_cases": {"steamcommunity.com"}}
_MODELS = {"RTX50": r"RTX50\d{2}(?:TI|SUPER|TISUPER)?(?:LAPTOP|MOBILE)?",
           "Radeon": r"RX\d{3,4}(?:XT|XTX|GRE|M)?(?:LAPTOP|MOBILE)?",
           "ArcAB": r"ARC[AB]\d{3}M?"}
_MAX_AGE = timedelta(days=30)


def _valid_item(key, row):
    if key == "driver_issues":
        vendor, versions = row["vendor"], row["versions"]
        expected = {"NVIDIA": "RTX50", "AMD": "Radeon", "Intel": "ArcAB"}
        return (vendor in expected and row["models"] == expected[vendor]
                and row["kind"] in ("vendor_issue", "vendor_caution")
                and isinstance(versions, list) and bool(versions)
                and all(isinstance(v, str) and release_version(vendor, v) for v in versions)
                and (row.get("fixed_in") is None or row["fixed_in"] in versions))
    if key == "public_cases":
        return (row["outcome"] in ("mixed", "recurred", "inconclusive")
                and (row["game_version"] is None or _season(row["game_version"]))
                and re.fullmatch(r"https://steamcommunity\.com/app/3164330/discussions/0/[0-9]+/", row["url"]))
    if not _season(row["game_version"]):
        return False
    if row["status"] == "maintenance":
        start, end = timestamp(row["start"]), timestamp(row["end"])
        return row["region"] in ("cn", "global") and start and end and start < end
    return row["status"] == "fixed_in_version_notes" and row["fixed_in_version"] == row["game_version"]


def _catalog(key):
    """No configurable location, external lookup or new file if an asset is missing."""
    if key not in _HOSTS:
        return {}, []
    try:
        raw = json.loads((_ASSETS / (key + ".json")).read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("schema_version") != "v1" or not isinstance(raw["items"], list):
            return {}, []
        reviewed = date.fromisoformat(raw["reviewed_on"])
        if not raw["items"] or (key == "version_notes" and not _season(raw["through_version"])):
            return {}, []
        links = (json.loads((_ASSETS / "official_links.json").read_text(encoding="utf-8"))
                 if key == "version_notes" else {})
        entries, ids = [], set()
        for row in raw["items"]:
            if not isinstance(row, dict):
                return {}, []
            url = links[row["source_link_key"]]["url"] if key == "version_notes" else row["url"]
            if (extract_https_host(url) not in _HOSTS[key] or any(c in url for c in "?#")
                    or date.fromisoformat(row["published_at"]) > reviewed
                    or not all(isinstance(row[k], str) and row[k] for k in ("id", "en", "zh"))
                    or row["id"] in ids or not isinstance(row["branches"], list)
                    or not row["branches"] or not all(isinstance(b, str) for b in row["branches"])
                    or not _valid_item(key, row)):
                return {}, []
            ids.add(row["id"])
            entries.append(dict(row, url=url, reviewed_on=reviewed.isoformat()))
        return raw, entries
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return {}, []


def _same_game(observed, version):
    return bool(_season(observed) and _season(version) and (observed == version or observed.startswith(version + ".")))


def _season(version):
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,4}", version):
        return ()
    return tuple(map(int, version.split(".")[:2]))


def _relevant(row, scene, branch):
    return branch in row["branches"] and (not row.get("scenario") or row["scenario"] == scene)


def _in_window(row, report):
    incident = timestamp((report.get("input") or {}).get("incident_at"))
    start, end = timestamp(row.get("start")), timestamp(row.get("end"))
    return bool(start and incident and end and start <= incident < end
                and row.get("region") == (report.get("network") or {}).get("region"))


def _personal(summaries, branch, scene, version, now):
    """Use at most one matching, validated observation per selection. Never copy a full round."""
    result = []
    if branch == "unknown":
        return result
    for summary in summaries:
        for row in [summary, *reversed(summary["history"])]:
            test = row["test"]
            if (row["branch"] != branch or row["system_stop"] or not now or timestamp(row["diagnosed_at"]) > now
                    or test.get("test_at") and timestamp(test["test_at"]) > now
                    or test["scenario"] not in ("unknown", scene) and scene != "unknown"
                    or version and test["game_version"] and _season(version) != _season(test["game_version"])):
                continue
            record = {k: test[k] for k in ("scenario", "game_version", "minutes", "runs", "outcome", "changes", "same_scene")}
            if record not in result:
                result.append(record)
            break
    return result


def _fresh(stamp, now):
    checked = timestamp(stamp)
    return bool(checked and now and checked <= now and now - checked <= _MAX_AGE)


def knowledge_for(report, summaries=()):
    """Only match an unambiguous current adapter. A publication date never establishes installation."""
    result = {"drivers": [], "versions": [], "public": [], "personal": [], "refresh": []}
    scope = report.get("analysis", {}).get("scope") or {}
    if scope.get("system_stop") or scope.get("fatal_hardware_error"):
        return result
    triage, test = report.get("triage") or {}, report.get("test_info") or {}
    review = report.get("reference_review") or {}
    branch = triage.get("branch")
    scene = test.get("scenario")
    if scene in ("unknown", None):
        scene = triage.get("scenario") or "unknown"
    version = test.get("game_version") or review.get("game_version")
    now = timestamp(report.get("generated_at_utc"))
    result["personal"] = _personal(summaries, branch, scene, version, now)
    needs = result["refresh"]
    catalog, notes = _catalog("version_notes")
    driver_data, drivers = _catalog("driver_issues")
    cases, public = _catalog("public_cases")
    for key, data in (("versions", catalog), ("drivers", driver_data), ("public", cases)):
        if not data:
            needs.append(key + "_unavailable")
        elif not now or not timedelta() <= now.date() - date.fromisoformat(data["reviewed_on"]) <= _MAX_AGE:
            needs.append(key + "_stale")
    announcements = (report.get("official_verification") or {}).get("sources") or []
    current = any(row.get("category") in ("known_issue", "announcement") and row.get("content_access") == "full_text"
                  and row.get("published_at") and _same_game(version, _version_number(row.get("applicable_version")))
                  and _fresh(row.get("retrieved_at"), now) for row in announcements)
    if not current and _season(version) > _season(catalog.get("through_version")):
        needs.append("new_version")
    for row in notes:
        if not _relevant(row, scene, branch) or not _same_game(version, row["game_version"]):
            continue
        if row["status"] == "maintenance" and not _in_window(row, report):
            continue
        result["versions"].append(row)
    for row in public:
        if _relevant(row, scene, branch) and (not version or not row.get("game_version")
                                               or _same_game(version, row["game_version"])):
            result["public"].append(row)

    if scope.get("adapter_mismatch") or scope.get("historical") or scope.get("driver_changed_since_log"):
        return result
    runtime = scope.get("adapter_runtime_info") or {}
    target = driver_target({"gpu": report.get("gpu"), "crash_evidence": {"adapter_runtime_info": runtime}})
    if not target or not any(branch in row["branches"] for row in drivers):
        return result
    card, vendor = target
    vendor = {"nvidia": "NVIDIA", "amd": "AMD", "intel": "Intel"}[vendor]
    version_label = release_version(vendor, card.get("driver_version"))
    model = gpu_model(card.get("name") or "")[0]
    if (runtime.get("driver_version_internal") or runtime.get("driver_version_unified")) and scope.get("driver_changed_since_log") is None:
        needs.append("driver_uncertain")
        return result
    known = [row for row in drivers if row["vendor"] == vendor and version_label in row["versions"]]
    online = any(row.get("kind") == "vendor" and row.get("publisher") == vendor and row.get("state") == "matched"
                 and version_label and release_version(vendor, row.get("driver_version")) == version_label
                 and _fresh(row.get("retrieved_at"), now) for row in review.get("sources") or [])
    if not known and not online and card.get("driver_version"):
        needs.append("driver_unlisted")
    for row in known:
        if branch in row["branches"] and re.fullmatch(_MODELS[row["models"]], model):
            state = ("listed_fixed" if row.get("fixed_in") == version_label else
                     "caution" if row.get("kind") == "vendor_caution" else "conditional")
            result["drivers"].append(dict(row, driver_version=version_label, state=state))
    return result
