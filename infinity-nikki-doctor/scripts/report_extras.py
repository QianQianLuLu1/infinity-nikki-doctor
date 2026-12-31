"""Data-only views shared by the offline HTML and text reports. Never access storage here."""
from __future__ import annotations

from scripts.diagnosis_summary import CHANGES, OUTCOMES, REPAIR_STATES
from scripts.player_context import METRICS, timestamp
from scripts.report_html_shared import details, esc
from scripts.scene_guidance import SCENES
from scripts.triage_symptom_branches import branch_label

STANDALONE = {"health_history", "quality_trial", "update_check"}
TITLES = {"update_check": ("游戏更新体检", "Game update check"),
          "health_history": ("本机健康档案", "Health history"),
          "quality_trial": ("画质实测对比", "Graphics test comparison")}


_SYMPTOMS = {
    "crash": ("闪退", "crashes"), "performance": ("掉帧或卡顿", "performance issues"),
    "login_fail": ("登录失败", "sign-in failures"), "disconnect": ("掉线", "disconnections"),
    "high_latency": ("高延迟", "high-latency incidents"),
}


def _frequency(row, en):
    days, count = row["days"], row["count"]
    label = _SYMPTOMS[row["type"]][en]
    if en:
        return f"{count} {label} recorded in {days} " + ("day" if days == 1 else "days")
    return f"近 {days} 天记录到 {count} 次{label}"


def _recurrence(notes, en):
    rows = []
    for note in notes:
        scene = "—"
        if note["scene_count"]:
            name = SCENES[note["scenario"]][en]
            scene = f"{name} · {note['scene_count']}" + ("" if en else " 次")
        dates = " · ".join(timestamp(at).astimezone().strftime("%Y-%m-%d %H:%M:%S") for at in note["dates"])
        rows.append([_frequency(note, en), scene, dates])
    headers = (["Recorded symptoms", "Recurring scene · Count", "Last 3 times (local)"] if en else
               ["档案记录", "重复出现的场景", "最近 3 次（本地时间）"])
    return dict(key="recurrence", title="Recurring symptoms" if en else "反复出现的情况",
                tables=[("Local history" if en else "本机记录", headers, rows)],
                notes=[("Check the times, scenes and game versions. Repeated symptoms alone do not establish a cause."
                        if en else "请核对这些时间对应的场景和游戏版本。同类现象多次出现，原因可能不同。")])


def _history(report, en, technical):
    from scripts.repair_actions import CARDS

    def t(zh, eng):
        return eng if en else zh

    state = {"active": t("记录中", "Active"), "paused": t("已暂停", "Paused"), "off": t("未开启", "Off")}
    period = (t(f"近 {report['days']} 天", f"Last {report['days']} days") if report.get("days")
              else t("近 12 个月", "Last 12 months"))
    heading = t("个人记录", "Your records")
    stats = [(t("记录", "Entries"), report["count"]), (t("可区分的闪退", "Distinct crashes"), report["crash_count"]),
             (t("自动记录", "Auto-save"), state[report["state"]])]
    timeline, performance, hardware, reviews = [], [], [], []
    for row in reversed(report["entries"]):
        stamp = timestamp(row["diagnosed_at"]).astimezone().strftime("%Y-%m-%d %H:%M")
        test, device = row["test"], row["device"]
        version = test["game_version"] or "—"
        scene = SCENES[test["scenario"]][en]
        title = branch_label(row["branch"], en)
        effect = OUTCOMES[test["outcome"]][en]
        if row["kind"] == "feedback":
            title = t("复测", "Retest") + " · " + title
        if row["repair"]:
            repair = row["repair"]
            title = CARDS[repair["action"]][0][en]
            effect = REPAIR_STATES[repair["state"]][en]
            if repair["undo"]:
                title = t("恢复原设置", "Restore") + " · " + title
            note = row.get("reminder")
            if note:
                label = {"done": t("玩家已复测，结果未说明", "Retested, outcome unspecified"),
                         "recurred": t("玩家反馈仍复现", "Player reports recurrence"),
                         "defer": t("已推迟", "Deferred"), "superseded": t("已有后续操作", "Later operation"),
                         "dismiss": t("不再提醒", "Dismissed"), "pending": t("待跟进", "Follow-up pending")}
                effect += " · " + label[note["status"]]
                if note["until"]:
                    effect += " · " + timestamp(note["until"]).astimezone().strftime("%Y-%m-%d %H:%M")
        change = " / ".join(CHANGES[k][en] for k in test["changes"])
        if row.get("review"):
            from scripts.update_check import STATES, TOPICS
            statuses = []
            for state in ("issue", "attention", "unknown", "ok"):
                names = [pair[en] for key, pair in TOPICS.items() if row["review"][key] == state]
                statuses.append((", " if en else "、").join(names) or "—")
            reviews.append([stamp, version, *statuses])
        if row["kind"] == "update":
            title, effect = t("更新体检", "Update check"), t("只读核对", "Read only")
        if row["kind"] == "quality":
            title, effect = t("画质建议", "Graphics advice"), t("未应用", "Advice only")
        if row["kind"] == "trial":
            from scripts.quality_trial import OPTIONS, CHANGES as TRIAL_CHANGES, LABELS
            trial = row["trial"]
            title = t("画质实测", "Graphics test")
            change = OPTIONS[TRIAL_CHANGES[trial["change"]]][en] if trial["change"] else ""
            effect = t("可对比", "Comparable") if trial["comparable"] else t("仅供参考", "Reference only")
            facts = []
            for k, labels in LABELS.items():
                if not any(k in trial[side] for side in ("before", "after")):
                    continue
                a, b = [f"{trial[side][k]:g}" if k in trial[side] else "—" for side in ("before", "after")]
                if k in trial["compared"]:
                    facts.append(f"{labels[en]} {a} → {b} {labels[2]}")
                else:
                    facts.append(f"{labels[en]} {a} / {b} {labels[2]} " + t("（仅列读数）", "(readings only)"))
            if facts:
                performance.append([stamp, version, scene, effect, " · ".join(facts)])
        timeline.append([stamp, version, title + " · " + scene, change or "—", effect])
        facts = [device["gpu"], device["cpu"], f"{device['ram_gb']:g} GB" if device["ram_gb"] else None]
        if any(device.values()):
            hardware.append([stamp, version, " · ".join(filter(None, facts)) or "—",
                             device["driver_version"] or "—", device["os_build"] or "—"])
        metrics = row["performance"]
        values = []
        for k, label, unit in (("display_fps", t("显示", "Displayed"), " FPS"),
                               ("sample_fps", t("采样", "Sampled"), " FPS"),
                               ("low_1", "1% Low", " FPS"), ("p99_ms", "P99", " ms"),
                               ("vram_mb", t("显存", "VRAM"), " MB")):
            if k in metrics:
                values.append(f"{label} {metrics[k]:g}{unit}")
        for k, label in (("gpu_c", "GPU"), ("cpu_c", "CPU")):
            reading = row["monitor"].get("readings", {}).get(k)
            if reading is not None:
                values.append(f"{label} {reading:g} °C")
        for trace in row["readings"]:
            actual = [f"{METRICS[k][en]} {n:g} {METRICS[k][2]}" for k, n in trace["values"].items()
                      if technical or k in ("gpu_c", "cpu_c", "gpu_w", "gpu_pct")]
            if actual:
                values.append(trace["source"] + " · " + " / ".join(actual))
        if values:
            performance.append([stamp, version, scene, device["gpu"] or "—", " · ".join(values)])
    date, ver = t("本地时间", "Local time"), t("游戏版本", "Version")
    tables = [
        (t("最近记录", "Timeline"), [date, ver, t("项目与场景", "Activity and scene"), t("改动", "Change"),
                                    t("结果", "Outcome")], timeline),
        (t("性能变化", "Performance over time"), [date, ver, t("场景", "Scene"), t("设备或条件", "Device / conditions"), t("实测读数", "Measurements")], performance),
        (t("硬件与驱动", "Device and driver"), [date, ver, "GPU · CPU · RAM", t("显卡驱动", "Driver"), "Windows"], hardware)]
    if reviews:
        tables.append((t("历次更新体检", "Update checks over time"),
                       [date, ver, *(STATES[state][en] for state in ("issue", "attention", "unknown", "ok"))], reviews))
    notes = [t("仅统计有明确时间的闪退，同一时刻只计一次。缺失读数不补零，跨版本、场景或设备的变化不能直接归因。",
               "Only timed crashes count. Duplicate incidents count once. Missing readings stay blank. Different versions, scenes or devices can affect results."),
             t("档案只保存在本机。可随时暂停记录或预览清除范围，分享前请复核。",
               "History stays on this PC. Pause or preview clearing at any time. Review before sharing.")]
    if not timeline:
        notes.insert(0, t("这段时间没有记录。", "No entries for this period."))
    return dict(title=heading + " · " + period, stats=stats, tables=tables, notes=notes)


def _repair(report, en):
    def t(zh, eng):
        return eng if en else zh
    progress = report["repair_progress"]
    phase = progress["phase"]
    pending = t("等待操作", "Pending")
    if phase == "verified":
        test = OUTCOMES["not_tested"][en]
    elif phase in ("unverified", "reboot_pending"):
        test = t("先核验操作", "Verify first")
    elif phase in ("preview", "running", "rechecking", "recorded", "applying", "trial", "restoring", "checking"):
        test = pending
    else:
        test = t("已暂停", "On hold")
    approval = (t("待确认", "Pending") if phase == "preview" else
                t("已确认", "Confirmed") if progress["confirmed"] else t("已拒绝", "Declined"))
    stats = [(t("单项确认", "Approval"), approval), (t("操作与核验", "Operation"), progress["label"]),
             (t("游戏复测", "Game retest"), test)]
    view = dict(title=t("修复进度", "Repair progress"), stats=stats)
    if progress.get("steps"):
        view["notes"] = [t("本轮经过　", "Stages reached  ") + " → ".join(progress["steps"])]
    if (report.get("repair_outcome") or {}).get("recovery_available"):
        from scripts.repair_actions import CARDS
        title = CARDS[report["repair_outcome"]["action"]][0][en]
        view["request"] = t(f"请只预览恢复「{title}」的原设置。先核对本机记录和当前值，等我确认后再操作。",
                            f"Only preview restoring the original settings for “{title}”. Check the local record and current value, then wait for my confirmation.")
    return view


def _reminders(rows, en):
    from scripts.repair_actions import CARDS
    def t(zh, eng):
        return eng if en else zh
    table = []
    for row in rows:
        action = CARDS[row["action"]][0][en]
        if row["undo"]:
            action = t("恢复", "Restore") + " · " + action
        when = timestamp(row["at"]).astimezone().strftime("%Y-%m-%d %H:%M")
        steps = {"verified": t("同场景复测了吗？可以反馈已测或仍复现。", "Did you retest the same scene? Report a retest or recurrence."),
                 "reboot_pending": t("先确认电脑是否已重启，避免重复重启。重启后核对实际状态。",
                                     "Check whether the PC has already restarted. Verify the result after restart."),
                 "unverified": t("先核对本机实际状态，避免重复执行。", "Check current state first. Avoid repeating the operation.")}
        table.append([when, action, REPAIR_STATES[row["state"]][en], steps[row["state"]]])
    return dict(title=t("上次操作待跟进", "Follow up on previous operations"),
                tables=[(t("本机提醒", "Local reminders"),
                         [t("本地时间", "Local time"), t("操作", "Operation"), t("状态", "Status"), t("下一步", "Next step")], table)],
                notes=[t("告诉助手要跟进哪一项，也可以说「推迟 7 天」或「不再提醒」。提醒不会自动执行操作。",
                         "Name the operation in chat. You can defer it for 7 days or dismiss it. Reminders never run actions.")])


def views(report, lang, technical=False):
    if report.get("mode") == "health_history":
        from scripts.history_charts import trend_views
        en = lang == "en"
        history = _history(report, en, technical)
        if not report.get("entries") or not report.get("trends"):
            yield history
            return
        yield dict(title=history["title"], stats=history["stats"])
        if report.get("recurrence"):
            yield _recurrence(report["recurrence"], en)
        yield from trend_views(report["trends"], en)
        yield dict(title="Record details" if en else "逐条记录", tables=history["tables"], notes=history["notes"])
        return
    if report.get("mode") == "M2_READ_ONLY" and report.get("recurrence"):
        yield _recurrence(report["recurrence"], lang == "en")
    if report.get("reminders"):
        yield dict(_reminders(report["reminders"], lang == "en"), key="reminders")
    if report.get("repair_progress") and report.get("mode") == "windows_repair":
        yield dict(_repair(report, lang == "en"), key="repair-progress")
    if report.get("history_notice"):
        yield {"title": TITLES["health_history"][lang == "en"], "lead": report["history_notice"]}
    if report.get("checkup"):
        from scripts.update_check import update_view
        yield dict(update_view(report["checkup"], lang == "en", technical), key="checkup")
    if report.get("mode") == "quality_trial":
        from scripts.quality_trial import trial_view
        yield trial_view(report, lang == "en", technical)
    rows = (report.get("quality_advice") or {}).get("adjustments")
    if rows:
        en = lang == "en"
        headers = (["Order", "Current", "Suggested", "Visual and performance trade-offs", "Restore"] if en else
                   ["选项", "当前", "建议", "画面与性能取舍", "恢复方法"])
        table = [[f"{n} · {item['label']}", item["current"] or ("Check in game" if en else "游戏内核对"),
                  item["target"], item["reason"], item["restore"]] for n, item in enumerate(rows, 1)]
        yield {"key": "adjustments", "title": "Adjustment order" if en else "调整顺序",
               "lead": ("Change one option at a time in Settings → Graphics. Keep matching values and skip unavailable options."
                        if en else "在「设置 → 图像」中一次只调一项。原值符合建议时保持不变，没有的选项跳过。"),
               "tables": [("Graphics settings" if en else "画质选项", headers, table)]}


def review_links(report, lang):
    """Surface the follow-up without moving the existing consent cards off the first screen."""
    en = lang == "en"
    links = []
    if report.get("mode") == "M2_READ_ONLY" and report.get("recurrence"):
        links.append(("recurrence", _frequency(report["recurrence"][0], en)))
    if report.get("reminders"):
        pending = len(report["reminders"])
        links.append(("reminders", f"Follow up · {pending}" if en else f"待跟进 {pending} 项"))
    if report.get("checkup"):
        version = report["checkup"]["items"]["version"]
        suffix = " · " + version["detail"] if version["state"] == "attention" else ""
        links.append(("checkup", TITLES["update_check"][en] + suffix))
    if (report.get("quality_advice") or {}).get("adjustments"):
        links.append(("adjustments", "Adjustment order" if en else "画质调整顺序"))
    if report.get("repair_progress"):
        links.append(("repair-progress", "Repair progress" if en else "修复进度"))
    if not links:
        return ""
    return '<div class="review-links">' + "".join(
        f'<a href="#{key}">{esc(label)} ↓</a>' for key, label in links) + '</div>'


def extra_html(report, lang, *, technical=False):
    parts = []
    for view in views(report, lang, technical):
        anchor = f' id="{view["key"]}"' if view.get("key") and not technical else ""
        parts.append(f'<section class="insight"{anchor}><h2>' + esc(view["title"]) + '</h2>')
        if view.get("lead"):
            parts.append("<p>" + esc(view["lead"]) + "</p>")
        if view.get("stats"):
            parts.append('<dl class="readouts">' + "".join(
                f'<div><dt>{esc(key)}</dt><dd>{esc(str(value))}</dd></div>'
                for key, value in view["stats"]) + "</dl>")
        if view.get("figure"):
            # Only trend_views emits markup here, using escaped labels and numeric coordinates.
            parts.append(view["figure"])
        table_start = len(parts)
        for i, (title, headers, rows) in enumerate(view.get("tables", ())):
            if not rows:
                continue
            parts.append(f'<h3>{esc(title)}</h3><div class="table-wrap"><table><thead><tr>')
            parts.extend(f'<th scope="col">{esc(label)}</th>' for label in headers)
            parts.append('</tr></thead><tbody>')
            for number, row in enumerate(rows):
                parts.append("<tr>")
                for column, (label, value) in enumerate(zip(headers, row)):
                    content = esc(str(value))
                    if i == 0 and column == 1 and view.get("states"):
                        badge = esc(view["states"][number])
                        content = f'<span class="review-state {badge}">{content}</span>'
                    parts.append(f'<td data-label="{esc(label)}">{content}</td>')
                parts.append("</tr>")
            parts.append("</tbody></table></div>")
        if view.get("figure") and len(parts) > table_start:
            caption = "View monthly values" if lang == "en" else "查看每月数值"
            parts[table_start:] = [details(caption, "".join(parts[table_start:]), "monthly-values", opened=technical)]
        for note in view.get("notes", ()):
            parts.append(f'<p class="aside-note">{esc(note)}</p>')
        if view.get("request"):
            from scripts.report_i18n import tr
            parts.append('<p class="recovery-request">' + esc(view["request"]) + '</p>')
            if not technical:
                label = "Copy preview request" if lang == "en" else "复制恢复预览请求"
                parts.append(f'<button class="copy-recovery" type="button" hidden data-copied="{esc(tr(lang, "player.copied"))}" '
                             f'data-select="{esc(tr(lang, "player.select"))}"><span aria-live="polite">{label}</span></button>')
        parts.append("</section>")
    return "".join(parts)


def extra_markdown(report, lang):
    def safe(value):
        return str(value).replace("|", r"\|").replace("\n", " ").replace("<", "&lt;").replace(">", "&gt;")
    lines = []
    for view in views(report, lang, True):
        lines.extend(["", "## " + safe(view["title"]), ""])
        if view.get("lead"):
            lines.extend([safe(view["lead"]), ""])
        lines.extend(f"- {safe(key)}　{safe(value)}" for key, value in view.get("stats", ()))
        for i, (title, headers, rows) in enumerate(view.get("tables", ())):
            if rows:
                lines.extend(["", "### " + safe(title), ""])
                for row in [headers, ["---"] * len(headers), *rows]:
                    lines.append("| " + " | ".join(map(safe, row)) + " |")
        lines.append("")
        lines.extend("- " + safe(note) for note in view.get("notes", ()))
        if view.get("request"):
            lines.append("> " + safe(view["request"]))
    return lines


CSS = """
.review-links{display:flex;gap:6px 10px;flex-wrap:wrap;margin-top:10px}
.review-links a{padding:5px 10px;background:#fffc;border-radius:10px;border:1px solid var(--seam);
 color:#7a314d;font-size:13px;font-weight:600;text-decoration:none}
.review-links a:focus-visible{border-color:var(--rose);text-decoration:underline}
.insight:target{outline:2px solid #b46c86;outline-offset:2px;scroll-margin:14px}
.copy-recovery{font:inherit;font-size:14px;color:white;background:#17665b;border:0;padding:10px 16px;
 border-radius:12px;min-height:44px;cursor:pointer}
@media print{.copy-recovery,.review-links{display:none}.insight:target{outline:none}}
.insight{background:white;border:1px solid var(--seam,var(--line));border-radius:18px;
 padding:clamp(15px,2.6vw,30px);margin:16px auto;color:var(--ink,var(--fg));overflow-wrap:anywhere}
.insight h2{font-size:21px;color:var(--rose,var(--fg));margin:0 0 12px}
.insight h3{margin:22px 0 10px;font-size:16px}
.insight table{width:100%;min-width:0;border-collapse:collapse;line-height:1.6;font-size:14px}
.insight th,.insight td{white-space:normal;text-align:left;vertical-align:top;padding:10px 12px;
 border:0;border-bottom:1px solid var(--seam,var(--line));color:inherit;background:transparent}
.insight th,.insight .readouts{background:var(--soft-rose,var(--soft));color:var(--rose,var(--fg))}
.insight .readouts{border-radius:14px;display:flex;gap:12px;flex-wrap:wrap;margin:16px 0;padding:15px 18px}
.insight .readouts div{flex:1 1 128px}.insight dt{font-size:13px}.insight dd{margin:2px 0 0;font-size:21px;font-weight:700}
.review-state{display:inline-block;width:fit-content;padding:2px 10px;border-radius:8px;font-weight:600;
 font-size:13px;background:#edf1f5;color:#44586c}
.review-state.ok{background:#e0f4eb;color:#14634b}
.review-state.attention{background:#fff0cc;color:#805313}
.review-state.issue{background:#ffe4e7;color:#a01f38}
.insight .aside-note{font-size:14px;color:var(--muted);margin-top:14px}
.monthly-values>summary{min-height:44px;color:var(--rose,var(--brand))}
.monthly-values h3{margin-top:4px}
@media screen and (max-width:760px){
 .insight table,.insight tbody,.insight tr{display:block}
 .insight thead{position:absolute;clip-path:inset(100%);width:1px;height:1px;overflow:hidden}
 .insight td{display:grid;grid-template-columns:minmax(72px,34%) 1fr;gap:10px;border:0;padding:5px 0}
 .insight td:before{content:attr(data-label);color:var(--muted);font-size:13px}
 .insight tr{padding:8px 0;border-bottom:1px solid var(--seam,var(--line))}
 .insight tr td:first-child{font-weight:700;color:var(--rose,var(--fg))}
}
@media print{.insight{padding:8px;break-inside:auto}.insight tr{break-inside:avoid}
 .insight td,.insight th{font-size:9pt;padding:4px}.insight h3{break-after:avoid}}
"""
