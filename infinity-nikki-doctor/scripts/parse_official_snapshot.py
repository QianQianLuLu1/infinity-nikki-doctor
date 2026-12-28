"""Pure validation and normalization for the official verification snapshot.

Input is already-loaded JSON data (read-only loading lives in
``scripts/collect_official_snapshot.py``); this module performs no I/O and no network
access. It independently re-checks what the agent claims so a self-declared ``verified``
snapshot cannot silently override official baselines with snippets, non-official hosts,
or stale announcements.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any

OFFICIAL_DOMAIN_SUFFIXES = ("nuanpaper.com", "infoldgames.com", "papegames.com")
_DISCUSSION = re.compile(r"[./](?:communit(?:y|ies)|forums?|discussions?|answers|questions|threads?)(?:[./?#]|$)", re.I)
TIER_ORDER = ("balanced", "refined", "ultra")

CATEGORY_LABELS = {
    "tier_spec": "配置档位",
    "known_issue": "已知问题",
    "announcement": "版本公告",
    "customer_service": "客服口径",
}

DEFAULT_CONFIRMATION_STEPS = [
    "查看启动器左下角或游戏内版本号，确认当前游戏版本与官方配置公告的适用版本是否一致",
    "联网后核对官网《机型配置说明》及当前版本的更新公告，检查是否有更新的资料",
    "在游戏的「设置 → 图像」里查看当前画质预设和各项设置。",
]


def extract_https_host(url: Any) -> str | None:
    """Accept only a plain HTTPS DNS authority, without user info, ports or escapes."""
    if not isinstance(url, str) or len(url) > 400 or re.search(r'[\s\\\x00-\x1f\x7f<>"\x27]', url):
        return None
    match = re.match(r"https://([^/?#]+)", url, re.IGNORECASE | re.ASCII)
    if not match:
        return None
    host = match[1].lower()
    if len(host) > 253 or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                              for part in host.split(".")):
        return None
    return host


def publication_host(url: Any) -> str | None:
    """Exclude common discussion and Q&A sections even on a publisher's domain."""
    host = extract_https_host(url)
    return host if host and not _DISCUSSION.search(url) else None


def is_official_https_url(url: Any) -> bool:
    host = publication_host(url)
    return bool(host and any(host == d or host.endswith("." + d) for d in OFFICIAL_DOMAIN_SUFFIXES))


def _clean_text(value: Any, max_len: int = 500) -> str:
    if not isinstance(value, str):
        return ""
    stripped = value.strip()
    cleaned = "".join(ch for ch in stripped if ord(ch) >= 32 and ord(ch) != 127)
    return cleaned[:max_len]


def _valid_date_str(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return None
    try:
        date.fromisoformat(text)
    except ValueError:
        return None
    return text


def _retrieved_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?", value
    ):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    # Existing v1 snapshots may omit a zone. Never silently assume the host machine's zone.
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _checked_retrieval(value: Any, checked: datetime | None, published: str | None = None) -> str | None:
    dt = _retrieved_time(value)
    if dt is None or (checked and dt > checked) or (published and dt.date().isoformat() < published):
        return None
    return value


def _version_number(value: str | None) -> str | None:
    match = re.search(r"(?<![\d.])(\d+\.\d+(?:\.\d+)*)(?![\d.])", value or "")
    return match[1] if match else None


def _tier_key_from_fields(item: dict) -> str | None:
    key = _clean_text(item.get("key"), 40).lower()
    if key and key not in TIER_ORDER:
        return None
    names = _clean_text(item.get("official_config_name")) + _clean_text(item.get("label"))
    keys = {k for k, word in zip(TIER_ORDER, ("平衡", "精致", "极致")) if word in names}
    if key:
        keys.add(key)
    return keys.pop() if len(keys) == 1 else None


def os_min_from_text(os_text: str) -> dict[str, Any]:
    """Keep unknown releases unknown. Do not silently assign an older minimum."""
    family = re.search(r"win(?:dows)?\s*(10|11)\b", os_text, re.I)
    if not family:
        return {"family": None, "build": None}
    version = family[1]
    explicit = re.search(r"(?:build|内部版本)\s*[:：]?\s*(\d{5})\b", os_text, re.I)
    release = re.search(r"(\d{2}H[12])", os_text, re.I)
    builds = {
        "10": {"21H2": 19044, "22H2": 19045},
        "11": {"21H2": 22000, "22H2": 22621, "23H2": 22631, "24H2": 26100, "25H2": 26200},
    }
    build = int(explicit[1]) if explicit else builds[version].get(release[1].upper()) if release else None
    return {"family": "win" + version, "build": build}


def _normalize_pc_tiers(raw_tiers: Any, source_url: str = "") -> list[dict[str, Any]]:
    """Require a complete and unambiguous row for each tier before using any web value."""
    if not isinstance(raw_tiers, list) or len(raw_tiers) != len(TIER_ORDER):
        return []
    by_key: dict[str, dict[str, Any]] = {}
    for item in raw_tiers:
        if not isinstance(item, dict):
            return []
        key = _tier_key_from_fields(item)
        ram_gb = item.get("ram_gb")
        fields = {k: _clean_text(item.get(k), size)
                  for k, size in (("label", 30), ("cpu", 120), ("gpu", 200), ("os", 120))}
        if (not key or key in by_key or not all(fields.values())
                or type(ram_gb) is not int or ram_gb <= 0):
            return []
        by_key[key] = {
            **fields, "key": key,
            "official_config_name": _clean_text(item.get("official_config_name"), 60) or fields["label"],
            "ram_gb": ram_gb, "os_min": os_min_from_text(fields["os"]), "source_url": source_url,
        }
    return [by_key[k] for k in TIER_ORDER]


def builtin_tier_source(tier_map: dict[str, Any]) -> dict[str, Any]:
    return {
        "title": "《无限暖暖》机型配置说明（内置官方基线）",
        "url": _clean_text(tier_map.get("baseline_source_url") or "https://infinitynikki.nuanpaper.com/news/1173", 300),
        "published_at": _clean_text(tier_map.get("baseline_published_at") or "2026-11-25", 20),
        "reviewed_on": _valid_date_str(tier_map.get("baseline_reviewed_on")),
        "applicable_version": _clean_text(tier_map.get("baseline_applicable_version") or "3.0", 40),
        "retrieved_at": None,
        "origin": "builtin_baseline",
        "evidence_level": "官方资料（内置官方基线，本次未联网检索）",
    }


def _normalize_sources(raw_sources: Any, top_retrieved_at: str | None, checked: datetime | None,
                       issues: list[str]) -> list[dict[str, Any]]:
    out = []
    for item in raw_sources[:40] if isinstance(raw_sources, list) else []:
        if not isinstance(item, dict):
            issues.append("来源缺少结构化字段，已忽略")
            continue
        category = _clean_text(item.get("category"), 30).lower()
        title = _clean_text(item.get("title"), 300)
        url = item.get("url")
        if category not in CATEGORY_LABELS or not title or not is_official_https_url(url):
            issues.append("来源缺少有效标题、类别或官方 HTTPS 链接，已忽略")
            continue
        published_at = _valid_date_str(item.get("published_at"))
        if item.get("published_at") and not published_at:
            issues.append(f"来源《{title}》的发布日期无效，已忽略")
            continue
        # A malformed per-source timestamp must not be hidden by a valid top-level one.
        raw_time = item.get("retrieved_at")
        retrieved_at = _checked_retrieval(top_retrieved_at if raw_time is None else raw_time, checked, published_at)
        if not retrieved_at:
            issues.append(f"来源《{title}》缺检索时间，或检索时间无效、早于发布、晚于核验，已忽略")
            continue
        full_text = item.get("content_access") == "full_text"
        evidence_level = "官方客服口径" if category == "customer_service" else "官方资料"
        out.append({
            "category": category, "category_label": CATEGORY_LABELS[category],
            "title": title, "url": url, "published_at": published_at,
            "retrieved_at": retrieved_at,
            "applicable_version": _clean_text(item.get("applicable_version"), 60) or None,
            "content_access": "full_text" if full_text else "snippet_only",
            "evidence_level": evidence_level if full_text else "仅有搜索摘要，正文待核验",
            "notes": _clean_text(item.get("notes"), 1200),
        })
    return out


def _normalize_known_issues(raw_items: Any, sources: list[dict], notes: list[str]) -> list[dict[str, Any]]:
    """A claim cannot establish its own source, content access, date or fix version."""
    out = []
    announcements = [s for s in sources if s["category"] in ("announcement", "known_issue")
                     and s["content_access"] == "full_text" and s["published_at"]]
    for item in raw_items[:30] if isinstance(raw_items, list) else []:
        if not isinstance(item, dict):
            notes.append("已知问题条目格式有误，已剔除")
            continue
        title = _clean_text(item.get("title"), 300)
        status = item.get("status")
        url = item.get("source_url")
        matched = [s for s in announcements if s["url"] == url]
        if not title or not matched:
            notes.append(f"已知问题《{title or '未命名'}》缺少标题或已核验的官方公告全文和日期，已剔除")
            continue
        fixed = _clean_text(item.get("fixed_in_version"), 60) or None
        if status == "fixed_in_version_notes":
            version = _version_number(fixed)
            if not version or not any(_version_number(s["applicable_version"]) == version for s in matched):
                notes.append(f"已知问题《{title}》缺少与公告适用版本一致的修复版本号，已剔除")
                continue
        elif status != "acknowledged_in_statement" or item.get("fixed_in_version") is not None:
            notes.append(f"已知问题《{title}》状态或修复版本矛盾，已剔除")
            continue
        out.append({
            "title": title, "status": status, "fixed_in_version": fixed,
            "game_version": _clean_text(item.get("game_version"), 60) or None,
            "source_url": url, "notes": _clean_text(item.get("notes"), 800),
        })
    return out


def _normalize_customer_notes(raw_items: Any, sources: list[dict], checked: datetime | None,
                              notes: list[str]) -> list[dict[str, Any]]:
    out = []
    linked = {s["url"]: s for s in sources if s["category"] == "customer_service"
              and s["content_access"] == "full_text"}
    for item in raw_items[:20] if isinstance(raw_items, list) else []:
        if not isinstance(item, dict):
            notes.append("客服记录格式有误，已剔除")
            continue
        summary = _clean_text(item.get("summary") or item.get("text"), 600)
        url = item.get("source_url")
        source = linked.get(url) if isinstance(url, str) else None
        retrieved = _checked_retrieval(item.get("retrieved_at", (source or {}).get("retrieved_at")), checked)
        if not summary or not retrieved or (url is not None and not source):
            notes.append("客服记录缺少摘要、沟通日期或对应官方帮助页全文，已剔除")
            continue
        out.append({
            "summary": summary, "channel": _clean_text(item.get("channel"), 120) or "客服沟通记录",
            "retrieved_at": retrieved, "source_url": url,
            "applicability_note": "客服口径，非正式公告条文。" + _clean_text(item.get("applicability_note"), 300),
        })
    return out


def _dedup_strings(items: list[str], limit: int = 12) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for s in items:
        text = _clean_text(s, 500)
        if text and text not in seen:
            seen.add(text)
            out.append(text)
        if len(out) >= limit:
            break
    return out


def build_official_verification(
    snapshot_data: dict[str, Any] | None,
    tier_map: dict[str, Any] | None = None,
    generated_at: str | None = None,
    *, player_version: str | None = None,
) -> dict[str, Any]:
    """Validate and build the official_verification report block (pure function)."""
    tmap = tier_map if isinstance(tier_map, dict) else {}
    builtin_source = builtin_tier_source(tmap)
    builtin_tiers = _normalize_pc_tiers(tmap.get("tiers"), builtin_source["url"])
    data = snapshot_data if isinstance(snapshot_data, dict) else {}
    status = _clean_text(data.get("verification_status"), 20).lower()
    checked = _retrieved_time(generated_at)
    retrieved = _checked_retrieval(data.get("retrieved_at"), checked)
    observed = _clean_text(data.get("game_version_observed"), 100) or None
    issues: list[str] = []
    notes: list[str] = []

    def strings(key: str) -> list[str]:
        values = data.get(key)
        return [v for v in values if isinstance(v, str)] if isinstance(values, list) else []

    agent_uncertainty = strings("uncertainty_reasons")
    if data.get("retrieved_at") is not None and not retrieved:
        issues.append("快照顶层检索时间无效或晚于核验时间")
    sources = _normalize_sources(data.get("sources"), retrieved, checked, issues)
    if checked and any((checked - _retrieved_time(row["retrieved_at"])).total_seconds() > 30 * 86400
                       for row in sources):
        issues.append("部分官方资料已超过 30 天未复核，请重新核对适用版本。")
    offline = status == "offline"
    offline_reason = (_clean_text(data.get("offline_reason"), 600) or "未填写具体离线原因") if offline else None

    # Only indexed sources may support online claims. Never turn a URL into a full-text record.
    evidence = sources if status in ("verified", "partial") else []
    known_issues = _normalize_known_issues(data.get("online_known_issues"), evidence, notes)
    customer_notes = _normalize_customer_notes(data.get("customer_service_notes"), evidence, checked, notes)
    if notes:
        issues.append("部分已知问题或客服记录缺少有效依据，已剔除")
    effective_tiers = builtin_tiers
    tier_source = builtin_source
    mode = "web_snapshot_partial"
    if snapshot_data is None:
        mode = "builtin_baseline"
        issues.append("未获取最新的官方配置公告和已知问题说明")
        sources = [{
            **{k: v for k, v in builtin_source.items() if k != "origin"},
            "category": "tier_spec", "category_label": CATEGORY_LABELS["tier_spec"],
            "content_access": "full_text", "notes": "内置配置表，非本次联网检索结果",
        }]
    elif offline:
        mode = "web_snapshot_offline"
        sources = []
        issues.insert(0, f"无法联网核验：{offline_reason}")
    elif status not in ("verified", "partial"):
        sources = []
        issues.insert(0, "快照 verification_status 无效，须为 verified / partial / offline")
    else:
        explicit = data.get("tier_source_url")
        candidates = [s for s in sources if s["category"] == "tier_spec" and s["content_access"] == "full_text"
                      and s["published_at"] and (explicit is None or s["url"] == explicit)]
        source = max(candidates, key=lambda s: s["published_at"], default=None)
        tiers = _normalize_pc_tiers(data.get("pc_tiers"), source["url"] if source else "")
        if not tiers:
            issues.append("三档配置存在缺项、重复或冲突。每档需提供名称、CPU、GPU、内存和系统要求")
        if not source:
            issues.append("未找到匹配的官方配置公告全文、有效发布日期和检索时间")
        elif source["published_at"] < builtin_source["published_at"]:
            issues.append(f"配置公告日期 {source['published_at']} 早于内置基线 {builtin_source['published_at']}")
        elif tiers:
            effective_tiers = tiers
            tier_source = {k: source[k] for k in ("title", "url", "published_at", "applicable_version", "retrieved_at")}
            tier_source.update(origin="web_snapshot", evidence_level="官方资料")
            retrieved = retrieved or source["retrieved_at"]
            version = _version_number(source["applicable_version"])
            if not version:
                issues.append("档位来源缺少适用版本号")
            snapshot_version = _version_number(observed)
            game_version = player_version or snapshot_version
            if (player_version and snapshot_version and player_version != snapshot_version
                    and not player_version.startswith(snapshot_version + ".")
                    and not snapshot_version.startswith(player_version + ".")):
                issues.append("本次填写的游戏版本与快照不一致，请重新核对公告适用范围。")
            if version and game_version and game_version.split(".")[:2] != version.split(".")[:2]:
                issues.append(f"记录的游戏版本 {game_version} 与配置公告适用版本 {version} 不一致，请核对适用范围")
            if status == "verified" and not issues:
                mode = "web_snapshot_verified"
            else:
                tier_source["evidence_level"] = "官方公告全文（适用范围或其他资料待核验）"
        if tier_source["origin"] == "builtin_baseline":
            notes.append("档位来源或配置表未通过核验，已回退内置配置基线")
        elif mode == "web_snapshot_partial":
            notes.append("沿用快照中的完整官方配置表，其余资料或适用范围待核验")
        if mode == "web_snapshot_partial" and not issues and not agent_uncertainty:
            issues.append("快照标为部分核验，仍有资料未完成核对")
        covered = {s["category"] for s in sources if s["content_access"] == "full_text"}
        missing = [name for k, name in CATEGORY_LABELS.items() if k not in covered]
        if missing:
            notes.append("未单独查阅以下类别全文：" + "、".join(missing))

    labels = {
        "builtin_baseline": "本次未联网，使用内置的官方配置表",
        "web_snapshot_offline": f"无法联网核验（{offline_reason}）",
        "web_snapshot_verified": f"已查阅官方配置表（{tier_source['retrieved_at']}）。其他公告的适用情况见专业模式。",
        "web_snapshot_partial": "官方资料仅部分通过核验，请查看疑点及核对步骤",
    }
    # Snapshots supply citations, never instructions for the player.
    steps = DEFAULT_CONFIRMATION_STEPS[:1] if mode == "web_snapshot_verified" else list(DEFAULT_CONFIRMATION_STEPS)
    return {
        "mode": mode,
        "verified": mode == "web_snapshot_verified",
        "status_label": labels[mode],
        "checked_at": generated_at,
        "retrieved_at": retrieved,
        "offline_reason": offline_reason,
        "uncertainty_reasons": _dedup_strings(issues + agent_uncertainty),
        "sources": sources,
        "effective_tiers": effective_tiers,
        "tier_source": tier_source,
        "online_known_issues": known_issues,
        "customer_service_notes": customer_notes,
        "user_confirmation_steps": steps,
        "notes": notes,
    }
