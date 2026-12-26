"""Restart gate (M4/T16).

With candidate actions alone the payload is a conditional preview. Only a separately
reported installer exit code can mark an actual restart event.

`pending_reboot_payload` is a plain dict an executing Agent or user may optionally record as
`pending_reboot.json` — the skill itself performs no writes.
"""

from __future__ import annotations

from typing import Any, Iterable

PENDING_REBOOT_FILENAME = "pending_reboot.json"
REBOOT_EXIT_CODES = (3010, 1641)

GATE_MESSAGE = "部分候选参考操作若被采用，可能需要重启后才会生效；是否重启与重启时机完全由用户决定，本 Skill 与脚本绝不自动重启。"


def restart_reason(action: dict[str, Any]) -> str:
    action_id = str(action.get("id") or "")
    known = {
        "runtime_install": "安装运行库",
        "driver_install": "更换显卡驱动",
        "tdr_restore_default": "恢复显卡超时检测策略",
        "pagefile_enable": "变更页面文件配置",
        "windows_update": "安装系统更新",
    }
    return f"若{known.get(action_id, '采用此候选操作')}，可能需要按系统提示重启"


def build_restart_gate(actions: Iterable[dict[str, Any]], exit_code: int | None = None) -> dict[str, Any]:
    """Decide whether the run ends with a pending restart, and describe it."""
    items = [a for a in actions if isinstance(a, dict)]
    needing = [a for a in items if a.get("restart_required")]
    code_pending = exit_code in REBOOT_EXIT_CODES
    required = bool(needing) or code_pending
    payload = None
    message = GATE_MESSAGE if required else ""
    if required:
        ids = [str(a.get("id")) for a in needing]
        reason = "。".join(restart_reason(a) for a in needing)
        if exit_code == 3010:
            reason = "安装器返回 3010，需重启后完成安装。"
            message = reason + "请先保存工作，由用户决定重启时机。"
        elif exit_code == 1641:
            reason = "安装器返回 1641，安装器已发起重启。"
            message = reason + "请确认系统当前状态，勿重复发起重启。"
        payload = {
            "file": PENDING_REBOOT_FILENAME,
            "pending": code_pending,
            "reason": reason,
            "action_ids": ids,
            "installer_exit_code": exit_code if code_pending else None,
            "auto_restart": False,
            "user_decision_required": True,
            "safe_to_keep_working": exit_code != 1641,
        }
    return {
        "restart_required": required,
        "auto_restart_allowed": False,
        "gate_message": message,
        "action_ids": [str(a.get("id")) for a in needing],
        "exit_code_hint": exit_code if code_pending else None,
        "pending_reboot_payload": payload,
    }
