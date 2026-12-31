"""A version change is a reason to review, never evidence of a regression."""
from __future__ import annotations

from datetime import date, timedelta
import re

from scripts import SKILL_VERSION
from scripts.player_context import timestamp
from scripts.knowledge import knowledge_for
from scripts.parse_official_snapshot import publication_host, _version_number
from scripts.parse_quality_budget import compare_requirements
from scripts.diagnosis_summary import device_facts, test_info, validate_summary, version_view
from scripts.quality_advice import LABELS, LEVELS, normalized_settings
from scripts.triage_evidence import driver_target
from scripts.validate import ValidationError

STATES = {"ok": ("正常", "Checked"), "attention": ("需要关注", "Review"),
          "issue": ("发现异常", "Issue"), "unknown": ("暂未核实", "Unverified")}
TOPICS = {"version": ("游戏版本", "Game version"), "hardware": ("电脑配置", "Hardware"),
          "driver": ("显卡驱动", "Graphics driver"), "graphics": ("画质设置", "Graphics settings"),
          "announcements": ("官方公告", "Official announcements"), "history": ("历史表现", "Previous results")}


SITES = {"cn": "infinitynikki.nuanpaper.com", "global": "infinitynikki.infoldgames.com"}


def _applies(version, required):
    return bool(required and version and (version == required or version.startswith(required + ".")))


def _fresh(source, now):
    stamp = timestamp(source.get("retrieved_at"))
    if stamp:
        return timedelta() <= now - stamp <= timedelta(days=30)
    try:
        return timedelta() <= now.date() - date.fromisoformat(source["reviewed_on"]) <= timedelta(days=30)
    except (ValueError, TypeError, KeyError):
        return False


def _requirements(report, device, source, version, now, en):
    def t(zh, eng):
        return eng if en else zh

    match = (report.get("quality_budget") or {}).get("gpu_tier_match") or {}
    tiers = (report.get("official_verification") or {}).get("effective_tiers") or []
    tier = next((r for r in tiers if r.get("key") == match.get("key")), None)
    if not _applies(version, _version_number(source.get("applicable_version"))) or not _fresh(source, now):
        return "unknown", t("尚无近期核对且适用本机版本的官方配置表。", "No recently reviewed requirements for this version.")
    if not tier or not device["gpu"] or match.get("evidence_level") != "官方资料":
        return "unknown", t("独显或显存规格未能唯一匹配官方列名，请核对具体型号。",
                            "The GPU and VRAM could not be matched to one listed configuration.")
    checks = compare_requirements(report.get("system", {}), tier)
    cpu = (device["cpu"] or "").replace("RYZEN", "R").replace("-", "")
    cpu_list = [re.sub(r"[ -]", "", name.strip().upper()).replace("RYZEN", "R") for name in tier["cpu"].split("/")]
    ram = f"{device['ram_gb']:g} GB" if device.get("ram_gb") else "—"
    os = device.get("os_build") or "—"
    facts = f"{device['gpu']} · {device['cpu'] or '—'} · {ram} · Windows {os}"
    baseline = f"{tier['cpu']} · {tier['ram_gb']} GB · Windows {tier.get('os_min', {}).get('build') or '—'}"
    if False in checks.values():
        return "issue", facts + t("。内存或系统低于该档参考要求，请核对 ", ". RAM or OS below this tier. Check ") + baseline
    if None in checks.values() or cpu not in cpu_list:
        return "unknown", facts + t("。请逐项对照参考配置 ", ". Review against ") + baseline
    return "ok", facts + t("。已匹配该档参考配置。", ". Matches the listed requirements for this tier.")


def _changed(old, new):
    if not old or not new:
        return False
    # A short release label and a build within that release can describe the same install.
    return any(int(a) != int(b) for a, b in zip(old.split("."), new.split(".")))


def _eligible(entries, report, region):
    now = timestamp(report["generated_at_utc"])
    return [e for e in entries if e["kind"] in ("diagnosis", "quality", "update")
            and e["test"]["game_version"] and not e["system_stop"]
            and timestamp(e["diagnosed_at"]) <= now
            and (not region or not e["region"] or region == e["region"])]


def _recurrence(report, entries):
    """A new timed incident can trigger a note, independently of the game version."""
    from scripts.health_history import health_entry
    from scripts.history_events import history_events, recurrence_notes

    analysis = report.get("analysis") or {}
    plan = report.get("repair_plan") or {}
    test = report.get("test_info") or {}
    if (report.get("mode") != "M2_READ_ONLY" or not analysis.get("incident_at")
            or plan.get("purpose") != "diagnosis" or plan.get("status") not in ("pending", "unavailable")
            or analysis.get("status") in ("historical", "pending_incident", "reported")
            or (analysis.get("scope") or {}).get("historical")
            or test.get("test_at") or test.get("outcome") not in (None, "not_tested")
            or report.get("comparison") or report.get("prior_rounds")):
        return []
    try:
        current = health_entry(report)
        if not current:
            return []
        now = timestamp(current["diagnosed_at"])
        since = now - timedelta(days=30)
    except (ValidationError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        # A legacy or incomplete observation must not prevent delivery of the diagnosis.
        return []
    events = history_events(entries, since=since, now=now)
    return recurrence_notes(events, since=since, now=now, current=current)


def review_delivery(report, entries):
    """Attach an advisory review to a completed diagnosis without changing its plan."""
    # Never retain a note from a past delivery when history is paused or the player skips a visit.
    if "recurrence" in report and report.get("mode") != "health_history":
        report = report.copy()
        report.pop("recurrence")
    scope = report.get("analysis", {}).get("scope") or {}
    if (not entries or report.get("mode") not in ("quality", "M2_READ_ONLY")
            or not timestamp(report.get("generated_at_utc"))
            or "incident_choices" in report.get("analysis", {}) or scope.get("system_stop")
            or scope.get("fatal_hardware_error") or (report.get("redaction") or {}).get("applied") is not True):
        return report
    from scripts.health_history import due_reminders
    if notes := _recurrence(report, entries):
        report = dict(report, recurrence=notes)
    if pending := due_reminders(entries):
        report = dict(report, reminders=pending)
    version = (report.get("test_info") or report.get("input") or {}).get("game_version")
    region = (report.get("network") or {}).get("region")
    relevant = _eligible(entries, report, region)
    if not relevant or not _changed(relevant[-1]["test"]["game_version"], version):
        return report
    reviewed = update_delivery(report, region=region, entries=relevant)
    return dict(report, checkup=dict(reviewed["checkup"], trigger="version_change"))


def _difference_rows(before, now, en):
    labels = {**LABELS, "ResolutionSizeX": ("分辨率宽度", "Width"), "ResolutionSizeY": ("分辨率高度", "Height"),
              "FrameRateLimit": ("帧率上限", "Frame cap")}
    def value(key, v):
        return LEVELS[en][int(v)] if key in LABELS else v
    return [[names[en], value(key, before[key]), value(key, now[key])] for key, names in labels.items()
            if key in before and key in now and before[key] != now[key]]


def _performance(candidates, older, version, device, lang):
    if not _changed(older, version) or not all(device.values()):
        return None
    rows = [row for row in reversed(candidates) if row["kind"] == "diagnosis"]
    a, b = (next((row for row in rows if row["test"]["game_version"] == v), None) for v in (older, version))
    if not a or not b or b["device"] != device or not version_view(a, b, lang)["comparable"]:
        return None
    values, different = [], False
    for key, short, unit in (("display_fps", "Display" if lang == "en" else "显示", "FPS"),
                             ("sample_fps", "Sampled" if lang == "en" else "采样", "FPS"),
                             ("low_1", "1% Low", "FPS"), ("vram_mb", "VRAM" if lang == "en" else "显存", "MB")):
        left, right = (e["performance"].get(key) for e in (a, b))
        if None in (left, right):
            continue
        if key in ("sample_fps", "vram_mb"):
            metric = "fps" if key == "sample_fps" else key
            sources = [[r["source"] for r in e["readings"] if metric in r["values"]] for e in (a, b)]
            if len(sources[0]) != 1 or sources[0] != sources[1]:
                continue
        values.append(f"{short} {left:g} → {right:g} {unit}")
        different |= left != right
    if values:
        return ("attention" if different else "ok", " · ".join(values))
    return None


def update_delivery(report, *, region=None, previous=None, entries=()):
    if ((report.get("redaction") or {}).get("applied") is not True or region not in (None, "cn", "global")
            or report.get("schema_version") not in ("quality.v1", "m2.v1")):
        raise ValidationError("请先核实本机资料及区服。")
    lang = report.get("lang", "zh-CN")
    en = lang == "en"

    def t(zh, eng):
        return eng if en else zh

    version = (report.get("test_info") or report.get("input") or {}).get("game_version")
    test = test_info(game_version=version)
    device = device_facts(report)
    # An incident log identifies a past adapter, not the one currently used by the game.
    target = driver_target({"gpu": report.get("gpu")})
    if not target:
        device.update(gpu=None, driver_version=None)
    settings = normalized_settings((report.get("game_config") or {}).get("user_settings"))
    items = {}

    def add(key, state, detail):
        items[key] = {"state": state, "detail": detail}

    candidates = _eligible(entries, report, region)
    prior = next((e for e in reversed(candidates) if _changed(e["test"]["game_version"], version)), None)
    if previous is not None:
        selected = validate_summary(previous)
        prior = selected if (timestamp(selected["diagnosed_at"]) < timestamp(report["generated_at_utc"])
                             and not selected["system_stop"]) else None
    older = prior["test"]["game_version"] if prior else None
    differences = []
    if _changed(older, version):
        add("version", "attention", f"{older} → {version}")
    elif version:
        add("version", "unknown", version + t(" · 没有已核实的不同旧版本。", " · No distinct earlier version confirmed."))
    else:
        add("version", "unknown", t("请在游戏或启动器中确认已安装版本。", "Check the installed version in the game or launcher."))
    official = report.get("official_verification") or {}
    source = official.get("tier_source") or {}
    now = timestamp(report["generated_at_utc"])
    sources = []
    add("hardware", *_requirements(report, device, source, version, now, en))
    if _fresh(source, now) and _applies(version, _version_number(source.get("applicable_version"))):
        sources.append({"type": "hardware", "url": source["url"],
                        "reviewed": source.get("retrieved_at") or source.get("reviewed_on")})
    driver = device["driver_version"]
    add("driver", "unknown", t(f"驱动版本 {driver}。暂无近期核实且匹配该型号与版本的厂商说明。",
                               f"Driver {driver}. No recently reviewed vendor notice matched this GPU and version.")
        if driver else t("暂未确定唯一的独立显卡与驱动。", "No unique discrete GPU and driver confirmed."))
    refs = knowledge_for(dict(report, triage={"branch": "update_check"}, test_info=test))
    driver_rows = [r for r in refs["drivers"] if target and _fresh(r, now)]
    if driver_rows:
        caution = any(r["state"] != "listed_fixed" for r in driver_rows)
        note = t("请核对触发条件。", "Review the trigger conditions. ") if caution else t("历史修复记录。", "Historical fix. ")
        add("driver", "attention" if caution else "ok", note + " ".join(r["en" if en else "zh"] for r in driver_rows))
        sources.extend({"type": "driver", "url": r["url"], "reviewed": r["reviewed_on"]} for r in driver_rows)
    add("graphics", "unknown", t("缺少可对比的原值。请在游戏内核对图像设置。", "No comparable original values. Check Graphics in the game."))
    add("announcements", "unknown", t("需要对应区服和版本的近期官方公告全文。", "Recent full announcements for this region and version are needed."))
    if prior and _changed(older, version):
        old = prior["device"]
        same_device = all(device[k] and device[k] == old[k] for k in ("cpu", "gpu", "ram_gb"))
        if not same_device:
            add("graphics", "unknown", t("设备不同或无法核实，不把画质差异归于更新。",
                                         "Device changed or unconfirmed. Graphics changes cannot be attributed to the update."))
        else:
            if old["driver_version"] and device["driver_version"] and old["driver_version"] != device["driver_version"]:
                detail = f"{old['driver_version']} → {device['driver_version']}"
                add("driver", "attention", detail + (" · " + items["driver"]["detail"] if driver_rows else ""))
            before, current = prior.get("settings", {}), settings["values"]
            differences = _difference_rows(before, current, en)
            if differences:
                add("graphics", "attention", t("可读画质选项出现变化，请在游戏内核对。", "Readable settings changed. Check them in the game."))
            elif before.keys() & current.keys():
                add("graphics", "ok", t("两次都能读取的画质选项一致。", "Settings readable in both checks match."))
    if settings["status"] == "private_encoded":
        add("graphics", "unknown", t("设置使用私有编码，请在游戏内「设置 → 图像」核对。", "Private settings. Check Settings → Graphics in the game."))
    announcements = {r["url"]: r for r in official.get("sources", [])
                     if r["category"] in ("announcement", "known_issue") and r.get("content_access") == "full_text"
                     and r.get("published_at") and _applies(version, _version_number(r.get("applicable_version")))
                     and region and publication_host(r["url"]) == SITES[region] and _fresh(r, now)}
    if announcements:
        sources.extend({"type": "announcements", "url": url, "reviewed": row["retrieved_at"]}
                       for url, row in announcements.items())
        issues = [r for r in official.get("online_known_issues", []) if r["source_url"] in announcements
                  and (not r.get("game_version") or _applies(version, _version_number(r["game_version"])))]
        unresolved = any(r["status"] == "acknowledged_in_statement" for r in issues)
        detail = [t("已核对相应区服和版本的公告全文。", "Full announcements checked for this region and version.")]
        for item in issues[:4]:
            label = (t("公告列为已修复", "Listed as fixed") if item["status"] == "fixed_in_version_notes" else
                     t("已提及，未注明修复版本", "Mentioned without a fix version"))
            detail.append(label + " · " + item["title"])
        add("announcements", "attention" if unresolved else "ok", " ".join(detail))
    add("history", "unknown", t("没有可比的历史表现记录。", "No comparable previous measurements."))
    if prior and previous is None:
        if report.get("mode") == "M2_READ_ONLY":
            from scripts.health_history import health_entry
            current = health_entry(report)
            if current:
                candidates.append(current)
        performance = _performance(candidates, older, version, device, lang)
        if performance:
            add("history", *performance)
    from scripts.health_history import due_reminders
    return dict(schema_version="update_check.v1", mode="update_check", reminders=due_reminders(entries), skill_version=SKILL_VERSION,
                generated_at_utc=report["generated_at_utc"], lang=lang, redaction={"applied": True},
                test_info=test, device=device, region=region, game_config={"user_settings": settings},
                checkup={"trigger": "requested", "installed_version": version, "items": items, "differences": differences, "sources": sources})


def update_view(data, en, technical):
    def t(zh, eng):
        return eng if en else zh

    items = data["items"]
    if items["hardware"]["state"] == "issue":
        lead = t("先核对内存和 Windows 版本是否满足对应档位要求。", "Check RAM and Windows against the listed tier first.")
    elif not data["installed_version"]:
        lead = t("先确认已安装的游戏版本。版本未知时，官方要求和公告暂不作匹配。",
                 "Confirm the installed game version first. Requirements and announcements need a known version.")
    elif items["graphics"]["state"] == "attention":
        lead = t("先在游戏内核对下方变化的画质选项，再决定是否调整。", "Review changed graphics options in the game before adjusting anything.")
    elif items["driver"]["state"] == "attention":
        lead = t("先核对驱动版本和厂商说明的适用条件。", "Check the driver version and the conditions in the vendor notice.")
    else:
        lead = t("按下表核对尚未确认的项目。体检没有修改游戏或系统设置。", "Review unverified items below. Game and system settings are unchanged.")
    if data["trigger"] == "version_change":
        lead = t("已确认版本变化，附上本次只读体检。", "Confirmed version change. A read-only check is included. ") + lead
    rows = [[TOPICS[key][en], STATES[item["state"]][en], item["detail"]] for key, item in items.items()]
    stats = [(labels[en], sum(row["state"] == state for row in items.values())) for state, labels in STATES.items()]
    tables = [(t("核对结果", "Checks"), [t("项目", "Item"), t("状态", "Status"), t("依据", "Finding")], rows)]
    if data["differences"]:
        tables.append((t("画质变化", "Graphics changes"), [t("画质选项", "Option"), t("更新前", "Before"), t("当前", "Current")],
                       data["differences"]))
    if data["sources"]:
        tables.append((t("核验来源", "Sources"), [t("项目", "Item"), t("核验时间", "Reviewed"), t("官方原文", "Official source")],
                       [[TOPICS[r["type"]][en], r["reviewed"], r["url"]] for r in data["sources"]]))
    notes = [t("变化只说明两次记录不同。若遇到闪退或卡顿，请告诉助手发生时间和场景，单独排查。",
               "Changes alone cannot establish a cause. For a crash or stutter, share the time and scene for a separate diagnosis.")]
    return dict(title=t("游戏更新体检", "Game update check"), lead=lead, stats=stats, tables=tables, notes=notes,
                states=[row["state"] for row in items.values()])
