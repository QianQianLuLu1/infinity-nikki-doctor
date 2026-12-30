"""One named operation per live preview. No local paths or executable text enter a card."""
from __future__ import annotations

import re

from scripts.actions_approval import ApprovalError, PLAN_SCHEMA, REPAIRS
from scripts.player_context import PRODUCTS, FEATURES
from scripts.triage_evidence import driver_target, missing_vc_arches, policy_codes

# Each tuple is a title, impact, verification and recovery. Public copy is independent of
# raw console output, command names and the user's choice of a private installation path.
CARDS = {
    "power_plan": (
        ("临时切换电源计划", "Try a different power plan"),
        ("只切换已有计划。功耗、温度和风扇噪声可能上升。", "Switch existing plans only. Power, heat and fan noise may rise."),
        ("核对当前计划，在同一场景观察帧率。", "Check the active plan and compare frame rate in the same scene."),
        ("到时自动恢复原计划。若中断，可用本机恢复记录撤销。", "Restore the original plan at timeout. Use the local recovery record after interruption.")),
    "gpu_preference": (
        ("让游戏优先使用高性能显卡", "Prefer the high-performance GPU for this game"),
        ("仅改当前用户的游戏图形偏好，可能增加功耗。重开游戏后生效。", "Changes this user's per-game preference. May increase power use. Reopen the game to apply."),
        ("核对 Windows 偏好，再从新游戏日志确认实际渲染设备。", "Check the saved preference and the rendering adapter in a new game log."),
        ("还原该程序的原选项，保留其他程序和设置。", "Restore this app's previous preference, leaving other apps and settings untouched.")),
    "graphics_reset": (
        ("备份并重置游戏画面设置", "Back up and reset display settings"),
        ("退出游戏与启动器后将单个明文用户配置改名保留。下次启动可能重建分辨率、帧率上限等选项。",
         "With the game and launcher closed, keep a renamed copy of the plain settings file. The next launch may reset resolution and the frame cap."),
        ("核对备份内容。下次启动检查游戏是否已重建设置。", "Verify the backup and check whether the game recreates settings on the next launch."),
        ("退出游戏后恢复原文件，新生成的配置会另存保留。", "Restore while closed. Any newly generated settings are kept separately.")),
    "pagefile_auto": (
        ("让 Windows 自动管理虚拟内存", "Let Windows manage paging automatically"),
        ("需要管理员权限。影响所有驱动器，系统盘占用可能增加。由你决定重启时间。",
         "Administrator access required. Affects all drives and may use system disk space. Choose when to restart."),
        ("复查自动管理标记。重启后再核对实际分配和内存不足记录。", "Recheck the policy, then verify allocation and memory errors after restart."),
        ("保存每盘原值。原条目未变时可撤销，否则对照记录手动恢复。", "Record each drive. Undo if entries match, otherwise restore them manually from the record.")),
    "dism_repair": (
        ("修复 Windows 组件存储", "Repair the Windows component store"),
        ("管理员操作，可能通过 Windows Update 下载文件。耗时较长，可能需要重启。", "Requires admin rights and may download via Windows Update. Allow time and a possible restart."),
        ("检查 DISM 退出码与完成信息，再单独评估系统文件。", "Review DISM completion and exit code before assessing system files."),
        ("无逐文件撤销功能。先保存工作，准备可用的系统备份。", "No file-by-file undo. Save work and prepare a system backup first.")),
    "sfc_repair": (
        ("检查并修复受保护的 Windows 文件", "Check and repair protected Windows files"),
        ("管理员操作，可能替换受损的系统文件。等待扫描结束，可能需要重启。", "Requires admin rights. May replace damaged system files. Wait for completion. A restart may be needed."),
        ("复查完整性验证与 CBS 结果。仅凭进程退出不能证明损坏已修复。", "Recheck integrity and the CBS result. Process exit alone cannot confirm repairs."),
        ("无法逐项撤销。必要时从事先准备的系统备份恢复。", "No individual undo. Use a pre-existing system backup if needed.")),
    "verify_client": (
        ("通过官方客户端校验游戏文件", "Verify files in the official client"),
        ("客户端可能联网下载并替换损坏的资源。先保存自定义设置并确认可用空间。", "The client may download and replace damaged assets. Save custom settings and check disk space."),
        ("等待客户端显示校验结果，再核对同一场景的资源错误。", "Wait for the client result and check new resource errors in the same scene."),
        ("官方校验没有通用的撤销方式。保留客户端结果。", "No general undo. Keep the client result.")),
    "vc_setup": (
        ("安装或修复微软 VC++ 运行库", "Install or repair the Microsoft VC++ runtime"),
        ("从微软获取匹配位数的安装包。共享组件会变化，可能需要提权和重启。", "Download the matching Microsoft package. Shared components change. Elevation and restart may be required."),
        ("核对安装结果与对应位数的组件版本，再尝试启动。", "Check setup outcome and the installed architecture and version before retrying launch."),
        ("保留原版本记录。不自动卸载共享组件。", "Record the old version. Do not automatically uninstall a shared component.")),
    "gpu_setup": (
        ("协助安装官方显卡驱动", "Assist with official graphics driver installation"),
        ("联网获取对应厂商的驱动，需要管理员权限，可能短暂黑屏并要求重启。", "Download from the GPU vendor. Requires admin rights. Expect possible screen blanking and a restart."),
        ("从同一块显卡复查版本。只对比更换后新产生的记录。", "Recheck this adapter's version. Compare only new records after installation."),
        ("先保留可用旧版。若出现回归，核对设备管理器的回退选项。", "Keep a working previous installer. Check Device Manager rollback if issues worsen.")),
    "quit_app": (
        ("正常退出一个已确认冲突的程序", "Quit one confirmed conflicting app normally"),
        ("先保存工作和录制。若出现保存对话框，由你决定。不会强行结束进程。", "Save work and recordings. You answer save prompts. No forced termination."),
        ("核对该程序已退出，在同一场景观察。", "Verify the selected app exited, then compare the same scene."),
        ("按需重新打开该程序。", "Reopen the application when needed.")),
}

REASONS = {
    "power_plan": ("在接电状态下对比同一场景，观察供电策略是否影响帧率。",
                   "Compare the same scene on AC power to check how the power plan affects frame rate."),
    "gpu_preference": ("游戏正在使用集成显卡。切换偏好后可对照实际渲染设备和帧率。",
                       "The game is using integrated graphics. Compare the rendering adapter and frame rate after the change."),
    "graphics_reset": ("保留旧设置，让游戏重新生成配置，便于对照画面异常是否还出现。",
                       "Keep the old file and compare display behavior with newly generated settings."),
    "pagefile_auto": ("已有内存压力和页面文件受限的记录。自动管理可让 Windows 按需调整。",
                      "Memory pressure coincided with restricted paging. Windows can adjust the page file as needed."),
    "dism_repair": ("已核对 Windows 组件存储损坏记录。修复组件后再检查系统文件。",
                    "Windows reported component store corruption. Recheck system files after repairing the store."),
    "sfc_repair": ("已确认系统文件完整性异常且组件存储可用，可让 Windows 修复受损文件。",
                   "Integrity problems were confirmed. Windows can use the healthy component store to repair protected files."),
    "verify_client": ("让对应客户端检查是否有缺失或损坏的游戏资源。", "Check for missing or damaged files through the game client."),
    "vc_setup": ("故障模块与缺失或损坏的 VC++ 组件相符，需按出错程序的位数修复。",
                 "The failing module matches a missing or damaged VC++ component. Use the app’s architecture."),
    "gpu_setup": ("已核对显卡和驱动版本。只更换这一版驱动，再比较新产生的记录。",
                  "The adapter and driver versions have been checked. Change the driver alone and compare fresh logs."),
    "quit_app": ("已在同一场景确认冲突。仅退出这个应用，保留其他程序。",
                 "A conflict was confirmed in the same scene. Close only this app and leave others running."),
}

CHANGES = {"power_plan": "power_plan", "gpu_preference": "gpu_preference", "graphics_reset": "graphics_reset",
           "pagefile_auto": "pagefile_auto", "dism_repair": "dism", "sfc_repair": "sfc",
           "verify_client": "verify_files", "vc_setup": "runtime", "gpu_setup": "driver", "quit_app": "close_app"}
ADMIN = {"dism_repair", "sfc_repair", "pagefile_auto", "gpu_setup", "vc_setup"}
ONLINE = {"verify_client", "vc_setup", "gpu_setup", "dism_repair"}
REVERSIBLE = {"power_plan", "gpu_preference", "graphics_reset", "pagefile_auto"}


def require(condition, message):
    if not condition:
        raise ApprovalError(message)


def check_context(report, action, facts, *, restore=False):
    """Reconcile current evidence with facts the host verified independently of the report."""
    require(action in REPAIRS and isinstance(facts, dict), "Unknown repair")
    require((report.get("redaction") or {}).get("applied") is True
            and (report.get("schema_version") == "m2.v1" or
                 (report.get("schema_version") == "repair_request.v1" and
                  (restore or action in ("verify_client", "graphics_reset"))))
            and (report.get("repair_plan") or {}).get("purpose") in (("diagnosis", "windows_repair") if restore else ("diagnosis",))
            and report.get("mode") not in ("feedback", "health_history", "quality_trial", "update_check",
                                           "summary_comparison", "quality_comparison"), "Use a fresh redacted diagnosis")
    plan = report["repair_plan"]
    require(plan.get("schema_version") == PLAN_SCHEMA and (restore or plan.get("status") in ("pending", "unavailable")),
            "Review the current diagnosis before preparing a repair")
    analysis = report["analysis"]
    scope = analysis.get("scope") or {}
    ids = set(analysis.get("rule_ids", []))
    if restore:
        require(action in REVERSIBLE, "No automatic restore for this operation")
        return
    require(not (scope.get("system_stop") or scope.get("fatal_hardware_error")
                 or "whea_fatal_hardware_error" in ids or "incident_choices" in analysis
                 or analysis.get("status") in ("historical", "pending_incident")), "Review current incident and system stability first")
    require(not (report.get("comparison") and (report.get("test_info") or {}).get("outcome") == "no_recurrence"),
            "Observe this retest before changing more settings")
    manual = {r["id"] for r in report["repair_plan"]["manual"]}
    if action == "power_plan":
        require(scope.get("performance") and facts.get("on_ac") is True, "Confirm mains power and a performance issue")
    elif action == "gpu_preference":
        gpu = report.get("gpu", {})
        require(gpu.get("has_discrete_gpu") and gpu.get("has_integrated_gpu")
                and scope.get("game_gpu_kind") != "discrete"
                and (scope.get("game_gpu_kind") == "integrated" or facts.get("integrated_in_use") is True),
                "Confirm the active game adapter, not just its Windows preference")
    elif action == "graphics_reset":
        require(facts.get("reset_requested") is True, "First confirm the player wants to reset display settings")
    elif action == "pagefile_auto":
        require(ids.intersection({"out_of_memory_explicit", "crashcontext_oom_flag", "low_free_ram_pressure"})
                and policy_codes(report).intersection({"pagefile_disabled", "pagefile_max_too_small"})
                and facts.get("space_checked") is True, "Need memory pressure, a paging issue and sufficient space")
    elif action in ("dism_repair", "sfc_repair"):
        require(facts.get("corruption_confirmed") is True and facts.get("backup_ready") is True,
                "Confirm Windows integrity findings and a usable system backup")
        if action == "sfc_repair":
            require(facts.get("store_ready") is True, "Check the component store before SFC")
    elif action == "verify_client":
        require(("launcher_repair" in manual or facts.get("verify_requested") is True)
                and facts.get("space_checked") is True and facts.get("channel") in ("steam", "official"),
                "Verify the client's game, channel and space first")
    elif action == "vc_setup":
        arch = facts.get("arch")
        require(arch in ("x64", "x86") and facts.get("module_matched") is True
                and (arch in missing_vc_arches(report) or facts.get("runtime_damage") is True),
                "Match the affected VC++ module, program architecture and component status")
    elif action == "gpu_setup":
        from scripts.parse_driver_versions import matches, release_version
        target = driver_target(dict(report, crash_evidence={"adapter_runtime_info": scope.get("adapter_runtime_info") or {}}))
        require(target and "driver_install" in manual and not any(scope.get(k) for k in (
                "adapter_mismatch", "driver_changed_since_log", "multi_driver_recurrence", "historical"))
                and facts.get("compatible") is True and facts.get("rollback_ready") is True,
                "Verify exact GPU, OS, vendor version and rollback before offering setup")
        card, gpu_vendor = target
        vendor = {"nvidia":"NVIDIA", "amd":"AMD", "intel":"Intel"}[gpu_vendor]
        version, old = facts.get("version"), card.get("driver_version")
        require(isinstance(version, str) and re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,4}", version)
                and release_version(vendor, version) and isinstance(old, str)
                and re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,4}", old)
                and matches(vendor, old, version) is not True and card.get("name"),
                "Check the installed version and choose a different official release")
        if matches(vendor, old, version) is None:
            require(facts.get("version_change_checked") is True, "Match OEM and vendor version numbers first")
    elif action == "quit_app":
        key = facts.get("app")
        require(key in PRODUCTS and key not in ("steam_overlay", "gamebar")
                and FEATURES.get(key) in ("overlay", "recording")
                and (report.get("observations") or {}).get("software", {}).get(key) == "confirmed"
                and facts.get("saved") is True, "Confirm the conflicting app and save work first")


def assisted_target(report, action, facts, en):
    if action == "verify_client":
        return "Steam · Infinity Nikki" if facts["channel"] == "steam" else ("Official launcher" if en else "无限暖暖官方启动器")
    if action == "vc_setup":
        return "Microsoft Visual C++ v14 · " + facts["arch"]
    if action == "quit_app":
        return PRODUCTS[facts["app"]]
    scope = report["analysis"].get("scope") or {}
    card, _ = driver_target(dict(report, crash_evidence={"adapter_runtime_info": scope.get("adapter_runtime_info") or {}}))
    return f"{card['name']} · {card.get('driver_version') or '?'} → {facts['version']}"


def choices(report):
    """Follow-up entry points only. These never confer execution privileges."""
    plan, analysis = report.get("repair_plan") or {}, report.get("analysis") or {}
    scope = analysis.get("scope") or {}
    if (plan.get("purpose") != "diagnosis" or plan.get("status") not in ("pending", "unavailable")
            or scope.get("system_stop") or scope.get("fatal_hardware_error")
            or analysis.get("status") in ("historical", "pending_incident", "reported")):
        return []
    hints = {"launcher_repair": "verify_client", "runtime_install": "vc_setup", "driver_install": "gpu_setup",
             "pagefile_enable": "pagefile_auto"}
    keys = []
    if scope.get("game_gpu_kind") == "integrated" and (report.get("gpu") or {}).get("has_discrete_gpu"):
        keys.append("gpu_preference")
    if scope.get("performance") and ((report.get("system") or {}).get("portable") or {}).get("saving") is True:
        keys.append("power_plan")
    software = (report.get("observations") or {}).get("software") or {}
    if any(state == "confirmed" and app in PRODUCTS and app not in ("steam_overlay", "gamebar")
           and FEATURES.get(app) in ("overlay", "recording") for app, state in software.items()):
        keys.append("quit_app")
    keys.extend(hints[item["id"]] for item in plan["manual"] if item["id"] in hints)
    return keys


def player_step(report, lang):
    """Show who handles a restart, installer or game test, even without a U item."""
    row = report["repair_plan"]["agent"][0]
    def t(zh, english):
        return english if lang == "en" else zh
    if row.get("repair_state"):
        return (report.get("follow_up") or {}).get("next_step") or row["verify"][0]
    if row["id"] in ("gpu_setup", "vc_setup"):
        return t("核对发布者和版本。安装确认、UAC 和重启由你决定。",
                 "Check publisher and version. You control setup, UAC and restart.")
    if row["id"] == "quit_app":
        return t("先保存工作。出现保存提示时由你决定。", "Save work first. You control any save prompts.")
    if row["id"] == "power_plan" and not row.get("undo"):
        return t("接通电源，在约定时段内自行对照同一场景。", "Stay on AC power and compare the same scene during the trial.")
    if row["requires_admin"]:
        return t("先保存工作。管理员确认和何时重启由你决定。", "Save work first. You control elevation and restart timing.")
    return t("核对目标。操作后由你决定何时启动游戏验证。",
             "Check the target. Choose when to reopen the game and test it.")
