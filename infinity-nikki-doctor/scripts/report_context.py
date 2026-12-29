"""Shared presentation of retests and secondary reference sources. No executable links."""
from scripts.report_html_shared import esc, details
from scripts.diagnosis_summary import CHANGES, OUTCOMES
from scripts.parse_references import reviewed_vendor_sources
from scripts.scene_guidance import SCENES

_STATES = {
    "matched": ("版本信息吻合，仍需核实适用条件", "Version matches. Check applicability."),
    "stale": ("超过 30 天未复核", "Last checked over 30 days ago"),
    "conflict": ("设备或版本不同", "Different hardware or version"),
    "unconfirmed": ("版本待核实", "Version unconfirmed"),
    "snippet": ("仅有搜索摘要", "Search snippet only"),
}
_TOPICS = {"graphics": ("图形与驱动", "Graphics and drivers"), "system": ("系统", "System"),
           "runtime": ("运行库", "Runtimes"), "loading": ("加载", "Loading"),
           "overlay": ("悬浮窗与录制", "Overlays and capture"), "network": ("网络", "Network"),
           "performance": ("性能", "Performance")}


def reference_lines(report, lang):
    en = int(lang == "en")
    case = (report.get("observations") or {}).get("case") or {}
    if case.get("codes"):
        from scripts.error_guidance import GUIDES
        from scripts.collect_tier_map import load_official_links
        links = load_official_links()
        for key in dict.fromkeys(GUIDES[c][0] for c in case["codes"] if c in GUIDES):
            if key in links:
                yield ("Reference for the reported error · " if en else "玩家报错对应的参考资料 · ") + links[key]["url"]
    review = report.get("reference_review", {})
    refresh = (report.get("knowledge") or {}).get("refresh") or []
    if any(reason in ("drivers_stale", "drivers_unavailable", "versions_stale", "versions_unavailable")
           for reason in refresh):
        yield ("Some references are missing or due for review. Check original sources before using them." if en else
               "部分内置资料缺失或复核已过期，引用前请重新核对原文。")
    if "new_version" in refresh:
        yield ("This version is newer than the bundled notices. Check the game's official news." if en else
               "该版本超出内置公告范围，请核对对应版本的游戏官网公告。")
    if any(reason in refresh for reason in ("driver_unlisted", "driver_uncertain")):
        yield ("This driver is unlisted or cannot be matched. Check the vendor's release notes." if en else
               "本次驱动版本未收录或对应关系不明，请核对厂商发布说明。")
    if review.get("baseline_reviewed_on"):
        date = review["baseline_reviewed_on"]
        yield (f"Bundled requirements reviewed on {date} during release maintenance." if en else
               f"内置配置表于 {date} 复核。此日期仅指版本维护时的核对。")
    if review.get("baseline_review_due"):
        yield ("The bundled requirements are due for a 30-day review. Check for newer notices." if en else
               "内置配置表已超过 30 天未复核，请核对是否有新版说明。")
    if review.get("version_mismatch"):
        yield ("The player version differs from the requirements. Check version coverage." if en else
               "游戏版本与配置公告不同，需核对公告适用范围。")
    for row in reviewed_vendor_sources(review.get("sources")):
        kind = "Vendor source" if en else "厂商资料"
        topic = _TOPICS[row["topic"]][en]
        versions = " · ".join(("Game " if en else "游戏 ") + value if k == "game_version" else
                              ("Driver " if en else "驱动 ") + value for k in ("game_version", "driver_version")
                              if (value := row.get(k)))
        dates = (f"Published {row['published_at']} · Checked {row['retrieved_at']}" if en else
                 f"发布于 {row['published_at']} · 核验于 {row['retrieved_at']}")
        yield " · ".join(filter(None, (kind, row["publisher"], topic, row["title"], versions,
                                        _STATES[row["state"]][en], dates, row["url"])))


def knowledge_sections(report, lang):
    """Separate the player's selected summaries from vendor and game notices."""
    data = report.get("knowledge") or {}
    en = int(lang == "en")

    def t(zh, eng):
        return eng if en else zh

    def citation(row):
        return " · ".join((row["en" if en else "zh"], t("页面日期 ", "Page date ") + row["published_at"],
                           t("核验于 ", "Checked ") + row["reviewed_on"], row["url"]))

    if "case_outcomes" in data:
        stats = []
        for row in data["case_outcomes"]:
            label = CHANGES[row["change"]][en]
            stats.append(label + t(
                f' · {row["samples"]} 轮单项复测，共 {row["runs"]} 次、{row["minutes"]} 分钟。仍复现 {row["recurred"]} 轮，暂未复现 {row["no_recurrence"]} 轮。',
                f' · {row["samples"]} single-change tests, {row["runs"]} runs, {row["minutes"]} min. Recurred in {row["recurred"]}, no recurrence so far in {row["no_recurrence"]}.'))
        yield (t("个人复测统计", "Personal retest counts"),
               t("只统计所选摘要中同问题、同版本、同场景的有效复测。不能据此推算普遍修复率。",
                 "Selected tests of the same issue, version and scene only. These counts cannot predict general success rates."),
               stats or [t("暂无符合条件的单项复测。", "No qualifying single-change tests yet.")])

    # A keyword hit may refer to a different season. Keep the original trace for
    # auditing, but present each issue once and never count it as a current cause.
    known = {row["id"] for row in data.get("versions") or []}
    scope = (report.get("analysis") or {}).get("scope") or {}
    history = []
    for row in (report.get("crash_evidence") or {}).get("official_issue_matches") or []:
        if scope.get("system_stop") or scope.get("fatal_hardware_error"):
            break
        if not row.get("title") or row.get("issue_id") in known:
            continue
        known.add(row.get("issue_id"))
        label = (t("当时已列修复", "Listed as fixed then") if row.get("status") == "fixed_in_version_notes"
                 else t("修复版本未确认", "Fix version unconfirmed"))
        history.append(" · ".join(str(v) for v in (row.get("game_version"), label, row["title"], row.get("source_url")) if v))
    if history:
        yield (t("历史关键词参考", "Historical keyword matches"),
               t("仅有相似描述，尚未确认版本和触发条件与本次一致。", "Similar wording only. Version and trigger are unconfirmed."), history)

    for key, title, note in (
        ("drivers", t("驱动厂商资料", "Driver vendor notes"),
         t("这些是厂商通用说明，尚不能确定与本次问题有关。", "These general notices do not establish the cause of this incident.")),
        ("versions", t("相关版本公告", "Matching release notes"),
         t("请核对发布日、具体操作和实际版本。", "Check the publication date, exact action and installed build.")),
        ("personal", t("个人案例", "Personal cases"),
         t("仅参考你本次点选的脱敏摘要。以下结果属于以往记录，不计入这次复测。",
           "From summaries you selected. These earlier outcomes are separate from this retest."))):
        lines = []
        for row in data.get(key) or []:
            if key == "personal":
                changes = [CHANGES[code][en] for code in row["changes"]]
                info = [SCENES[row["scenario"]][en], row.get("game_version") or t("版本未知", "Version unknown"),
                        *changes, OUTCOMES[row["outcome"]][en]]
                if row.get("minutes"):
                    info.append(str(row["minutes"]) + t(" 分钟", " min"))
                if row.get("runs"):
                    info.append(str(row["runs"]) + t(" 次", " runs"))
                if row.get("same_scene") is not True:
                    info.append(t("场景可比性未确认", "Scene comparability unconfirmed"))
                lines.append(" · ".join(info))
                continue
            if key == "drivers":
                label = {"listed_fixed": t("此版本已列修复", "Listed as fixed here"),
                         "caution": t("兼容性提示", "Compatibility note"),
                         "conditional": t("需核对触发条件", "Check conditions")}[row["state"]]
                tag = row["vendor"] + " " + row["driver_version"] + " · " + label
            else:
                label = {"maintenance": t("计划维护", "Scheduled maintenance"),
                         "guidance": t("功能说明，供核对", "Feature information only"),
                         "fixed_in_version_notes": t("当时已列修复", "Listed as fixed in those notes")}[row["status"]]
                if row.get("pending_trigger"):
                    label += t("，触发操作待核对", ", trigger unconfirmed")
                tag = row["game_version"] + " · " + label
            lines.append(tag + " · " + citation(row))
        if lines:
            yield title, note, lines


def version_markdown(versions, lang):
    en = lang == "en"
    profiles = versions.get("kind") == "profiles"
    yield (("## Graphics profiles" if en else "## 画质方案对比") if profiles else
           ("## Game version comparison" if en else "## 游戏版本对比"))
    yield ""
    yield versions["summary"]
    yield ""
    if profiles:
        yield "| " + " | ".join(["Setting" if en else "设置", *versions["names"]]) + " |"
    else:
        yield "| Metric | Earlier | Later |" if en else "| 对照项目 | 较早一次 | 较晚一次 |"
    yield "| --- | --- | --- |"
    for row in versions["rows"]:
        yield "| " + " | ".join(str(value).replace("|", "\\|") for value in row) + " |"
    yield ""
    for item in versions["limitations"]:
        yield "- " + item


def render_versions(versions, lang, professional=False):
    if not versions:
        return ""
    en = lang == "en"
    heading = "Game version comparison" if en else "游戏版本对比"
    names = ("Metric", "Earlier", "Later") if en else ("对照项目", "较早一次", "较晚一次")
    profiles = versions.get("kind") == "profiles"
    if profiles:
        heading = "Graphics profiles" if en else "画质方案对比"
        names = ["Setting" if en else "设置", *versions["names"]]
    header = "".join(f'<th scope="col">{esc(label)}</th>' for label in names)
    rows = []
    for title, a, b in versions["rows"]:
        marker = ' class="profile-diff"' if profiles and a != b else ""
        rows.append(f'<tr{marker}><th scope="row">{esc(title)}</th><td>{esc(a)}</td><td>{esc(b)}</td></tr>')
    limits = "".join(f"<li>{esc(line)}</li>" for line in versions["limitations"])
    note = (("Only the most recent round in each selected summary is shown. Missing records do not establish recovery."
             if en else "各取所选摘要的最后一轮。没有对应记录不能证明问题已解决。") if professional and not profiles else "")
    return (f'<div class="rounds versions"><h2>{heading}</h2><p>{esc(versions["summary"])}</p>'
            + (f'<ul>{limits}</ul>' if limits else "") + (f'<p>{note}</p>' if note else "")
            + f'<table class="version-table"><thead><tr>{header}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def render_context(report, lang):
    en = lang == "en"
    output = render_versions((report.get("comparison") or {}).get("versions"), lang)
    rounds = (report.get("comparison") or {}).get("rounds") or []
    if rounds:
        heading = "Retest history" if en else "复测经过"
        tip = ("Baseline and up to nine recent tests" if en else "首次诊断与最近 9 轮复测") if len(rounds) >= 10 else ""
        items = []
        for idx, row in enumerate(rounds):
            rank = (("First" if en else "首次") if not idx else
                    ("Now" if en else "本次") if idx == len(rounds) - 1 else "·")
            items.append(f'<li><span>{rank}</span><div><strong>{esc(row["changes"])}</strong>'
                         f'<small>{esc(row["context"])} · {esc(row["when"])}</small></div>'
                         f'<b>{esc(row["outcome"])}</b></li>')
        output += f'<div class="rounds"><h2>{heading}<small>{tip}</small></h2><ol>{"".join(items)}</ol></div>'
    lines = list(reference_lines(report, lang))
    for title, note, items in knowledge_sections(report, lang):
        body = f'<p>{esc(note)}</p>' + "".join(f'<p>{esc(x)}</p>' for x in items)
        output += '<div class="source-review">' + details(title, body) + '</div>'
    if lines:
        title = "Source dates and applicability" if en else "资料时效与适用范围"
        output += '<div class="source-review">' + details(title, "".join(f'<p>{esc(x)}</p>' for x in lines)) + '</div>'
    return output
