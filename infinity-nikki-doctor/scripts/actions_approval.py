"""Host-side consent transitions. Pure data in, pure data out, no command runner.

The host must keep only the latest return value in the current conversation,
pin the ID at presentation, and pass a *new direct user message* as reply.
Checksums detect changes to that presented scope. They do not authenticate a
speaker, prove consent or make an imported report a trusted session.
"""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy

from scripts.clean_safety import CLEAN_WHITELIST


class ApprovalError(ValueError):
    """Do not dispatch an operation when a transition is rejected."""


_OPERATIONS = {
    "cache_verify": "cache_verify",
    "network_check": "network_check",
    "monitor_check": "monitor_check",
    "deep_check": "deep_check", "diagnostics_compare": "diagnostics_compare",
    "sfc_scan": "sfc_verify", "cache_clean": "cache_preview", "cache_restore": "restore_preview",
}
_WRITES = {"cache_clean": "cache_apply", "cache_restore": "cache_restore"}
LOCAL_REPAIRS = frozenset(("power_plan", "gpu_preference", "graphics_reset", "pagefile_auto",
                           "dism_repair", "sfc_repair"))
ASSISTED_REPAIRS = frozenset(("verify_client", "vc_setup", "gpu_setup", "quit_app"))
REPAIRS = LOCAL_REPAIRS | ASSISTED_REPAIRS
_OPERATIONS.update({key: key for key in REPAIRS})
_DYNAMIC = {"status", "result", "operation", "confirmation_prompt", "preview_id", "files_changed",
            "repair_state"}
_NEXT = object()
PLAN_SCHEMA = "repair_plan.v3"


def approval_text(lang, code=None):
    """One vocabulary for the host, Markdown, HTML and clipboard."""
    if code:
        return ("Run " if lang == "en" else "执行 ") + code
    return "Run all AI actions" if lang == "en" else "执行全部 A 项"


def _require(condition, message):
    if not condition:
        raise ApprovalError(message)


def _digest(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:20]


def _plan_id(plan):
    fixed = [{k: v for k, v in row.items() if k not in _DYNAMIC} for row in plan["agent"]]
    return _digest([plan["schema_version"], plan["purpose"], plan["context_id"], plan["lang"],
                    plan["approval_prompt"], plan["approval_example"], fixed, plan["manual"]])


def _state_id(plan):
    progress = [{k: v for k, v in row.items() if k in _DYNAMIC} for row in plan["agent"]]
    return _digest([plan["plan_id"], plan["status"], progress])


def _seal(plan):
    plan["state_id"] = _state_id(plan)
    return plan


def new_plan(agent, manual, lang, context, *, purpose="diagnosis"):
    """Create a fresh, unapproved list, retaining no runtime state from old reports."""
    def number(items, prefix):
        return [dict(row, code=f"{prefix}{i}", status="pending", result="")
                for i, row in enumerate(items, 1)]

    prompt = approval_text(lang, "A1" if len(agent) == 1 else None)
    plan = {
        "schema_version": PLAN_SCHEMA, "purpose": purpose, "lang": lang, "context_id": _digest(context),
        "agent": number(agent, "A"), "manual": number(manual, "U"),
        "status": "pending" if agent else "unavailable",
        "approval_prompt": prompt if agent else "",
        "approval_example": approval_text(lang, "A1") if len(agent) > 1 else "",
    }
    plan["plan_id"] = _plan_id(plan)
    return _seal(plan)


def _copy(plan, current_plan_id, *states):
    _require(plan.get("schema_version") == PLAN_SCHEMA, "Old report. Present a new plan first.")
    _require(plan.get("status") in states, "This plan is not at the requested stage")
    _require(current_plan_id and plan.get("plan_id") == current_plan_id == _plan_id(plan),
             "Stale or changed plan. Present the current list again.")
    _require(plan.get("state_id") == _state_id(plan), "Progress changed outside the approval sequence")
    return deepcopy(plan)


def finished_snapshot(plan, *, presented):
    """Check the final progress and the original scope before publishing results."""
    _copy(presented, presented.get("plan_id"), "pending")
    return _copy(plan, presented["plan_id"], "completed", "stopped")


def approve_plan(plan, reply, *, current_plan_id):
    """Accept the whole displayed A-list or an explicit subset, never a substring."""
    out = _copy(plan, current_plan_id, "pending")
    rows = out["agent"]
    allowed = {row["code"] for row in rows}
    _require(rows and all(row["status"] == "pending" and row["id"] in _OPERATIONS for row in rows),
             "No fresh executable list")
    if any(row["id"] in REPAIRS for row in rows):
        _require(len(rows) == 1 and out["purpose"] == "windows_repair" and rows[0].get("individual") is True
                 and re.fullmatch("[a-f0-9]{20}", str(rows[0].get("binding", ""))),
                 "A repair requires its own live preview")
    message = reply.strip() if isinstance(reply, str) else ""
    if message == approval_text(out["lang"]):
        choices = list(allowed)
    else:
        verb = "Run" if out["lang"] == "en" else "执行"
        match = re.fullmatch(verb + r"[ \t]+(A[1-9][0-9]*(?:[ \t]*[,，、][ \t]*A[1-9][0-9]*)*)", message)
        _require(match, "Expected the standalone approval message")
        choices = re.split(r"[ \t]*[,，、][ \t]*", match[1])
    _require(len(set(choices)) == len(choices) and set(choices) <= allowed,
             "Unknown, manual or duplicate action. Nothing approved.")
    if any(row["code"] in choices and row.get("individual") for row in rows):
        _require(len(choices) == 1 and message == approval_text(out["lang"], choices[0]),
                 "Use the individual action number to approve this check")
    for row in rows:
        row["status"] = "approved" if row["code"] in choices else "skipped"
    out["status"] = "active"
    return _seal(out)


def _current(plan, status, code=_NEXT):
    row = next((r for r in plan["agent"] if r["status"] in ("running", "waiting_confirmation", "approved")), None)
    _require(row and row["status"] == status and (code is _NEXT or row["code"] == code),
             "Out of order, unapproved or already handled")
    return row


def start_next(plan, *, current_plan_id, retest_ready=False):
    """Reserve one previously approved item. Only the running row names an operation."""
    out = _copy(plan, current_plan_id, "active")
    row = _current(out, "approved")
    _require(not row.get("requires_retest") or retest_ready is True, "Wait for the player's retest first")
    row.update(status="running", operation=_OPERATIONS[row["id"]])
    return _seal(out)


def active_network(plan, *, presented, current_plan_id):
    _copy(presented, current_plan_id, "pending")
    running = _copy(plan, current_plan_id, "active")
    row = _current(running, "running")
    _require(len(running["agent"]) == 1 and row["id"] == row["operation"] == "network_check"
             and row.get("individual") is True and row.get("region") in ("cn", "global"),
             "Present the region and request separate approval first")
    return row


def active_monitor(plan, *, presented, current_plan_id):
    """A standalone observation cannot be mixed with pending fixes or a different duration."""
    _copy(presented, current_plan_id, "pending")
    running = _copy(plan, current_plan_id, "active")
    row = _current(running, "running")
    _require(len(running["agent"]) == 1 and row["id"] == row["operation"] == "monitor_check"
             and row.get("seconds") == 120, "Present the timed monitoring action first")
    if "sensor_source" in row:
        _require(row.get("individual") is True and row["sensor_source"] in ("lhm", "ohm"), "Unapproved sensor source")
    return row


def _safe_text(text):
    _require(isinstance(text, str) and text.strip(), "Supply a redacted summary of the actual outcome")
    text = re.sub(r"(?i)(?:CLEAN|RESTORE)-[a-z0-9_-]+", "<TOKEN>", text)
    text = re.sub(r"(?:[a-zA-Z]:[\\/]|\\\\|https?://)[^\n，。]+", "<REDACTED>", text)
    return " ".join(text.split())


def _finish(out, row, status, result):
    for key in ("confirmation_prompt", "preview_id", "operation"):
        row.pop(key, None)
    row.update(status=status, result=_safe_text(result))
    waiting = [r for r in out["agent"] if r["status"] == "approved"]
    if status != "succeeded":
        out["status"] = "stopped"
        for other in waiting:
            other["status"] = "blocked" if status != "cancelled" else "cancelled"
    elif not waiting:
        out["status"] = "completed"
    return _seal(out)


def record_result(plan, code, status, result, *, current_plan_id):
    """Record what the host observed. A successful check is not a successful repair."""
    out = _copy(plan, current_plan_id, "active")
    if status == "blocked" and any(r["code"] == code and r["status"] == "approved" for r in out["agent"]):
        return _finish(out, _current(out, "approved", code), status, result)
    row = _current(out, "running", code)
    _require(status in ("succeeded", "failed", "blocked", "cancelled"), "Invalid outcome")
    _require(status != "succeeded" or row["id"] not in (*_WRITES, "cache_verify", *REPAIRS),
             "Use the dedicated result handler")
    return _finish(out, row, status, result)


def record_repair_result(plan, *, current_plan_id, state, result):
    """Only an observed outcome is allowed here. Reboot and retest are separate events."""
    out = _copy(plan, current_plan_id, "active")
    row = _current(out, "running")
    _require(out["purpose"] == "windows_repair" and len(out["agent"]) == 1
             and row["id"] in REPAIRS and row.get("operation") == row["id"] and row.get("individual") is True,
             "No approved individual repair")
    statuses = {"verified": "succeeded", "restored": "succeeded", "reboot_pending": "succeeded",
                "unverified": "blocked", "failed": "failed", "cancelled": "cancelled", "blocked": "blocked"}
    _require(state in statuses, "Unknown repair outcome")
    row["repair_state"] = state
    return _finish(out, row, statuses[state], result)


def stop_plan(plan, *, current_plan_id):
    """Cancel all remaining operations. Never convert cancellation into success."""
    out = _copy(plan, current_plan_id, "pending", "active")
    for row in out["agent"]:
        if row["status"] in ("pending", "approved", "running", "waiting_confirmation"):
            for key in ("confirmation_prompt", "preview_id", "operation"):
                row.pop(key, None)
            row["status"] = "cancelled"
    out["status"] = "stopped"
    return _seal(out)


def _preview_summary(row, preview, en):
    restore = row["id"] == "cache_restore"
    _require(isinstance(preview, dict) and preview.get("action") == ("rollback" if restore else "plan")
             and preview.get("exit_code") == 0 and preview.get("dry_run") is True
             and preview.get("write_performed") is False, "A successful M1 preview is required")
    token = preview.get("restore_token" if restore else "confirm_token")
    _require(isinstance(token, str) and re.fullmatch(("RESTORE-" if restore else "CLEAN-") + "[0-9A-F]{16}", token),
             "Missing M1 preview token")
    targets = preview.get("per_target" if restore else "targets")
    _require(isinstance(targets, list) and targets and all(isinstance(t, dict) for t in targets),
             "Missing cache preview targets")
    paths = [t.get("target_rel_posix") for t in targets]
    _require(all(isinstance(path, str) and path in CLEAN_WHITELIST for path in paths)
             and len(set(paths)) == len(paths), "Unexpected preview targets")
    check = preview.get("game_process_check") or {}
    ready = check.get("checked") is True and check.get("is_running") is False
    if restore:
        count, conflicts = preview.get("would_restore"), preview.get("conflict_count")
        _require(all(type(n) is int and n >= 0 for n in (count, conflicts)), "Invalid restore counts")
        ready = ready and preview.get("can_execute") is True and preview.get("unavailable_count") == 0
        summary = (f"Restore {count} missing files, keep {conflicts} conflicts." if en else
                   f"将补回 {count} 个缺失文件，保留 {conflicts} 个冲突项。")
    else:
        expected = {path for path, meta in CLEAN_WHITELIST.items()
                    if (meta[0] in row["targets"] if row.get("targets") else meta[1] in row["groups"])}
        _require(preview.get("groups") == row["groups"] and set(paths) == expected, "Changed cleanup scope")
        count, size, space = (preview.get(k) for k in ("total_files", "total_bytes", "required_backup_space_bytes"))
        _require(all(type(n) is int and n >= 0 for n in (count, size, space)), "Invalid cleanup totals")
        _require(all(type(t.get(k)) is int and t[k] >= 0 for t in targets for k in ("file_count", "total_bytes"))
                 and sum(t["file_count"] for t in targets) == count
                 and sum(t["total_bytes"] for t in targets) == size, "Inconsistent cleanup totals")
        ready = ready and preview.get("scan_degraded") is False and all(
            t.get("status") in ("ok", "not_found") for t in targets)
        summary = (f"{count} files, {size} bytes. Backup needs {space} bytes." if en else
                   f"共 {count} 个文件，{size} 字节，备份需 {space} 字节。")
    return ", ".join(paths) + " · " + summary, ready, count


def _preview_id(preview, local_target):
    # Bind the approved backup directory or manifest without publishing a local path.
    _require(isinstance(local_target, str) and local_target.strip(), "Specify the local backup or manifest path")
    return _digest([preview, local_target])


def record_preview(plan, code, preview, *, current_plan_id, local_target=None):
    """Publish only the safe M1 summary. The original preview stays with the host."""
    out = _copy(plan, current_plan_id, "active")
    row = _current(out, "running", code)
    _require(row["operation"] in ("cache_preview", "restore_preview"), "Not a preview operation")
    en = out["lang"] == "en"
    summary, ready, count = _preview_summary(row, preview, en)
    row.pop("operation")
    row["result"] = summary + (" Preview only. No files changed." if en else " 尚未更改文件。")
    if not row["allow_write"]:
        return _finish(out, row, "succeeded", row["result"])
    if not ready:
        return _finish(out, row, "blocked", row["result"] + (
            " Check game, launcher and scan status. Request a new preview." if en else
            " 请确认游戏和启动器已退出，检查扫描是否完整，再重新预览。"))
    if count == 0:
        empty = ("No files need to be restored." if en else "没有需要恢复的文件。") if row["id"] == "cache_restore" else (
            "No files to clear." if en else "没有需要清理的文件。")
        return _finish(out, row, "succeeded", empty + " " + row["result"])
    phrase = (("Confirm cache restore" if en else "确认恢复缓存") if row["id"] == "cache_restore" else
              ("Confirm cache cleanup" if en else "确认清理缓存"))
    row.update(status="waiting_confirmation", preview_id=_preview_id(preview, local_target),
               confirmation_prompt=f"{phrase} {code}")
    return _seal(out)


def confirm_preview(plan, reply, preview, *, current_plan_id, local_target=None):
    """Only an unchanged preview and a separate, exact user reply unlock the M1 write."""
    out = _copy(plan, current_plan_id, "active")
    row = _current(out, "waiting_confirmation")
    _require(row["allow_write"] and row["preview_id"] == _preview_id(preview, local_target),
             "Preview or destination changed. Request a fresh preview.")
    _require(isinstance(reply, str) and reply.strip() == row["confirmation_prompt"], "Separate consent is required")
    row.pop("confirmation_prompt")
    row.update(status="running", operation=_WRITES[row["id"]])
    return _seal(out)


def record_cache_result(plan, code, outcome, *, current_plan_id):
    """Map M1's observed exit status and counts to public outcome text, never raw paths."""
    out = _copy(plan, current_plan_id, "active")
    row = _current(out, "running", code)
    if row.get("operation") == "cache_verify":
        _require(isinstance(outcome, dict) and outcome.get("action") == "verify"
                 and outcome.get("dry_run") is True and outcome.get("write_performed") is False
                 and "restore_token" not in outcome and "confirm_token" not in outcome, "Expected read-only verification")
        counts = [outcome.get(key) for key in ("total_files", "would_restore", "already_ok", "conflict_count", "unavailable_count")]
        _require(all(type(n) is int and n >= 0 for n in counts) and counts[0] == sum(counts[1:]),
                 "Invalid verification counts")
        total, missing, same, conflicts, errors = counts
        expected = ("unavailable", 4) if errors else ("verified", 0)
        _require((outcome.get("status"), outcome.get("exit_code")) == expected, "Invalid verification result")
        summary = (f"Checked {total} files. Missing {missing}, matching {same}, conflicts {conflicts}, unavailable {errors}."
                   if out["lang"] == "en" else
                   f"共检查 {total} 项。目标缺失 {missing} 项，内容相同 {same} 项，冲突 {conflicts} 项，备份不可用 {errors} 项。")
        return _finish(out, row, "failed" if errors else "succeeded", summary)
    restore = row["operation"] == "cache_restore"
    _require(row["operation"] in _WRITES.values() and isinstance(outcome, dict)
             and outcome.get("action") == ("rollback" if restore else "apply")
             and outcome.get("dry_run") is not True, "Expected the actual approved M1 operation result")
    en = out["lang"] == "en"
    state = outcome.get("status")
    ok = outcome.get("exit_code") == 0
    if restore:
        count, conflicts, errors = (outcome.get(k) for k in ("restored_count", "conflict_count", "failed_count"))
        _require(all(type(n) is int and n >= 0 for n in (count, conflicts, errors)), "Invalid restore counts")
        ok = ok and state == "ok" and errors == 0
        summary = (f"Restored {count}, conflicts kept {conflicts}, failures {errors}." if en else
                   f"已恢复 {count} 个文件，保留 {conflicts} 个冲突项，{errors} 项失败。")
    elif state == "noop":
        summary = "Nothing to clear. No changes." if en else "没有待清理文件，未做改动。"
    elif state == "process_recheck_failed":
        ok = False
        summary = ("Backup verified. Game or launcher exit could not be confirmed. Nothing removed. Preview again after exit."
                   if en else "备份已校验。删除前无法确认游戏和启动器均已退出，未删除任何源文件。确认退出后重新预览。")
    elif state == "backup_failed":
        ok = False
        summary = "Backup failed. No deletion." if en else "备份失败，未删除源文件。"
    else:
        clean = outcome.get("clean_result") or {}
        count = clean.get("deleted_file_count")
        _require(type(count) is int and count >= 0, "Missing cleanup result")
        ok = ok and state == "ok" and (outcome.get("backup_summary") or {}).get("status") == "verified"
        if state in ("aborted_rolled_back", "aborted_rollback_incomplete"):
            complete = state == "aborted_rolled_back"
            summary = (("Aborted and rolled back." if complete else "Aborted. Rollback incomplete.") if en else
                       ("清理已中止并回滚。" if complete else "清理已中止，未能完整回滚。"))
        elif ok:
            summary = (f"Backup verified. Cleared {count} files." if en else
                       f"备份已校验，已清理 {count} 个文件。")
            size = clean.get("deleted_bytes")
            if type(size) is int and size >= 0:
                amount = f"{size / 1048576:.2f} MiB" if size >= 1048576 else f"{size} " + ("bytes" if en else "字节")
                summary += f" Removed files totaled {amount}." if en else f"清理的文件共 {amount}。"
            skipped = [clean.get(key, 0) for key in ("skipped_missing", "skipped_modified")]
            if all(type(n) is int and n >= 0 for n in skipped) and sum(skipped):
                summary += f" Skipped {sum(skipped)} files." if en else f"另跳过 {sum(skipped)} 个文件。"
            if count:
                summary += " Shader rebuilding can cause a brief stutter." if en else "首次重新编译着色器可能短暂卡顿。"
                if out.get("purpose") == "diagnosis":
                    summary += " Retest in the same scene after rebuilding." if en else "编译完成后回到同一场景，实际效果待复测。"
        else:
            summary = (f"Cleanup incomplete. Removed {count} files." if en else
                       f"清理未全部完成，已删除 {count} 个文件。")
    row["files_changed"] = bool(ok and state == "ok" and count > 0)
    return _finish(out, row, "succeeded" if ok else "failed", summary)
