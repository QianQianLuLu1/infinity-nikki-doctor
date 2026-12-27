"""Shared presentation of retests and secondary reference sources. No executable links."""
from scripts.report_html_shared import esc, details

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
    review = report.get("reference_review", {})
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
    for row in review.get("sources", []):
        vendor = row["kind"] == "vendor"
        kind = (("Vendor source" if en else "厂商资料") if vendor else
                ("Community lead, unconfirmed" if en else "社区线索，尚未证实"))
        topic = _TOPICS[row["topic"]][en]
        versions = " · ".join(("Game " if en else "游戏 ") + value if k == "game_version" else
                              ("Driver " if en else "驱动 ") + value for k in ("game_version", "driver_version")
                              if (value := row.get(k)))
        dates = (f"Published {row['published_at']} · Checked {row['retrieved_at']}" if en else
                 f"发布于 {row['published_at']} · 核验于 {row['retrieved_at']}")
        yield " · ".join(filter(None, (kind, row["publisher"], topic, row["title"], versions,
                                        _STATES[row["state"]][en], dates, row["url"])))


def render_context(report, lang):
    en = lang == "en"
    output = ""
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
    if lines:
        title = "Source dates and applicability" if en else "资料时效与适用范围"
        output += '<div class="source-review">' + details(title, "".join(f'<p>{esc(x)}</p>' for x in lines)) + '</div>'
    return output
