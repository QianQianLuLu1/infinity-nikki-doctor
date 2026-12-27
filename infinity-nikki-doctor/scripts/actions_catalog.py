"""Action catalog: candidate reference items derived from evidence, for executing-Agent decision.

Positioning (aligned with the knowledge-base Skill contract):
* This Skill supplies candidate reference items (`candidate_only=True`), never final orders.
* The executing AI Agent reviews each item against local environment, logs, user feedback
  and latest online-verified official sources, and decides to adopt, adapt, reject or supplement.
* The Skill itself never downloads, installs drivers, closes processes, edits registry, reboots
  or touches game directories. Silent driver-install flags are deliberately NOT emitted.
* No irrelevant fallback actions are forced onto a clean/unknown snapshot.

Pure module: takes the snapshot + triage result, returns plain dicts.
"""

from __future__ import annotations

from typing import Any

from scripts.actions_spec import build_action_set
from scripts.triage_evidence import (
    TDR_KEYS, build_evidence_flags, cache_targets, driver_target, eligible_actions,
    missing_system_dlls, missing_vc_arches, policy_codes,
)

VENDOR_PAGES = {
    "nvidia": "https://www.nvidia.cn/geforce/drivers/",
    "amd": "https://www.amd.com/zh-cn/support",
    "intel": "https://www.intel.cn/content/www/cn/zh/download-center/home.html",
}
VC_REDIST_URL = "https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170"


def _d(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _l(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _runtime_action(snapshot: dict) -> dict:
    architectures = "、".join(missing_vc_arches(snapshot))
    return {
        "id": "runtime_install", "kind": "gui",
        "title": f"核对微软 Visual C++ 运行库（{architectures}）",
        "why": f"注册表在位检查显示 {architectures} 的 VC++ 运行库未安装。需对照报错中的组件和程序架构。",
        "risk": "medium", "requires_admin": True, "restart_required": False,
        "gui": {"url": VC_REDIST_URL, "steps": [
            "先确认缺失组件与出错程序对应，再由用户决定是否使用微软官方交互式安装器。",
            f"只核对提示涉及的架构（{architectures}），确认微软数字签名。不要从第三方下载单个 DLL。",
        ]},
        "verify": ["若已安装，复查 runtime_libs.vc_runtime 中相应架构的状态，再对照相同启动步骤。"],
        "rollback": ["安装前记录原版本及恢复路径。共享运行库影响其他应用，不建议自行卸载。"],
        "notes": ["安装器若提示重启，由用户决定重启时机。"],
        "evidence_links": [VC_REDIST_URL],
    }


def _driver_action(snapshot: dict[str, Any]) -> dict[str, Any] | None:
    target = driver_target(snapshot)
    if not target:
        return None
    primary, vendor = target
    ce = _d(snapshot.get("crash_evidence"))
    comparison = _d(ce.get("driver_comparison"))
    current = primary.get("driver_version")
    compared = comparison.get("current_wmi_driver_version")
    old = comparison.get("log_driver_version")
    changed = comparison.get("driver_changed_since_log", ce.get("driver_changed_since_log"))
    # Legacy snapshots may have compared the first (integrated) GPU to the game's discrete GPU.
    if current and compared and current != compared:
        changed = None
        old = None
    why = (f"存在图形设备异常或驱动兼容提示。物理独显 {primary.get('name') or vendor.upper()} "
           f"当前驱动 {current or '未获取'}，崩溃时记录 {old or '未获取'}。")
    steps = []
    if changed is True and current and old:
        why += "这条日志生成后已经换过驱动。需要查看新版本下的记录。"
        steps.append("先确认当前版本下是否仍有新崩溃，未复现时无需继续换驱动。")
    steps.extend([
        f"在 {vendor.upper()} 官方支持页核对同一型号、系统和版本的已知问题。",
        "只有确认适用并经用户同意后，才考虑由用户通过厂商安装界面交互式更换驱动。",
    ])
    return {
        "id": "driver_install", "kind": "gui",
        "title": f"核对 {vendor.upper()} 物理独显驱动的版本与兼容性",
        "why": why, "risk": "medium", "requires_admin": True, "restart_required": True,
        "gui": {"url": VENDOR_PAGES[vendor], "steps": steps},
        "verify": ["若已更换，核对该物理显卡的驱动版本，复测同一场景，只比较变更后的新记录。"],
        "rollback": ["更换前确认可回退的旧版。若出现回归，由用户在设备管理器中核对回退选项。"],
        "notes": ["仅核对版本无需重启。若安装器提示重启，由用户决定时机。"],
    }


def _launcher_repair_action(snapshot: dict[str, Any]) -> dict[str, Any] | None:
    discovery = _d(snapshot.get("game_discovery"))
    install_dir = discovery.get("install_dir")
    if not install_dir:
        return None
    steam = discovery.get("source") == "steam" or "/steamapps/" in str(install_dir).replace("\\", "/").lower()
    path = ("Steam 库 → 无限暖暖 → 属性 → 已安装文件 → 验证游戏文件的完整性" if steam
            else "确认安装渠道，若使用官方启动器，在菜单中选择修复或资源检测")
    return {
        "id": "launcher_repair",
        "kind": "gui",
        "title": "通过安装渠道核对游戏文件完整性",
        "why": "捕获到资源包读取或映像校验异常，先确认报错文件属于游戏客户端。",
        "risk": "low",
        "requires_admin": False,
        "restart_required": False,
        "gui": {
            "steps": [
                "先记录自定义设置。官方工具可能重新下载或替换文件，是否进行校验由用户决定。",
                path,
            ],
            "app_hint": "Steam" if steam else "《无限暖暖》官方启动器",
        },
        "verify": ["校验后复测相同场景，只比较新产生的资源包或校验错误。"],
        "rollback": ["官方校验没有通用的一键撤回方式。若问题加重，停止重复修复，保留结果并联系对应渠道客服。"],
        "notes": ["校验前按客户端实际提示确认磁盘空间充足。"],
    }


def _resource_manage_action() -> dict[str, Any]:
    return {
        "id": "resource_manage",
        "kind": "gui",
        "title": "检查启动器中的资源下载进度",
        "why": "3.0 起部分资源按需下载。区域资源下载不完整时，进入对应场景可能会出错。",
        "risk": "low",
        "requires_admin": False,
        "restart_required": False,
        "gui": {
            "steps": ["由用户打开官方启动器 → 资源管理", "查看对应游玩区域/剧情资源包下载状态", "如有缺失由用户决定是否下载，等待校验完成后再对照测试"],
            "app_hint": "《无限暖暖》官方启动器",
        },
        "verify": ["核对下载与校验状态，再进入相同场景复测。"],
        "rollback": ["仅核对无需回滚。若已补全资源，后续按官方资源管理界面提供的选项处理。"],
    }


def _cache_clean_action(snapshot) -> dict[str, Any]:
    command = ["python", "-B", "scripts/clean_cache.py", "plan", "--targets", ",".join(cache_targets(snapshot))]
    return {
        "id": "cache_clean",
        "kind": "command",
        "title": "清理着色器缓存",
        "why": "游戏准备画面时出错，重新生成缓存可能有帮助。先查看文件清单，清理前还需要再次确认。",
        "risk": "medium",
        "requires_admin": False,
        "restart_required": False,
        "dry_run": list(command),
        "argv": list(command),
        "verify": ["核对文件夹、文件数量、占用空间和备份位置。清理后，在原场景观察是否再次报错。"],
        "rollback": ["保留备份清单。需要恢复时先查看可恢复文件，再单独确认。已有文件会保留。"],
        "notes": ["这条命令只列出缓存信息。确认清理后，AI 先备份并核对文件，校验通过后才会删除。"],
    }


def _tdr_action(snapshot: dict) -> dict:
    codes = policy_codes(snapshot)
    keys = "、".join(dict.fromkeys(key for code, key in TDR_KEYS.items() if code in codes))
    return {
        "id": "tdr_restore_default", "kind": "gui",
        "title": f"核对显卡超时检测策略（{keys}）",
        "why": f"只读检查发现 {keys} 非默认。该项只是配置线索，不能证明导致闪退。",
        "risk": "medium", "requires_admin": False, "restart_required": False,
        "gui": {
            "url": "https://learn.microsoft.com/en-us/windows-hardware/drivers/display/timeout-detection-and-recovery",
            "steps": [f"对照报告中 {keys} 的值和微软说明，确认是否由管理员或调优软件配置。保持其他项原样。"],
        },
        "verify": [f"若由管理员另行处理，复查 {keys} 读数，核对新发生的超时事件。"],
        "rollback": ["核对本身无需回滚。若后续要变更，需事先征得明确同意，由管理员备份相应原值并确认恢复方法。"],
        "notes": ["此处仅核对。实际策略变更可能需要重启，由用户决定。"],
    }


def _pagefile_action() -> dict:
    return {
        "id": "pagefile_enable", "kind": "gui",
        "title": "核对页面文件设置和崩溃时的内存余量",
        "why": "检测到页面文件关闭或上限偏小。需结合崩溃时的内存余量及内存不足的报错核对。",
        "risk": "medium", "requires_admin": True, "restart_required": True,
        "gui": {"uri": "ms-settings:about", "steps": [
            "高级系统设置 → 性能设置 → 高级 → 虚拟内存。先记录各驱动器原设置并确认可用空间。",
            "若确认存在内存压力，由用户决定是否改为系统托管。仅核对无需更改或重启。",
        ]},
        "verify": ["若修改，按系统提示决定重启时机，再复查页面文件策略和新发生的内存不足记录。"],
        "rollback": ["由用户按修改前记录恢复各驱动器的配置。"],
    }


def _gpu_preference_action() -> dict:
    return {
        "id": "gpu_preference_high_performance", "kind": "gui",
        "title": "核对游戏实际使用的显卡",
        "why": "双显卡机型没有设置高性能首选项，仍需核对实际渲染设备。",
        "risk": "low", "requires_admin": False, "restart_required": False,
        "gui": {"uri": "ms-settings:display-advancedgraphics", "steps": [
            "先对照游戏记录中的适配器名称。已用独显时无需调整。",
            "若使用核显，记录原首选项，由用户在图形设置中为游戏临时选择高性能显卡。",
        ]},
        "verify": ["重新启动游戏，确认新记录中的渲染设备和同一场景是否仍崩溃。"],
        "rollback": ["在图形设置中按原记录恢复应用首选项。"],
    }


def _sfc_action(snapshot: dict) -> dict:
    names = "、".join(missing_system_dlls(snapshot))
    return {
        "id": "sfc_scan", "kind": "command",
        "title": "只读验证受保护系统文件的完整性",
        "why": f"在系统目录未检测到 {names}。先核对位数和文件可访问性，不据此推断缺少 VC++。",
        "risk": "medium", "requires_admin": True, "restart_required": False,
        "argv": ["sfc", "/verifyonly"],
        "verify": ["仅在用户明确同意后考虑管理员验证。对照检查结果和原报错，验证范围限受保护系统文件。"],
        "rollback": ["此参数只验证完整性，不修复文件，无需还原文件。"],
        "notes": ["系统可能生成检查日志，具体修复需另行确认。"],
    }


def _engine_ini_action(snapshot: dict[str, Any]) -> dict[str, Any] | None:
    cfg = _d(snapshot.get("game_config"))
    engine = _d(cfg.get("user_engine_ini"))
    if not engine.get("exists") or not engine.get("overridden_keys"):
        return None
    keys = "、".join(str(k) for k in engine.get("overridden_keys") or [])
    return {
        "id": "engine_ini_backup",
        "kind": "gui",
        "title": "核对 Engine.ini 覆盖项和对应的游戏内设置",
        "why": f"Engine.ini 中有自定义设置（{keys}），需核对设置生效时间是否与闪退吻合。",
        "risk": "low",
        "requires_admin": False,
        "restart_required": False,
        "gui": {
            "steps": [
                "保留文件原样，先记录当前设置及用户最近调整过的项目。",
                "如游戏界面提供对应选项，用户可仅将一项恢复默认并对照。若没有对应选项，跳过试验。",
            ],
            "app_hint": "游戏内设置",
        },
        "verify": ["确认设置实际生效后复测相同场景。若未生效，本次无法判断该项影响。"],
        "rollback": ["在游戏界面恢复原先记录的设置值。"],
    }


def _quality_tier_action(snapshot: dict, flags: dict, answers: dict) -> dict:
    budget = _d(snapshot.get("quality_budget"))
    label = budget.get("official_tier_label") or budget.get("recommended_tier_label")
    notes = [f"显卡对应的配置档位为{label or '未获取'}。这次调整只影响游戏画面。"]
    if flags["rt_signature"] and answers.get("rt_toggle") != "still":
        why = "游戏日志记录到光追错误。请核对该记录是否与本次闪退时间一致。"
        notes.append("游戏内 设置 → 图像，记录当前光追开关。若已开启，只暂时关闭光追。若已关闭，先核对新的报错。")
        verify = "在同一场景复测，查看是否还会出现光追错误或闪退。"
    else:
        why = (f"显存用量 {budget['peak_used_mb']:g} MB，当时的预算为 {budget['budget_mb']:g} MB，"
               f"超出约 {(budget['over_budget_ratio'] - 1) * 100:.1f}%。")
        notes.append("打开「设置 → 图像」，记下原值。只把贴图质量调低一档，已是最低档时跳过。")
        verify = "复测同一场景，比较新记录中的实际显存占用、预算和闪退情况。无新读数时保留未知。"
    return {
        "id": "quality_tier_adjust", "kind": "manual",
        "title": "关闭光线追踪后再试一次" if flags["rt_signature"] and answers.get("rt_toggle") != "still" else "将贴图质量调低一档", "why": why,
        "risk": "low", "requires_admin": False, "restart_required": False,
        "manual_reason": "请在游戏里记下当前设置，再手动调整画质。",
        "verify": [verify], "rollback": ["在游戏内 设置 → 图像 将这一项恢复为原值。"],
        "notes": notes,
    }


def _overlay_action(snapshot: dict[str, Any]) -> dict[str, Any] | None:
    usage = _d(snapshot.get("gpu_usage"))
    consumers = [_d(i) for i in _l(usage.get("background_consumers"))] if usage.get("contention_detected") else []
    overlays = [_d(i) for i in _l(_d(snapshot.get("processes")).get("items")) if _d(i).get("feature") != "network"]
    if not consumers and not overlays:
        return None
    names = "、".join(str(i.get("process")) for i in consumers if i.get("process"))
    if not names:
        names = "、".join(
            str(i.get("process_name") or i.get("name") or i.get("category") or "")
            for i in overlays[:3]
        ).strip("、")
    detail = (f"单次采样观察到后台 GPU 使用（{names}）。" if consumers
              else f"观察到叠加层相关程序或窗口（{names}），无法据此确认是否干扰游戏。")
    return {
        "id": "background_apps_close",
        "kind": "gui",
        "title": "检查后台程序和游戏悬浮窗",
        "why": detail + "先确认当时是否在使用相关功能，无需卸载软件。",
        "risk": "low",
        "requires_admin": False,
        "restart_required": False,
        "gui": {
            "steps": [
                "按 Ctrl+Shift+Esc 打开任务管理器，确认当时使用的程序。",
                "保存工作后，由用户选择一个已确认的非必要应用正常退出。跳过系统进程和无法识别的进程。",
                "退出后由用户重新启动游戏做同场景对照",
            ],
            "app_hint": "任务管理器",
        },
        "verify": ["在相同场景复测并核对新记录。确认目标应用已退出，观察闪退是否复发。"],
        "rollback": ["需要时由用户重新打开这些程序即可"],
        "notes": ["只有你能决定哪些程序可以安全退出。"],
    }


def build_actions(snapshot: dict[str, Any], triage: dict[str, Any] | None = None) -> dict[str, Any]:
    """Recheck primary evidence even for externally supplied plans or --no-triage."""
    snap, plan = _d(snapshot), _d(triage)
    answers = _d(plan.get("answers"))
    skipped = {str(_d(p).get("probe")) for p in _l(plan.get("skipped_probes"))}
    flags = build_evidence_flags(snap, skipped)
    selected = eligible_actions(snap, flags, answers, triage_enabled=triage is not None)
    scope = _d(_d(snap.get("analysis")).get("scope"))
    if scope.get("system_stop") or scope.get("fatal_hardware_error") or scope.get("performance") or scope.get("network"):
        return build_action_set([], generated_for=str(plan.get("branch") or "unknown"))
    if scope.get("retest_adjusted"):
        repair = _d(snap.get("repair_plan"))
        allowed = {item["id"] for item in repair.get("manual", []) + repair.get("agent", [])}
        selected = [key for key in selected if key in allowed]
    if "graphics_trial" in scope or _d(snap.get("analysis")).get("status") in ("insufficient", "observed", "historical"):
        trial = scope.get("graphics_trial")
        if not trial:
            selected = [item for item in selected if item != "quality_tier_adjust"]
        else:
            flags["rt_signature"] = trial == "ray_tracing"
            snap = dict(snap, quality_budget={**_d(snap.get("quality_budget")), **_d(scope.get("quality_budget"))})
    builders = {
        "quality_tier_adjust": lambda: _quality_tier_action(snap, flags, answers),
        "background_apps_close": lambda: _overlay_action(snap),
        "engine_ini_backup": lambda: _engine_ini_action(snap),
        "resource_manage": _resource_manage_action,
        "launcher_repair": lambda: _launcher_repair_action(snap),
        "gpu_preference_high_performance": _gpu_preference_action,
        "cache_clean": lambda: _cache_clean_action(snap),
        "runtime_install": lambda: _runtime_action(snap),
        "sfc_scan": lambda: _sfc_action(snap),
        "driver_install": lambda: _driver_action(snap),
        "pagefile_enable": _pagefile_action,
        "tdr_restore_default": lambda: _tdr_action(snap),
    }
    items = [item for key in selected if (item := builders[key]())]
    result = build_action_set(items, generated_for=str(plan.get("branch") or "unknown"))
    if not items:
        result["note"] = "本次只读证据未指向特定修复项，不强行加入默认操作。先核对发生阶段、时间与报错。"
    return result
