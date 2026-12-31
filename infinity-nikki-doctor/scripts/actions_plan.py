"""Turn an incident analysis into a plan awaiting user approval.

Rebuild the evidence-backed catalogue in memory. Old plans, command strings,
suggestions and approval fields in the input are never sources of authority.
"""

from __future__ import annotations

from scripts.actions_approval import new_plan
from scripts.actions_catalog import build_actions
from scripts.clean_safety import normalize_groups, selected_targets
from scripts.report_i18n import normalize_lang
from scripts.player_context import software_check, stability_steps
from scripts.repair_preparation import action_preparation
from scripts.triage_evidence import (
    TDR_KEYS, build_evidence_flags, cache_targets, driver_target, missing_system_dlls,
    missing_vc_arches, policy_codes,
)


DEFAULT_CAPABILITIES = {
    "diagnostics": True, "cache_preview": True, "cache_apply": True, "sfc_verify": False,
}


def _dict(value):
    return value if isinstance(value, dict) else {}


def _rows(value):
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _item(key, title, why, steps, impact, verify, rollback, *, manual_reason="", risk="low",
          kind="manual", **extra):
    return {
        "id": key, "title": title, "why": why, "steps": steps, "impact": impact,
        "verify": [verify], "rollback": [rollback], "manual_reason": manual_reason,
        "risk": risk, "kind": kind, **extra,
    }


def _prepare_cache(lang, *, restore=False):
    def t(zh, en):
        return en if lang == "en" else zh

    return _item(
        "prepare_cache", t("恢复前选好备份并退出游戏", "Select a backup and close the game before restoring") if restore else
        t("清理前选好备份位置并退出游戏", "Choose a backup folder and close the game before cleanup"),
        t("游戏或启动器可能正在使用这些文件。", "The game or launcher may be using these files."),
        [t("找到上次备份生成的 manifest.json 文件。", "Locate manifest.json from the backup you want to use.") if restore else
         t("选一个空间充足、已经存在的普通文件夹。请避开游戏、缓存和 Windows 系统目录。",
           "Choose an existing folder with enough space outside the game, cache and Windows folders."),
         t("如需写入，请保存进度，退出游戏和启动器后再预览清单。",
           "For changes, save your progress and close the game and launcher before previewing the list.")],
        t("直接退出可能丢失尚未保存的进度。", "Any unsaved progress may be lost."),
        t("看到文件清单后，再决定是否继续。", "Review the file list before deciding whether to continue."),
        t("如果决定不继续，可以直接重新打开游戏。", "If you stop here, you can reopen the game."),
        manual_reason=(t("只有你能确定要使用哪一份备份。", "Only you can identify the backup to use.") if restore else
                       t("只有你能确认进度已保存，并决定把备份放在哪里。", "Only you can confirm your progress is saved and choose where to keep the backup.")),
    )


def _cache_item(groups, lang, *, restore=False, allow_write=True, requested=False, targets=None):
    def t(zh, en):
        return en if lang == "en" else zh

    preparation = action_preparation("cache_restore" if restore else "cache_clean", allow_write=allow_write)
    if restore:
        return _item(
            "cache_restore",
            (t("从备份恢复着色器缓存", "Restore the shader cache from a backup") if allow_write else
             t("查看可恢复的着色器缓存", "Check which cache files can be restored")),
            t("可以用之前的备份找回缺失的缓存文件。", "A previous backup can replace missing cache files."),
            [t("检查备份是否完整，列出可恢复、已存在和无法恢复的文件。",
               "Check the backup and list missing, existing and unavailable files.")] + (
            [t("你再次确认后，AI 只会补回缺失的文件。", "After you confirm again, AI restores missing files only.")] if allow_write else []),
            (t("先检查备份，不改动文件。恢复需要你再次确认，会占用磁盘空间，已有文件不会被覆盖。",
               "The first check changes nothing. Restoring uses disk space, needs a second confirmation and keeps existing files.")
             if allow_write else t("只能查看清单，当前无法恢复文件。", "This check cannot restore files.")),
            t("查看恢复结果和跳过的文件。", "Check restored and skipped files.") if allow_write else
            t("查看备份中有哪些可用文件。", "Review the available files."),
            t("恢复后无法自动撤销，请保留原备份。", "Keep the backup. Restoring cannot be undone automatically.") if allow_write else
            t("没有更改文件。", "No files change."),
            kind="preview", risk="medium" if allow_write else "low", allow_write=allow_write, preparation=preparation,
        )
    scope = (", " if lang == "en" else "、").join(targets or groups)
    steps = [t(f"统计 {scope} 缓存的文件数量、占用空间和备份所需空间。",
               f"Count {scope} cache files and check their size and backup space requirements.")]
    if allow_write:
        steps.extend([
            t("如需清理，选好备份文件夹。若预览时游戏或启动器还在运行，退出后重新预览。",
              "For cleanup, choose a backup folder. If the game or launcher was running during preview, close both and preview again."),
            t("查看清单并再次确认。AI 会先备份并校验文件，校验通过后再清理。",
              "Review the list and confirm again. AI backs up and verifies each file before removal.")])
    return _item(
        "cache_clean",
        t("清理着色器缓存", "Clear the shader cache") if allow_write else
        t("查看可清理的着色器缓存", "Check which shader cache files can be cleared"),
        (t(f"AI 会先列出 {scope} 的缓存文件数量和占用空间。", f"AI will first list the number and size of {scope} cache files.") if requested else
         t("游戏在准备画面时遇到着色器或图形管线错误。重新生成缓存可能有帮助。",
           "The game failed to prepare shaders or a graphics pipeline. Rebuilding the cache may help.")),
        steps,
        (t("第一次确认只统计文件。再次确认后才会备份并清理。游戏和其他共用缓存的程序下次启动时可能短暂卡顿。",
           "The first check only lists files. Backup and removal need a second confirmation. Games and other apps may stutter briefly as caches rebuild.")
         if allow_write else t("只能查看文件数量和占用空间，当前无法清理文件。", "Only file counts and size are available. No files can be deleted.")),
        (t("清理后查看已清理和跳过的文件数量及释放的空间。", "Check the number of files removed and skipped and the space freed.") if requested and allow_write else
         t("清理后回到原来的场景，观察是否再次出错。", "After clearing the cache, revisit the same scene and check for errors.") if allow_write else
         t("查看缓存占用的空间。", "Review the space used by the cache.")),
        (t("如果出现新问题，可以请求从备份恢复。再次确认后只补回缺失文件。", "If problems appear, request a restore. It needs separate consent and replaces only missing files.")
         if allow_write else t("没有更改文件。", "No files change.")),
        kind="preview", risk="medium" if allow_write else "low", groups=groups, allow_write=allow_write,
        preparation=preparation,
        **({"targets": targets} if targets else {}),
    )


def build_cache_plan(request_id, *, groups=None, targets=None, restore=False, verify=False, lang=None, allow_write=True):
    """Create a standalone cache task without diagnosing or scanning anything."""
    if not isinstance(request_id, str) or not request_id.strip():
        raise ValueError("A new request ID is required")
    lang = normalize_lang(lang)
    if verify:
        if restore or groups is not None or targets is not None:
            raise ValueError("Select only the existing backup manifest to verify.")
        def t(zh, en):
            return en if lang == "en" else zh
        item = _item(
            "cache_verify", t("校验已有缓存备份", "Verify an existing shader cache backup"),
            t("核对选定清单和备份文件的大小及 SHA-256。", "Check file sizes and SHA-256 against the selected manifest."),
            [t("只选择你自己保存的 manifest.json。", "Choose your own saved manifest.json."),
             t("逐项检查备份，区分缺失、已有和冲突的目标文件。", "Check each copy and distinguish missing, matching and conflicting files.")],
            t("只读，不清理、不恢复、不生成恢复令牌。", "Read only. No cleanup, restore or restore token."),
            t("核对不可用项和冲突项的数量。", "Review the unavailable and conflicting counts."),
            t("没有更改文件。", "No files change."), kind="check", allow_write=False)
        return new_plan([item], [], lang, request_id, purpose=item["id"])
    if targets is not None:
        if groups is not None or restore:
            raise ValueError("Select groups or exact targets for cleanup. Restore uses the manifest.")
        targets, groups = selected_targets(targets)
    if groups is None:
        groups = ("DirectX",)
    item = _cache_item([] if restore else normalize_groups(groups), lang, restore=restore,
                       requested=True, allow_write=allow_write is True, targets=targets)
    tasks = [_prepare_cache(lang, restore=restore)] if item["allow_write"] else []
    return new_plan([item], tasks, lang, request_id, purpose=item["id"])


def build_repair_plan(report, lang=None, *, capabilities=None, exclude_ids=(), round_id=None):
    """Use only this incident's findings and the host's explicit capabilities.

    A supplied capability map replaces the defaults. Missing keys are disabled.
    Rebuild before presenting an adjusted plan, never edit an approved list.
    """
    lang = normalize_lang(lang or report.get("lang"))
    caps = DEFAULT_CAPABILITIES if capabilities is None else _dict(capabilities)
    analysis = _dict(report.get("analysis"))
    scope = _dict(analysis.get("scope"))
    ids = {rid for rid in analysis.get("rule_ids") or [] if isinstance(rid, str)}
    ce = _dict(report.get("crash_evidence"))
    # Legacy snapshots can have just a timeline or CrashContext excerpts. The
    # analysis already validated those records before emitting rule_ids.
    signatures = [{"rule_id": rid} for rid in sorted(ids)]
    incident = {
        **report, "quality_budget": _dict(scope.get("quality_budget")),
        "crash_evidence": {**ce, "signatures": signatures,
                           "adapter_runtime_info": _dict(scope.get("adapter_runtime_info"))},
    }
    triage = _dict(report.get("triage"))
    answers = _dict(triage.get("answers"))
    flags = build_evidence_flags(incident, {s.get("probe") for s in _rows(triage.get("skipped_probes"))})
    agent, manual = [], []

    def t(zh, en):
        return en if lang == "en" else zh

    excluded = set(exclude_ids)

    def finish():
        actions = [a for a in agent if a["id"] not in excluded]
        tasks = [u for u in manual if u["id"] not in excluded]
        if (not tasks and "record_incident" not in excluded and not scope.get("system_stop") and not scope.get("fatal_hardware_error")
                and (analysis.get("status") == "historical" or any(a.get("requires_retest") for a in actions))):
            tasks.append(_item(
                "record_incident", t("记下本次闪退时间和场景", "Record the time and scene of this crash"),
                t("要区分本次报错和旧记录，需要准确的时间和场景。", "The time and scene distinguish this incident from older errors."),
                [t("先提供最近一次的时间、时区、画面或操作及报错原文。", "Give the last crash time and time zone, scene, action and error message."),
                 t("若资料不足且系统稳定，保存工作，保持设置不变观察一次。出现蓝屏或系统异常就停止。",
                   "If needed and the system is stable, save work and observe one run with unchanged settings. Stop if Windows becomes unstable.")],
                t("再次进入该场景可能闪退，无需反复触发。", "The game may crash again. Avoid repeated attempts."),
                t("把时间和观察到的结果发回对话。", "Send the time and outcome in chat."),
                t("不改设置，无需恢复。", "No settings changed. No undo needed."),
                manual_reason=t("只有你能确认当时正在进行的操作。", "Only you can confirm what you were doing."),
            ))
        return new_plan(actions, tasks, lang,
                        [round_id, report.get("generated_at_utc"), analysis.get("incident_at"), sorted(ids),
                         analysis.get("cause"), analysis.get("confidence")])

    stability = scope.get("stability_checks") or []
    if analysis.get("status") == "pending_incident":
        return finish()
    checks = stability_steps(stability, t, has_monitor=bool(_dict(report.get("observations")).get("monitor")))
    if scope.get("system_stop") or scope.get("fatal_hardware_error") is True or "whea_fatal_hardware_error" in ids:
        manual.append(_item(
            "system_support", t("暂停复测并联系技术支持", "Pause testing and contact support"),
            t("你提到了整机异常，需要先确认电脑是否稳定。", "The issue affected the whole PC. Check its stability first.")
            if scope.get("system_stop") else t("Windows 曾记录严重硬件错误，尚不能确定哪个部件出现问题。",
                                               "Windows recorded a severe hardware error. The affected component is unknown."),
            [t("先保存工作，不要反复触发崩溃。", "Save your work and avoid triggering further crashes."),
             *checks,
             t("记录出错时间，向设备支持人员提供脱敏事件摘要。", "Note the time and share the redacted event summary with device support.")],
            t("暂停游戏，避免未保存的工作丢失。", "Pause play to avoid losing work."),
            t("确认系统稳定后再测试。", "Resume tests only after the system is stable."),
            t("无需修改设置。", "No setting changes needed."),
            manual_reason=t("你需判断系统状态并决定分享哪些资料。", "You decide what to share and whether the system is safe to use."),
        ))
        return finish()
    if checks and stability:
        manual.append(_item(
            "check_stability", t("检查电脑是否稳定", "Check PC stability"),
            t("这些线索值得核对，目前还无法确定哪个部件有问题。", "These observations warrant a check. No particular component has been identified."),
            checks, t("先看已有记录，不做压力测试或改动 BIOS。", "Review existing records without stress tests or BIOS changes."),
            t("对照出错时间和最近的改动。若发生蓝屏或意外重启，请暂停复测并联系售后。", "Compare times and recent changes. Stop tests and contact support after a blue screen or unexpected restart."),
            t("本项只做检查，不更改参数。", "Review only. No changes to undo."),
            manual_reason=t("需要你确认硬件状态和改动记录。", "You can confirm physical conditions and recent changes.")))
    def check_feature(graphics=False, network=False):
        details = software_check(report, t, graphics=graphics, network=network)
        if details:
            manual.append(_item("background_apps_close", **details,
                                manual_reason=t("只有你能确认当时使用了哪些功能。", "Only you can verify which features were active.")))
        return bool(details)

    frames_first = (scope.get("network") == "high_latency"
                    and _dict(scope.get("game_timing")).get("pattern") == "performance")
    if scope.get("network") and not frames_first:
        from scripts.network_advice import SITES
        details = _dict(report.get("network"))
        region = details.get("region")
        if caps.get("network_check") is True and region in SITES and not details.get("check"):
            site = SITES[region]
            agent.append(_item(
                "network_check", t("检查官网连接", "Check the official website connection"),
                t(f"仅检查 {site} 的域名解析和一次 TCP 443 连接。", f"Check DNS and one TCP 443 connection to {site} only."),
                [t(f"仅解析 {site}，向公网地址发起一次 TCP 443 连接。", f"Resolve {site} only and connect once to a public address on TCP 443.")],
                t("域名解析服务和目标网站可看到正常连接信息。不发送日志、账号或网页请求。",
                  "DNS and website providers can see ordinary connection metadata. No logs, accounts or web requests are sent."),
                t("结果仅反映官网可达性，不能衡量游戏内延迟。", "This does not measure in-game latency."),
                t("不修改设置。", "No settings are changed."), region=region, kind="check", individual=True))
        manual.append(_item(
            "network_context", t("核对当时的网络情况", "Review the connection at the time"),
            analysis["cause"], [analysis["direction"],
            t("核对所选区服当时是否维护，保留脱敏错误码。", "Check maintenance for your region and note the redacted error code.")],
            t("不修改 DNS、代理或系统安全设置。", "Leave DNS, proxy and security settings unchanged."),
            t("对照同一时段其他应用和游戏的表现。", "Compare other apps over the same interval."),
            t("没有更改设置。", "No change to undo."),
            manual_reason=t("需要你核对当时使用的区服和连接方式。", "Only you can identify the region and connection used.")))
        check_feature(network=True)
        return finish()
    if scope.get("performance") or frames_first:
        if caps.get("diagnostics") is True and not report.get("monitoring") and not _dict(report.get("deep_profile")).get("enabled"):
            source = caps.get("monitor_source", "windows")
            if source in ("lhm", "ohm") and caps.get("sensor_read") is True:
                name = "LibreHardwareMonitor" if source == "lhm" else "OpenHardwareMonitor"
                agent.append(_item(
                    "monitor_check", t(f"从已运行的 {name} 读取两分钟传感器数据", f"Read sensors from running {name} for two minutes"),
                    t("对照负载、温度、频率和功耗。", "Compare load, temperatures, clocks and power."),
                    [t("仅通过本机 WMI 每约两秒读取一次可用传感器。不启动软件，不安装驱动。",
                       "Read available local WMI sensors about every two seconds. No software starts or driver installation.")],
                    t("无法获取游戏逐帧数据。缺少传感器的项目会跳过。", "No game frame timing. Missing sensors are skipped."),
                    t("按同一时刻核对温度和频率。", "Check temperatures and clocks at matching times."),
                    t("可随时取消，不保存原始记录。", "Cancel at any time. No raw recordings are saved."),
                    seconds=120, kind="check", sensor_source=source, individual=True))
            elif source == "windows":
                agent.append(_item(
                    "monitor_check", t("观察两分钟的系统负载", "Observe system load for two minutes"),
                    t("卡顿可能很短，需要对照连续读数。", "A time series can show brief changes in load."),
                    [t("你准备好后再确认。在你正常游玩时，约每两秒查看 CPU、内存、显卡和磁盘。",
                       "Confirm when ready. Check CPU, memory, GPU and disk about every two seconds during normal play.")],
                    t("采样会占用少量资源，120 秒后停止。不启动游戏，不记录逐帧画面。",
                      "Sampling adds some load and stops after 120 seconds. No game launch or frame capture."),
                    t("对照实际卡顿时间。内置计数器无法测量游戏帧率、温度和功耗。", "Match the stutter time. System counters do not measure game FPS, temperatures or power."),
                    t("可以随时取消，不保存原始记录。", "Cancel at any time. No raw trace is saved."), seconds=120, kind="check"))
        shadows = scope.get("performance_step") == "shadow_down"
        manual.append(_item(
            "performance_check", t("只降低一档阴影质量", "Lower shadows by one step") if shadows else
            t("核对卡顿发生的时段和场景", "Check the stutter interval and scene"),
            analysis["cause"], [x for x in (scope.get("scene_check"), analysis["direction"]) if x],
            t("阴影边缘可能变得粗糙。", "Shadow edges may look coarser.") if shadows else
            t("可以只查看已有记录，无需刻意复现。", "Existing readings are enough. No forced reproduction is needed."),
            t("在相同场景和分辨率下对比，保留实际观察时长。", "Compare the same scene and resolution. Note the duration."),
            t("在同一菜单恢复阴影原值。", "Restore the original setting in the same menu.") if shadows else
            t("没有更改设置。", "No settings change."),
            change="shadow_down" if shadows else None,
            manual_reason=t("需要你在游戏内调整并确认画面是否合适。", "Only you can adjust the setting and judge the result.") if shadows else
                          t("需要你确认当时是否还能操作游戏。", "Only you can tell if the game was still responsive.")))
        return finish()
    if analysis.get("status") == "observed" and "application_hang" in ids:
        manual.append(_item(
            "record_stall", t("记录游戏卡住时的情况", "Note when the game stopped responding"),
            t("Windows 检测到游戏无响应。知道停在哪一步有助于找出原因。", "Windows recorded a hang. The last working step can help locate the failure."),
            [t("记下卡住的时间、画面内容和持续时长。", "Note the time, the screen and how long it froze."),
             t("说明之后是否自行恢复、退回桌面，或需要手动关闭。", "Say whether it recovered, exited or had to be closed.")],
            t("无需特意让游戏再次卡住。", "No need to recreate the hang."),
            t("将时间和操作与 Windows 的无响应记录对照。", "Compare the time and last step to the Windows hang record."),
            t("没有更改设置。", "No settings change."), manual_reason=t("日志没有记录当时的完整画面。", "The logs do not capture the screen.")))
        check_feature(graphics=True)
        if caps.get("diagnostics") is True:
            agent.append(_compare_item(t, hang=True))
        return finish()
    if analysis.get("status") == "historical":
        if caps.get("diagnostics") is True:
            agent.append(_compare_item(t))
        return finish()
    if analysis.get("status") != "likely" or not (ids or flags["vram_over"]):
        branch = triage.get("branch")
        if branch in ("crash_scene", "crash_in_play", "crash_rt") and scope.get("scene_check"):
            manual.append(_item(
                "record_scene", t("补充出错前的操作", "Identify the last action"),
                t("目前只能确认出问题的场景，缺少同时段的故障记录。", "The scene is known but there is no matching fault record."),
                [scope["scene_check"], t("提供最近一次出错时间、时区和报错原文，隐去账号。", "Share the time, time zone and redacted error message.")],
                t("不需要再次触发闪退。", "No need to force another crash."),
                t("把操作时间与已有记录对照。", "Match the action to existing records."),
                t("没有改动。", "No changes."), manual_reason=t("需要你确认当时的操作。", "Only you can confirm what you were doing.")))
        if branch in ("loading_stall", "app_hang"):
            manual.append(_item(
                "record_stall", t("记下卡住的画面和等待时长", "Record the frozen screen and duration"),
                t("还缺少能与这次卡住对应的记录。", "No matching record explains this stall yet."),
                [t("说明卡在启动器、登录还是进入地图时，进度是否继续变化。", "Note whether it stalled in the launcher, at login or during map loading and whether progress continued."),
                 t("如果 Windows 提示未响应，记下时间和时区，以及最后是否自行恢复。", "If Windows reported a hang, note the time, time zone and whether the game recovered.")],
                t("无需特意重现。", "No need to force a reproduction."), t("将这些信息发到对话中。", "Share these details in chat."),
                t("无需改动设置。", "No settings changed."), manual_reason=t("当时的画面需要你描述。", "Only you know what the screen showed.")))
        if branch == "update_fail" or _dict(report.get("observations")).get("software"):
            check_feature(graphics=branch in ("gpu_timeout", "app_hang", "crash_in_play", "crash_rt"),
                          network=branch == "update_fail")
        return finish()

    # The legacy catalogue supplies eligibility and verified links, never authority.
    # Fixed collection (--no-triage) still supports evidence-based manual guidance.
    by_id = {x["id"]: x for x in build_actions(incident, triage)["items"]}
    graphics = any(flags[x] for x in ("gpu_signature", "driver_blacklist", "tdr_4101",
                                       "wrong_adapter", "rt_signature", "vram_over"))
    memory = flags["memory_pressure"]
    loading = bool(ids & {"status_invalid_image_format_c000007b", "dll_not_found_or_missing_runtime",
                          "image_hash_or_checksum_error"})
    no_undo = t("没有更改设置，无需恢复。", "Verification only. No undo needed.")
    retest = t("回到同一场景试一次，记下时间和是否出现相同报错。", "Retest the same scene, note the time and compare new errors.")
    ui_reason = t("请在设置界面记下原来的选项，再决定是否调整。", "You need to check the current value and make the choice in the interface.")
    admin_reason = t("需要你或管理员核对权限和系统级影响。", "You or an administrator must review permissions and system-wide effects.")
    if caps.get("diagnostics") is True and (graphics or memory) and _dict(report.get("deep_profile")).get("status") != "ok":
        agent.append(_item(
            "deep_check", t("检查当前内存和显卡占用", "Check memory and GPU load for five seconds"),
            t("游戏出现过图形或内存错误。先看看现在还有多少可用内存，显卡是否仍在高负荷运行。", "Graphics or memory errors make current resource pressure worth checking."),
            [t("连续 5 秒记录内存和显卡的使用情况。", "Sample system counters for five seconds."),
             t("查看剩余内存、系统换页情况和显卡最高占用率，并与闪退时的记录分开列出。", "Report free RAM, paging and peak GPU activity separately from crash-time readings.")],
            t("检查持续 5 秒，不会启动游戏或更改设置。", "Brief query load. No settings changed or game started."),
            t("结果只反映检查期间的占用情况。读取不到的项目会标为未知。", "Check sample counts and peaks. Missing counters remain unknown."),
            no_undo, kind="check",
        ))
    if "cache_clean" in by_id and "cache_clean" not in excluded and caps.get("cache_preview") is True:
        keys = cache_targets(incident)
        if keys:
            keys, groups = selected_targets(keys)
            agent.append(_cache_item(groups, lang, targets=keys, allow_write=caps.get("cache_apply") is True))
            if caps.get("cache_apply") is True:
                manual.append(_prepare_cache(lang))
    if loading and "sfc_scan" in by_id:
        may_verify = caps.get("sfc_verify") is True
        dlls = ", ".join(missing_system_dlls(incident))
        (agent if may_verify else manual).append(_item(
            "sfc_scan", t("验证受保护的系统文件", "Verify protected system files"),
            t(f"加载出错，系统检查未找到 {dlls}。", f"Loading failed and the system check did not find {dlls}."),
            [t("核对报错模块、系统目录和程序位数。", "Check the module name, system directory and application architecture."),
             t("仅在已有管理员权限的终端运行 sfc /verifyonly，记录结果。", "Use an administrator terminal to run sfc /verifyonly and record the result.")],
            t("验证可能耗时并产生系统日志，不修复文件。", "Verification may take time and write system logs. No files are repaired."),
            t("核对完整性检查与原报错模块是否相符。", "Compare the integrity findings to the original module error."),
            no_undo, risk="medium", kind="check" if may_verify else "manual",
            manual_reason="" if may_verify else admin_reason,
        ))
    if "quality_tier_adjust" in by_id and scope.get("graphics_trial", True):
        rt = (scope["graphics_trial"] == "ray_tracing" if "graphics_trial" in scope else
              flags["rt_signature"] and answers.get("rt_toggle") != "still")
        budget = incident["quality_budget"]
        manual.append(_item(
            "quality_tier_adjust",
            t("关闭光线追踪后再试一次", "Test with ray tracing off") if rt else t("将贴图质量调低一档", "Lower texture quality by one step"),
            (t("这次出现光追错误。", "A ray tracing error was recorded.") if rt else
             t(f"本次显存用量为 {budget['peak_used_mb']:g} MB，超过当时可用的显存预算 {budget['budget_mb']:g} MB。",
               f"This incident used {budget['peak_used_mb']} MB of a {budget['budget_mb']} MB local budget.")),
            [t("进入游戏「设置 → 图像」，记下原值。", "In Settings → Graphics, record the current value."),
             (t("若已开启，只关闭光线追踪。已关闭则跳过。", "If ray tracing is on, disable only that setting. Otherwise skip.") if rt else
              t("只把贴图质量调低一档。如果已经是最低档，请跳过这一步。", "Lower only texture quality by one step. Skip if already at minimum."))],
            t("画面细节可能减少。不会改变设备对应的官方配置档位。", "Visuals may change. The official device tier stays the same."),
            retest, t("在原界面恢复记录的值。", "Restore the original value in the same menu."), manual_reason=ui_reason,
            change="rt_off" if rt else "texture_down",
        ))
    network = bool(ids & {"login_init_failure_text", "update_download_failure", "launcher_download_error"})
    busy = flags["bg_gpu"] and (graphics or memory)
    app_found = check_feature(graphics=graphics, network=network) if (
        not busy or _dict(report.get("observations")).get("software")) else False
    if not app_found and (memory or busy):
        manual.append(_item(
            "background_apps_close",
            t("暂时退出一个占用内存较多的程序", "Temporarily close one memory-intensive app") if memory else
            t("暂时退出一个显卡占用率较高的程序", "Temporarily close one GPU-intensive app"),
            (t("游戏出错时可能缺少可用内存。暂时退出一个不用的程序，看看游戏是否更稳定。", "Memory pressure was recorded. Try reducing concurrent workloads.") if memory else
             t("检查时有后台程序占用较多显卡资源。单次读数无法说明出错时的情况。", "A background application was using GPU resources at check time. Usage at failure is unknown.")),
            [t("在任务管理器中找到一个占用较高、暂时不用的程序，先保存工作。", "Identify a busy app or overlay in Task Manager. Save your work."),
             t("从应用内正常退出，跳过系统和不认识的进程。", "Quit from the app itself. Skip system and unfamiliar processes.")],
            t("应用会暂停工作，未保存的内容可能丢失。", "The app stops working and unsaved changes may be lost."),
            retest, t("重新打开该应用。", "Reopen the application."),
            manual_reason=t("只有你能确认工作已保存、哪些应用可以退出。", "Only you know which apps can close safely and whether your work is saved."),
            change="close_app",
        ))
    if graphics and "engine_ini_backup" in by_id:
        manual.append(_item(
            "engine_ini_backup", t("核对自定义画面设置", "Check custom graphics settings"),
            t("部分画面设置经过自定义调整，请核对修改时间。", "Custom graphics overrides were detected. Check when they changed."),
            [t("保留 Engine.ini 原样，核对闪退前调整的设置。", "Leave Engine.ini untouched and review recent changes."),
             t("仅当游戏中有对应选项时，记下原值并恢复其中一项默认值。", "If a matching in-game option exists, note its value and reset just that option.")],
            t("画面效果可能改变。", "Visuals may change."), retest,
            t("从游戏界面改回原值。", "Restore the recorded value in game."), manual_reason=ui_reason,
        ))
    if loading and not ({"runtime_install", "sfc_scan", "launcher_repair"} & by_id.keys()):
        manual.append(_item(
            "identify_module", t("核对启动报错中的文件名和位数", "Identify the reported module and architecture"),
            t("加载失败，尚不能确认需要哪种组件。", "The failed component has not yet been identified."),
            [t("查看启动器或游戏错误框，记录文件名、错误码和出错程序。", "Note the module, error code and failed program in the launcher or game dialog."),
             t("在任务管理器「详细信息」中查看该程序的平台列。看不到时请注明未知。", "Check the Platform column for the program in Task Manager → Details. Mark it unknown if unavailable.")],
            t("只核对信息，不下载单个 DLL。", "Check only. Do not download individual DLLs."),
            t("对照运行库检查中的同名组件和位数。", "Compare the name and architecture to the runtime checks."), no_undo,
            manual_reason=t("只有你能看到当时的报错窗口。", "Only you can see the error dialog."),
        ))
    if "login_init_failure_text" in ids:
        manual.append(_item(
            "check_service", t("查看服务器是否正在维护", "Check the sign-in maintenance window"),
            t("登录初始化失败，需要核实服务是否可用。", "The sign-in failure may overlap scheduled maintenance."),
            [t("在官方启动器公告中核对服务器、版本和维护时间。", "Check the server, version and maintenance time in launcher notices."),
             t("如在维护期内，等维护结束后重试一次。仍失败时记录错误码。", "If under maintenance, retry once after it ends. Note any further error code.")],
            t("不修改网络设置，不提供账号密码。", "Leave network settings unchanged and keep credentials private."),
            t("确认能否进入角色画面。", "Check whether the character screen loads."), no_undo,
            manual_reason=t("登录和服务器选择需要你本人完成。", "You must sign in and select your server yourself."),
        ))
    if "launcher_repair" in by_id or "pak_iostore_corruption" in ids:
        discovery = _dict(report.get("game_discovery"))
        steam = (discovery.get("source") == "steam"
                 or _dict(_dict(by_id.get("launcher_repair")).get("gui")).get("app_hint") == "Steam")
        verify_steam = t("Steam 库 → 无限暖暖 → 属性 → 已安装文件 → 验证游戏文件的完整性。",
                         "Steam Library → Infinity Nikki → Properties → Installed Files → Verify integrity.")
        verify_official = t("确认使用官方启动器后，在菜单中选择「修复」或「资源检测」，等待完成。",
                            "If using the official launcher, select Repair or Resource Check from its menu and wait for completion.")
        paths = [verify_steam] if steam else [verify_official]
        if not steam and not discovery.get("install_dir"):
            paths = [t("先确认安装渠道，只使用下列匹配的一条路径。", "Confirm your install channel and follow only its matching path."),
                     verify_steam, verify_official]
        manual.append(_item(
            "launcher_repair", t("验证游戏文件完整性", "Verify the game files in your launcher"),
            t("游戏读取文件时出错，可能有文件缺失或下载不完整。", "Resource reads or integrity checks failed."),
            [t("确认出错的文件属于游戏，记下自定义设置，检查磁盘空间。", "Confirm the file belongs to the game, note custom settings and check free disk space."),
             *paths],
            t("客户端可能下载或替换文件。", "The client may download or replace files."), retest,
            t("没有通用撤销功能，若问题加重请保留结果并联系渠道客服。", "No universal undo. Keep the result and contact launcher support if symptoms worsen."),
            manual_reason=t("游戏文件只能通过你的官方客户端操作。", "Only your official client should manage game files."),
            launcher="steam" if steam else "official" if discovery.get("install_dir") else "unknown",
        ))
    if "resource_manage" in by_id:
        manual.append(_item(
            "resource_manage", t("补全下载失败的区域资源", "Check region downloads"),
            t("有下载失败记录。", "A download failed."),
            [t("官方启动器 → 资源管理，找到出错区域。", "Official launcher → Resource Management → affected region."),
             t("仅补全缺失的资源，等待校验。", "Download only missing resources and wait for verification.")],
            t("占用网络流量和磁盘空间。", "Uses bandwidth and disk space."), retest,
            t("后续通过启动器管理资源。", "Manage downloaded resources in the launcher."), manual_reason=ui_reason,
        ))
    if "runtime_install" in by_id and loading:
        arches = ", ".join(missing_vc_arches(incident))
        manual.append(_item(
            "runtime_install", t("核对并安装匹配的 VC++ 运行库", "Check and install the matching VC++ runtime"),
            t(f"本次加载出错，系统未安装 {arches} 运行库。", f"Loading failed and the {arches} runtime is absent."),
            [t("先核对报错模块和程序位数。仅当缺少的 VC++ 组件与报错匹配才继续。",
               "Match the reported module and app architecture. Continue only if the missing VC++ component matches."),
             t("从微软官方页选择对应安装包，核对微软签名，按安装器提示操作。", "Select the matching Microsoft installer, check its signature and follow the prompts.")],
            t("影响共享组件，安装器可能提示重启。", "Shared components may change and a restart may be requested."), retest,
            t("记录原版本，不自行卸载共享运行库。", "Note the old version. Do not remove a shared runtime yourself."),
            risk="medium", manual_reason=admin_reason, url=by_id["runtime_install"]["gui"]["url"],
        ))
    changed = scope.get("driver_changed_since_log", _dict(ce.get("driver_comparison")).get(
        "driver_changed_since_log", ce.get("driver_changed_since_log")))
    if "driver_install" in by_id and changed is not True:
        vendor = driver_target(incident)[1].upper()
        manual.append(_item(
            "driver_install", t(f"检查 {vendor} 显卡驱动是否兼容", f"Check {vendor} driver compatibility"),
            t("本次记录有图形设备异常或驱动兼容提示，尚不能认定驱动损坏。", "The device error or compatibility warning does not establish driver damage."),
            [t("在厂商官网核对独显型号、系统和版本说明。", "Match the GPU and OS to the vendor release notes."),
             t("只有确认版本适用且能回退时，才用官方安装器交互式更换驱动。", "Use the official installer only if a compatible change is justified and a rollback is available.")],
            t("可能短暂黑屏或需要重启，由你决定时机。", "The screen may go blank briefly. You decide when to restart."), retest,
            t("提前保留旧版，异常时在设备管理器核对回退选项。", "Keep the old version and check Roll Back Driver in Device Manager if needed."),
            risk="medium", manual_reason=admin_reason, url=by_id["driver_install"]["gui"]["url"],
        ))
    if memory and "pagefile_enable" in by_id:
        manual.append(_item(
            "pagefile_enable", t("检查 Windows 虚拟内存设置", "Check virtual memory settings"),
            t("有内存压力记录，页面文件被关闭或上限偏小。", "Memory pressure was recorded and the paging file is disabled or capped too low."),
            [t("高级系统设置 → 性能设置 → 高级 → 虚拟内存，记下原值并确认空间。",
               "Advanced System Settings → Performance Settings → Advanced → Virtual Memory. Note current values and free space."),
             t("确认需要调整时，选择系统管理大小，按提示决定重启时机。", "If appropriate, select System managed size and follow the restart prompt.")],
            t("改变系统磁盘占用，可能需要重启。", "Disk usage changes and a restart may be needed."), retest,
            t("按记录恢复各盘原设置。", "Restore each drive's original settings."), manual_reason=admin_reason, risk="medium",
        ))
    if graphics and "gpu_preference_high_performance" in by_id:
        manual.append(_item(
            "gpu_preference_high_performance", t("查看游戏正在用哪张显卡", "Check which GPU the game uses"),
            t("未设置显卡偏好，仍需确认游戏是否使用核显。", "GPU preference is unset. Check whether the integrated GPU is actually in use."),
            [t("对照本次游戏日志的显卡名称。已用独显或无法确认时跳过。", "Check the GPU name in this game's log. Skip if discrete or unknown."),
             t("设置 → 系统 → 屏幕 → 图形 → 游戏选项，记下原值后选择高性能独显。", "Settings → System → Display → Graphics → Game options. Record the current choice and select the discrete GPU.")],
            t("可能增加功耗。", "May increase power use."), retest,
            t("恢复原显卡偏好。", "Restore the original preference."), manual_reason=ui_reason,
        ))
    if graphics and "tdr_restore_default" in by_id:
        keys = ", ".join(dict.fromkeys(name for code, name in TDR_KEYS.items() if code in policy_codes(incident)))
        manual.append(_item(
            "tdr_restore_default", t("检查显卡超时设置是否被修改", "Review GPU timeout policy"),
            t(f"{keys} 偏离默认值，不能据此断定闪退原因。", f"{keys} differs from the default. This alone does not establish a cause."),
            [t("核对微软说明及已安装的调优软件，询问管理员该项由谁配置。", "Check Microsoft guidance and tuning software. Ask the administrator who set this value."),
             t("保持原值，不自行修改注册表。", "Leave the registry unchanged.")],
            t("改变超时策略会影响整台电脑，当前只需核实。", "Changes affect the entire system. Review only."), retest, no_undo,
            manual_reason=admin_reason, risk="medium", url=by_id["tdr_restore_default"]["gui"]["url"],
        ))
    if caps.get("diagnostics") is True:
        agent.append(_compare_item(t))
    return finish()


def _compare_item(t, *, hang=False):
    if hang:
        return _item(
            "diagnostics_compare", t("核对游戏无响应的记录", "Check when the game stopped responding"),
            t("对照卡住的时间，可以确认哪些记录和这次无响应有关。", "The time of the freeze helps identify relevant events."),
            [t("请告诉 AI 游戏卡住的时间、时区和当时的操作，无需重新触发。", "Share the time, time zone and last action. No need to recreate the hang."),
             t("AI 会核对同一时段的游戏日志和 Windows 事件。", "AI will check game logs and Windows events from that time.")],
            t("只查看已有记录，不启动游戏或更改设置。", "Only existing records are read. No game launch or setting changes."),
            t("查看无响应前后是否还有报错。单独一条无响应记录不能解释原因。", "Look for other errors around the hang. A hang record alone cannot explain the cause."),
            t("没有更改设置，无需恢复。", "No settings change."), kind="check", requires_retest=True,
        )
    return _item(
        "diagnostics_compare", t("检查相同的错误是否再次出现", "Compare crash logs for the time you provide"),
        t("对比两次记录，可以看出这次和上次遇到的问题是否相同。", "Check whether this incident matches the earlier error."),
        [t("请告诉 AI 出错或重新测试的时间、当时的操作和结果。", "Wait for your incident or retest time, steps and outcome."),
         t("AI 会查看对应时段的游戏和系统日志，逐一比对报错。", "Read game and system logs and compare errors in that time window to this baseline.")],
        t("仅读取本机记录，不会启动游戏或修改设置。", "Local reads only. No game launch or settings changes."),
        t("结合你实际遇到的情况和新增报错判断效果。没有新日志时还不能确认问题已解决。", "Separate your feedback from log changes. Missing records do not prove a fix."),
        t("没有更改设置，无需恢复。", "Verification only. No undo needed."), kind="check", requires_retest=True,
    )
