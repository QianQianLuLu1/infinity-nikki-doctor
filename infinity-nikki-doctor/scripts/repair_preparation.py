"""Language-neutral preparation hints sealed into the original approval scope."""
from __future__ import annotations


# Difficulty describes what the player needs to do, independently of system risk.
_PRESETS = {
    "power_plan": ("trial", "easy", "none"),
    "gpu_preference": ("brief", "easy", "game"),
    "graphics_reset": ("brief", "moderate", "game"),
    "pagefile_auto": ("brief", "advanced", "required"),
    "dism_repair": ("scan", "advanced", "possible"),
    "sfc_repair": ("scan", "advanced", "possible"),
    "verify_client": ("verify", "easy", "game"),
    "vc_setup": ("download", "moderate", "possible"),
    "gpu_setup": ("download", "advanced", "possible"),
    "quit_app": ("brief", "easy", "none"),
    "cache_clean": ("cache", "moderate", "none"),
    "cache_restore": ("cache", "moderate", "none"),
}

_DURATION = {
    "brief": ("通常较短", "Usually brief"),
    "trial": ("试用 {minutes} 分钟", "{minutes} min trial"),
    "scan": ("系统扫描可能较久", "System scan may take a while"),
    "download": ("取决于下载和安装速度", "Depends on download and setup speed"),
    "verify": ("取决于文件量和下载速度", "Depends on file size and download speed"),
    "cache": ("取决于文件量和磁盘速度", "Depends on file size and disk speed"),
}
_DIFFICULTY = {"easy": ("简单", "Easy"), "moderate": ("一般", "Moderate"), "advanced": ("进阶", "Advanced")}
_RESTART = {
    "none": ("无需重启电脑", "No PC restart"),
    "game": ("先退出游戏和启动器，操作后重开游戏", "Close the game and launcher first, then reopen the game"),
    "possible": ("可能需要重启电脑", "PC restart may be needed"),
    "required": ("重启电脑后核验", "Verify after restarting the PC"),
}


def action_preparation(action, *, undo=False, minutes=None, allow_write=True):
    """Build only categorical fields and the checked trial length. Never retain targets."""
    duration, difficulty, restart = _PRESETS[action]
    if action == "power_plan" and undo:
        duration = "brief"
    if duration == "cache" and not allow_write:
        difficulty = "easy"
    hints = dict(duration=duration, difficulty=difficulty, restart=restart)
    if duration == "trial":
        if type(minutes) is not int or not 1 <= minutes <= 60:
            raise ValueError("Expected the reviewed power plan trial duration")
        hints["minutes"] = minutes
    return hints


def preparation_text(item, lang):
    """Render an active preview in the requested language. Final outcomes take priority."""
    hints = item.get("preparation")
    if not isinstance(hints, dict) or item.get("status", "pending") not in (
            "pending", "approved", "running", "waiting_confirmation"):
        return ""
    action = item.get("id")
    write = item.get("allow_write") is True
    try:
        expected = action_preparation(action, undo=item.get("undo"), minutes=hints.get("minutes"), allow_write=write)
    except (KeyError, TypeError, ValueError):
        return ""
    if hints != expected:
        return ""
    en = lang == "en"
    duration = _DURATION[hints["duration"]][en].format(minutes=hints.get("minutes"))
    difficulty = _DIFFICULTY[hints["difficulty"]][en]
    restart = _RESTART[hints["restart"]][en]
    if action == "verify_client":
        restart = ("Close the game, then reopen it after verification" if en else "先退出游戏，校验完成后重开游戏")
    if hints["duration"] == "cache":
        if not write:
            restart = ("Preview only. No need to close the game or launcher" if en else "只读预览，无需退出游戏和启动器")
        elif item.get("status") == "waiting_confirmation" or item.get("operation") in ("cache_apply", "cache_restore"):
            restart = ("Keep the game and launcher closed during changes" if en else "写入期间保持游戏和启动器关闭")
        else:
            restart = ("Preview while playing. Changes require a preview with the game and launcher closed" if en
                       else "预览无需退出，写入前须退出游戏和启动器，以退出后的清单为准")
        restart += " · " + _RESTART["none"][en]
    return (f"Estimated time　{duration} · Difficulty　{difficulty} · {restart}" if en
            else f"预计耗时　{duration} · 难度　{difficulty} · {restart}")
