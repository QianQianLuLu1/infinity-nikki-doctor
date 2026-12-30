"""Private Windows repair adapter. Imported only for explicit, standalone repair previews.

Receipts are local recovery data, never executable instructions or proof of consent.
The diagnostic command and all report renderers are independent of this adapter.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time

from scripts.actions_approval import ApprovalError, LOCAL_REPAIRS
from scripts.clean_safety import check_game_not_running
from scripts.collect_game_config import MAX_INI_BYTES, GAME_USER_SETTINGS_KEYS, decode_ini_bytes, parse_ini_text
from scripts.collect_win_cim import collect_raw_cim, get_powershell_path
from scripts.repair_actions import require, REVERSIBLE
from scripts.validate import ValidationError, is_protected_path, is_reparse_or_link, is_within, local_path

BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"
PERFORMANCE = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
SAVER = "a1841308-3541-4fab-bc81-f71556f20b4a"
_CONFIG = ("x6game", "saved", "config", "windows", "gameusersettings.ini")
_GPU_PREF = re.compile(r"(?i)(?:^|;)\s*GpuPreference\s*=\s*([012])\s*(?=;|$)")


def _invoke(action, target, *, commit=None):
    """Only one fixed companion script. Never terminate a running system repair on timeout."""
    require((action in LOCAL_REPAIRS - {"graphics_reset"} or (action == "installer_check" and commit is None))
            and os.name == "nt", "Windows required")
    exe = get_powershell_path()
    require(Path(exe).is_absolute(), "Windows PowerShell is unavailable")
    helper = Path(__file__).with_name("repair_windows.ps1")
    require(not is_reparse_or_link(helper), "Invalid Windows helper")
    data = {"action": action, "target": target}
    if commit is not None:
        data.update(approval="one-live-repair", before=commit["before"], after=commit["after"], undo=commit["undo"])
    try:
        proc = subprocess.run([exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(helper),
                               "-Mode", "Commit" if commit is not None else "Inspect"],
                              input=json.dumps(data, ensure_ascii=True).encode("ascii"), capture_output=True,
                              timeout=30 if commit is None else None, cwd=str(Path(exe).parent))
        require(proc.returncode == 0 and len(proc.stdout) <= 16384, "Windows check or operation incomplete")
        result = json.loads(proc.stdout.decode("utf-8-sig"))
        require(isinstance(result, dict) and "error" not in result, "Unable to verify the Windows result")
        return result
    except (OSError, subprocess.SubprocessError, UnicodeError, json.JSONDecodeError):
        raise ApprovalError("Windows result unavailable. Recheck the current state before retrying.") from None


def _plain(path, *, missing=False, directory=False):
    """Reject remote/device paths, link parents, alternate streams and hard-linked files."""
    path = local_path(str(path))
    require(path.is_absolute() and not is_protected_path(path)[0] and all(
        p not in (".", "..") and ":" not in p and p == p.rstrip(" .") and not any(ord(c) < 32 for c in p)
        for p in path.parts[1:]), "Expected a local, ordinary path")
    require(not any(p.casefold() in ("paperbin", "system volume information", "$recycle.bin")
                    for p in path.parts) and not any(is_within(path, Path(root))
                    for root in (os.environ.get("SystemRoot"), os.environ.get("windir")) if root),
            "Select a user-owned target outside protected directories")
    for parent in reversed(path.parents):
        require(not is_reparse_or_link(parent) and parent.is_dir(), "Unsafe parent directory")
    try:
        info = path.lstat()
    except FileNotFoundError:
        require(missing, "Target is missing")
        return None
    require(not is_reparse_or_link(path) and (stat.S_ISDIR(info.st_mode) if directory
            else stat.S_ISREG(info.st_mode) and info.st_nlink == 1), "Unexpected link or object")
    return info


def _receipt_path(key, create=False):
    require(isinstance(key, str) and re.fullmatch("[0-9a-f]{32}", key), "Invalid recovery ID")
    folder = Path(os.environ.get("LOCALAPPDATA") or "")
    require(folder.is_absolute() and folder != folder.parent, "No private recovery directory available")
    _plain(folder, directory=True)
    for name in ("NikkiDoctor", "Recovery"):
        folder = folder / name
        if _plain(folder, missing=create, directory=True) is None:
            folder.mkdir()
            _plain(folder, directory=True)
    return folder / (key + ".json")


def _load(key, action, target):
    path = _receipt_path(key)
    require(_plain(path).st_size <= 16384, "Oversized recovery record")
    item = json.loads(path.read_text("utf-8"))
    require(isinstance(item, dict) and item.get("schema") == "nikki.recovery.v1" and item.get("key") == key
            and item.get("action") == action and item.get("target") == target and "before" in item
            and "after" in item and item.get("undo") is False, "Recovery record or target mismatch")
    return item


def _save(key, change):
    path = _receipt_path(key, create=True)
    require(_plain(path, missing=True) is None, "A recovery record already exists")
    item = dict(change, key=key, schema="nikki.recovery.v1")
    with path.open(mode="x", encoding="utf-8") as stream:
        json.dump(item, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    require(_load(key, change["action"], change["target"]) == item, "Recovery record verification failed")


def _closed():
    state = collect_raw_cim(timeout=10.0, processes_only=True)
    procs = check_game_not_running(state.get("blocks") if state.get("ok") else None)
    require(procs["checked"] and procs["scanned_process_count"] and not procs["is_running"],
            "Close the game and launcher, then recheck running applications")


def _sidecar(path, key):
    require(re.fullmatch("[0-9a-f]{32}", key), "Invalid backup ID")
    return path.with_name("GameUserSettings.ini.nikki-" + key + ".bak")


def _settings(path, *, missing=False, plain=True):
    info = _plain(path, missing=missing)
    if info is None:
        return None
    require(0 < info.st_size <= MAX_INI_BYTES and not (getattr(info, "st_file_attributes", 0) & 1),
            "Keep an empty, oversized or read-only configuration intact")
    data = path.read_bytes()
    require(len(data) == info.st_size, "Configuration changed")
    text = decode_ini_bytes(data)[0].lstrip("\ufeff \t\r\n")
    require(not text.startswith("_XYP_"), "Keep private game settings intact")
    if plain:
        require("\0" not in text and "\ufffd" not in text and parse_ini_text(text, GAME_USER_SETTINGS_KEYS),
                "Use the in-game menu for private or unknown configuration formats")
    return hashlib.sha256(data).hexdigest()


def _gpu_value(original):
    require(original is None or (isinstance(original, str) and len(original) <= 2000
            and not re.search(r"[\x00-\x1f]", original)), "Unknown app preference format")
    value = original or ""
    matches = list(_GPU_PREF.finditer(value))
    require(len(matches) <= 1 and value.lower().count("gpupreference") == len(matches), "Ambiguous GPU preference")
    if not matches:
        return value + ("" if not value or value.endswith(";") else ";") + "GpuPreference=2;"
    match = matches[0]
    require(match[1] != "2", "High performance is already selected")
    return value[:match.start(1)] + "2" + value[match.end(1):]


def inspect(action, *, target=None, recovery=None, minutes=10):
    require(action in LOCAL_REPAIRS and (recovery is None or action in REVERSIBLE), "Unsupported operation")
    undo = recovery is not None
    if action in ("graphics_reset", "gpu_preference"):
        require(isinstance(target, (str, Path)) and target, "Select the exact local target")
        path = local_path(str(target))
        target = str(path)
        parts = tuple(x.casefold() for x in path.parts)
        if action == "graphics_reset":
            require(parts[-5:] == _CONFIG, "Select GameUserSettings.ini in X6Game/Saved/Config/Windows")
        else:
            require(parts[-4:-1] == ("x6game", "binaries", "win64")
                    and re.fullmatch(r"(x6game|infinitynikki)(-win64-shipping)?\.exe", parts[-1]),
                    "Select the actual game executable")
            _plain(path)
        _closed()
    else:
        require(target is None, "Unexpected local target")
    record = _load(recovery, action, target) if undo else None
    before = after = None
    guard = {}
    if action == "graphics_reset":
        before = _settings(path, missing=undo, plain=not undo)
        if undo:
            after = _settings(_sidecar(path, recovery))
            require(record["before"] == after and record["after"] is None and before != after,
                    "Original settings are already present or the backup changed")
    else:
        snapshot = _invoke(action, target)
        if action == "power_plan":
            before = snapshot["active"]
            after = record["before"] if undo else (BALANCED if before == SAVER else PERFORMANCE)
            require(undo or snapshot["ac"] is True, "Connect AC power first")
            require(before in snapshot["plans"] and after in snapshot["plans"] and before != after,
                    "No suitable alternative power plan exists")
            if undo:
                require(before == record["after"] and before in (BALANCED, PERFORMANCE),
                        "Power plan changed independently")
            else:
                require(type(minutes) is int and 1 <= minutes <= 60, "Select 1–60 minutes")
                guard["minutes"] = minutes
        elif action == "gpu_preference":
            before = snapshot["value"]
            after = record["before"] if undo else _gpu_value(before)
            guard["identity"] = list(_file_identity(path))
            if undo:
                require(before == record["after"] == _gpu_value(after)
                        and guard["identity"] == record.get("guard", {}).get("identity"),
                        "The game executable or its preference changed")
        elif action == "pagefile_auto":
            before, after = snapshot["paging"], not undo
            require(before["auto"] is undo and isinstance(before["entries"], list), "Paging policy already set")
            if undo:
                require(record["after"] is True and record["before"]["auto"] is False
                        and before["entries"] == record["before"]["entries"],
                        "Paging entries changed. Inspect the saved per-drive sizes before manual recovery.")
        if action in ("dism_repair", "sfc_repair", "pagefile_auto"):
            guard["admin"] = snapshot["admin"] is True
    return dict(action=action, target=target, before=before, after=after, undo=undo, recovery=recovery, guard=guard)


def installer_info(file, publisher):
    """Check the signature of a single selected local installer without running it."""
    require(publisher in ("microsoft", "nvidia", "amd", "intel"), "Unknown publisher")
    path = local_path(str(file))
    require(path.suffix.lower() == ".exe" and _plain(path).st_size > 0, "Select an ordinary installer")
    previous = _file_identity(path)
    result = _invoke("installer_check", {"path": str(path), "publisher": publisher})
    require(result.get("publisher") == publisher and result.get("valid") is True
            and re.fullmatch(r"[a-fA-F0-9]{64}", str(result.get("sha256", "")))
            and _file_identity(path) == previous, "Verify the package origin and publisher")
    return {"publisher": publisher, "sha256": result["sha256"], "valid": True}


def _file_identity(path):
    info = _plain(path)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _rename_settings(path, backup, expected):
    # On Windows Path.rename fails if the destination exists. Never use replace().
    require(os.name == "nt" and _plain(backup, missing=True) is None and
            _settings(path, plain=False) == expected, "Source changed or destination occupied")
    path.rename(backup)
    require(_settings(backup, plain=False) == expected, "Verify the renamed copy before continuing")


def _config_commit(change, key):
    path = Path(change["target"])
    _closed()
    saved = _sidecar(path, key)
    if change["before"] is not None:
        _rename_settings(path, saved, change["before"])
    if change["undo"]:
        try:
            _rename_settings(_sidecar(path, change["recovery"]), path, change["after"])
        except (ApprovalError, OSError):
            if change["before"] is not None and _plain(path, missing=True) is None:
                _rename_settings(saved, path, change["before"])
            raise
        return "restored"
    return "verified"


def commit(change, key, stage):
    """Re-read target, write an exclusive recovery record, apply once and check the result."""
    action, target, undo = change["action"], change["target"], change["undo"]
    try:
        stage("rechecking")
        fresh = inspect(action, target=target, recovery=change["recovery"], minutes=change["guard"].get("minutes", 10))
        require(fresh == change, "Original state changed. Preview again.")
        require(change["guard"].get("admin", True), "Administrator access required")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ValidationError):
        return "blocked"
    if action in REVERSIBLE and not undo:
        _save(key, change)
        stage("recorded")
    stage("restoring" if undo else "applying")
    if action == "graphics_reset":
        return _config_commit(change, key)
    if action == "power_plan" and not undo:
        # The original approval covers the timer and restoration. No background service.
        try:
            result = _invoke(action, target, commit=change)
            require(result.get("state") == "verified", "Power change could not be confirmed")
            stage("trial")
            time.sleep(60 * change["guard"]["minutes"])
        finally:
            stage("restoring")
            current = _invoke(action, target)["active"]
            if current == change["after"]:
                revert = inspect(action, recovery=key)
                require(_invoke(action, target, commit=revert).get("state") == "verified", "Check recovery")
            else:
                require(current == change["before"], "Another plan is active. Kept the newer selection.")
        return "restored"
    result = _invoke(action, target, commit=change)
    state = result.get("state")
    require(state in ("verified", "reboot_pending", "failed", "unverified"), "Unknown Windows operation result")
    return "restored" if undo and state == "verified" else state
