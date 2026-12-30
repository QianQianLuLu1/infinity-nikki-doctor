"""Read-only, non-authoritative context. These references never enter the evidence or action planner."""
from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path
import re

from scripts.actions_approval import new_plan
from scripts.parse_driver_versions import release_version
from scripts.parse_official_snapshot import publication_host, _version_number
from scripts.parse_quality_budget import gpu_model
from scripts.parse_references import reviewed_vendor_sources, vendor_publisher
from scripts.parse_signature_rules import EVIDENCE_OFFICIAL, get_rule
from scripts.player_context import timestamp
from scripts.scene_guidance import INTERACTIONS, SCENES
from scripts.triage_evidence import driver_target

_ASSETS = Path(__file__).resolve().parents[1] / "assets"
_HOSTS = {"driver_issues": {"us.download.nvidia.com", "www.amd.com", "www.intel.cn"},
          "version_notes": {"infinitynikki.nuanpaper.com", "infinitynikki.infoldgames.com"}}
_MODELS = {"RTX50": r"RTX50\d{2}(?:TI|SUPER|TISUPER)?(?:LAPTOP|MOBILE)?",
           "Radeon": r"RX\d{3,4}(?:XT|XTX|GRE|M)?(?:LAPTOP|MOBILE)?",
           "ArcAB": r"ARC[AB]\d{3}M?"}
_MAX_AGE = timedelta(days=30)
_OLD_OFFICIAL = "官方确认"
_OLD_LEVELS = (_OLD_OFFICIAL, "社区高频")
_RETIRED_RANKS = {
    "shader_cache_hypothesis", "overlay_monitor_rtss", "overlay_background_apps",
    "gpu_preference_not_explicit", "path_non_ascii", "driver_version_missing",
    "driver_very_old", "pagefile_disabled", "pagefile_small_manual", "hdd_install_media",
}


def _retired(row):
    if not isinstance(row, dict):
        return False
    rule = str(row.get("rule_id") or "")
    return bool(row.get("is_fallback_assumption") or rule.startswith("fallback_") or rule in _RETIRED_RANKS
                or row.get("evidence_level") in _OLD_LEVELS
                or str(row.get("evidence_level_tag") or "").strip("【】") in _OLD_LEVELS)


def _current_labels(value):
    """Change labels only in generated metadata. Preserve quotes, log text and user feedback."""
    if isinstance(value, list):
        return [_current_labels(v) for v in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key == "evidence_level" and isinstance(item, str) and item.startswith(_OLD_OFFICIAL):
            result[key] = item.replace(_OLD_OFFICIAL, EVIDENCE_OFFICIAL, 1)
        elif key == "reason" and isinstance(item, str):
            result[key] = item.replace(f"【{_OLD_OFFICIAL}】", f"【{EVIDENCE_OFFICIAL}】")
        else:
            result[key] = _current_labels(item)
    return result


def _legacy_signature(row):
    """Keep the logged observation. Never turn a former label into an observed failure."""
    if not _retired(row):
        return row
    clean = dict(row)
    clean.pop("evidence_level_tag", None)
    clean.pop("evidence_level", None)
    rule = get_rule(str(row.get("rule_id") or ""))
    if rule and row.get("total_count") and (row.get("source_types") or row.get("excerpts")):
        clean["evidence_level"] = rule["evidence_level"]
    return clean


def _drop_legacy_advice(result):
    """Discard obsolete derived advice. The delivery layer rebuilds a proposal from observations."""
    for key in ("actions", "restart_gate", "guide_cards", "advice_summary", "support_bundle"):
        result.pop(key, None)
    if "top_reasons" in result:
        kept = [r for r in result["top_reasons"] or [] if isinstance(r, dict) and not _retired(r) and r.get("evidence")]
        result["top_reasons"] = [dict(row, rank=i, actions=[]) for i, row in enumerate(kept, 1)]
    if isinstance(result.get("game_config"), dict):
        result["game_config"] = dict(result["game_config"], warnings=[])
    if isinstance(result.get("processes"), dict):
        items = [{k: v for k, v in row.items() if k not in ("advice", "evidence_level", "evidence_level_tag")}
                 for row in result["processes"].get("items") or [] if isinstance(row, dict)]
        result["processes"] = dict(result["processes"], items=items)
    if isinstance(result.get("crash_evidence"), dict):
        ce = result["crash_evidence"]
        result["crash_evidence"] = dict(ce, signatures=[_legacy_signature(s) for s in ce.get("signatures") or []])
        if "official_issue_matches" in ce:
            result["crash_evidence"]["official_issue_matches"] = [
                {k: v for k, v in row.items() if k != "guidance"}
                for row in ce["official_issue_matches"] or [] if isinstance(row, dict)]
    if isinstance(result.get("triage"), dict):
        result["triage"] = dict(result["triage"], hypotheses=[], leading_hypothesis=None,
                                leading_hypothesis_label=None, leading_confidence=None, actions_planned=[])
    for key in ("official_verification", "quality_budget", "device_card"):
        if isinstance(result.get(key), dict):
            result[key] = _current_labels(result[key])
    if isinstance(result.get("official_verification"), dict):
        result["official_verification"] = dict(result["official_verification"], user_confirmation_steps=[])
    # Active approvals and completed results are sealed records. Never edit their contents.
    plan = result.get("repair_plan")
    if (isinstance(plan, dict) and plan.get("purpose", "diagnosis") == "diagnosis"
            and plan.get("status") in ("pending", "unavailable")
            and result.get("mode") != "feedback"):
        # A direct render must not create a fresh consent prompt using default capabilities.
        result["repair_plan"] = new_plan([], [], result.get("lang") or "zh-CN", "legacy-read-only")
        scope = (result.get("analysis") or {}).get("scope") or {}
        if not (scope.get("system_stop") or scope.get("fatal_hardware_error")):
            result.pop("analysis", None)


def filter_legacy_references(data: dict) -> dict:
    """Remove retired references from a copy without changing the original report or retests."""
    result = dict(data)
    knowledge = data.get("knowledge")
    groups = [data.get("top_reasons"), data.get("guide_cards")]
    for key, field in (("processes", "items"), ("game_config", "warnings"), ("crash_evidence", "signatures")):
        if isinstance(data.get(key), dict):
            groups.append(data[key].get(field))
    if ((isinstance(knowledge, dict) and "public" in knowledge)
            or any(_retired(row) for rows in groups if isinstance(rows, list) for row in rows)):
        _drop_legacy_advice(result)
    if isinstance(knowledge, dict):
        kept = dict(knowledge)
        kept.pop("public", None)
        if "refresh" in kept:
            kept["refresh"] = [reason for reason in kept["refresh"] or []
                               if isinstance(reason, str) and not reason.startswith("public_")]
        result["knowledge"] = kept
    review = data.get("reference_review")
    if isinstance(review, dict) and "sources" in review:
        result["reference_review"] = dict(review, sources=reviewed_vendor_sources(review["sources"]))
    return result


def _valid_item(key, row):
    if key == "driver_issues":
        vendor, versions = row["vendor"], row["versions"]
        expected = {"NVIDIA": "RTX50", "AMD": "Radeon", "Intel": "ArcAB"}
        return (vendor in expected and vendor_publisher(row["url"]) == vendor and row["models"] == expected[vendor]
                and row["kind"] in ("vendor_issue", "vendor_caution")
                and isinstance(versions, list) and bool(versions)
                and all(isinstance(v, str) and release_version(vendor, v) for v in versions)
                and (row.get("fixed_in") is None or row["fixed_in"] in versions))
    if not _season(row["game_version"]):
        return False
    if (row.get("scenario", "unknown") not in SCENES or row.get("trigger") and row["trigger"] not in INTERACTIONS
            or row.get("region") not in (None, "cn", "global")):
        return False
    if row["status"] == "maintenance":
        start, end = timestamp(row["start"]), timestamp(row["end"])
        return row["region"] in ("cn", "global") and start and end and start < end
    if row["status"] == "guidance":
        return "fixed_in_version" not in row and "scenario" in row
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
            if (publication_host(url) not in _HOSTS[key] or any(c in url for c in "?#")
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


def case_outcomes(summaries, branch, scene, version, now):
    """Count distinct, completed single-change tests. Never infer a result from missing events."""
    if not now or not branch or branch == "unknown" or not scene or scene == "unknown" or not _season(version):
        return []
    from scripts.repair_actions import CHANGES
    observations = {}
    for summary in summaries:
        for row in [*summary["history"], summary]:
            test = row["test"]
            start, end = timestamp(test["test_at"]), timestamp(row["diagnosed_at"])
            if (row["branch"] != branch or test["scenario"] != scene or test["game_version"] != version
                    or not start or not end or end >= now):
                continue
            changes, state = test["changes"], row.get("repair")
            # Conflicting copies of one test must not turn into several independent votes.
            valid = (not row["system_stop"] and test["same_scene"] is True and len(changes) == 1
                     and changes[0] not in ("other", "restore", "cache_restore")
                     and test["outcome"] in ("recurred", "no_recurrence")
                     and test["runs"] and test["minutes"] and end - start >= timedelta(minutes=test["minutes"])
                     and (not state or (state["state"] == "verified" and not state["undo"]
                                        and changes[0] == CHANGES.get(state["action"]))))
            item = (changes[0], test["outcome"], test["minutes"], test["runs"]) if valid else None
            if start in observations and observations[start] != item:
                item = None
            observations[start] = item
    counts = {}
    for item in observations.values():
        if not item:
            continue
        change, outcome, minutes, runs = item
        group = counts.setdefault(change, dict(change=change, samples=0, recurred=0, no_recurrence=0, minutes=0, runs=0))
        group["samples"] += 1
        group[outcome] += 1
        group["minutes"] += minutes
        group["runs"] += runs
    return [counts[k] for k in sorted(counts)]


def _fresh(stamp, now):
    checked = timestamp(stamp)
    return bool(checked and now and checked <= now and now - checked <= _MAX_AGE)


def knowledge_for(report, summaries=()):
    """Only match an unambiguous current adapter. A publication date never establishes installation."""
    result = {"drivers": [], "versions": [], "personal": [], "refresh": []}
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
    summaries = tuple(summaries)
    result["personal"] = _personal(summaries, branch, scene, version, now)
    if summaries:
        result["case_outcomes"] = case_outcomes(summaries, branch, scene, version, now)
    needs = result["refresh"]
    catalog, notes = _catalog("version_notes")
    driver_data, drivers = _catalog("driver_issues")
    for key, data in (("versions", catalog), ("drivers", driver_data)):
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
        if row.get("region") and row["region"] != (report.get("network") or {}).get("region"):
            continue
        if row["status"] == "maintenance" and not _in_window(row, report):
            continue
        if row.get("trigger") and row["trigger"] not in (triage.get("interactions") or []):
            if (not row.get("ask_trigger") or triage.get("interactions")
                    or row["trigger"] in (triage.get("denied_interactions") or [])):
                continue
            row = dict(row, pending_trigger=True)
        result["versions"].append(row)

    if scope.get("adapter_mismatch") or scope.get("historical") or scope.get("driver_changed_since_log"):
        return result
    runtime = scope.get("adapter_runtime_info") or {}
    target = driver_target({"gpu": report.get("gpu"), "crash_evidence": {"adapter_runtime_info": runtime}})
    update = branch == "update_check"
    if not target or not (update or any(branch in row["branches"] for row in drivers)):
        return result
    card, vendor = target
    vendor = {"nvidia": "NVIDIA", "amd": "AMD", "intel": "Intel"}[vendor]
    version_label = release_version(vendor, card.get("driver_version"))
    model = gpu_model(card.get("name") or "")[0]
    if (runtime.get("driver_version_internal") or runtime.get("driver_version_unified")) and scope.get("driver_changed_since_log") is None:
        needs.append("driver_uncertain")
        return result
    known = [row for row in drivers if row["vendor"] == vendor and version_label in row["versions"]]
    online = any(row["publisher"] == vendor and row.get("state") == "matched"
                 and version_label and release_version(vendor, row.get("driver_version")) == version_label
                 and _fresh(row.get("retrieved_at"), now) for row in reviewed_vendor_sources(review.get("sources")))
    if not known and not online and card.get("driver_version"):
        needs.append("driver_unlisted")
    for row in known:
        if (update or branch in row["branches"]) and re.fullmatch(_MODELS[row["models"]], model):
            state = ("listed_fixed" if row.get("fixed_in") == version_label else
                     "caution" if row.get("kind") == "vendor_caution" else "conditional")
            result["drivers"].append(dict(row, driver_version=version_label, state=state))
            if update:
                result["drivers"][-1]["reviewed_on"] = driver_data["reviewed_on"]
    return result
