"""M1 read-only safety planning, whitelist enforcement, process precheck, and tokens.

This module performs ZERO file writes, ZERO directory creation, and ZERO deletion:
only `os.scandir` (via collect.shader_cache), `lstat`/`stat`, and `shutil.disk_usage`.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any

from scripts.collect_shader_cache import scan_directory_readonly
from scripts.validate import (
    CLEAN_WHITELIST,
    ValidationError,
    local_path,
    is_protected_path,
    is_reparse_or_link,
    is_within,
    parse_groups_arg,
    validate_backup_base_path,
)

CANONICAL_GROUPS = ("DirectX", "NVIDIA", "AMD", "Intel")

ALLOWED_TARGET_REL_POSIX = tuple(CLEAN_WHITELIST.keys())
ALLOWED_TARGET_KEY_BY_REL = {rel: meta[0] for rel, meta in CLEAN_WHITELIST.items()}

SPACE_MARGIN_RATIO = 1.15
SPACE_SAFETY_PAD_BYTES = 64 * 1024 * 1024  # 64 MiB


def normalize_groups(groups: list[str] | tuple[str, ...] | str) -> list[str]:
    """Validate and normalize group selection to canonical order."""
    if isinstance(groups, str):
        return parse_groups_arg(groups, CANONICAL_GROUPS)
    if not isinstance(groups, (list, tuple)):
        raise ValidationError("--groups 格式无效")
    if len(groups) == 0:
        raise ValidationError("--groups 不能为空")
    return parse_groups_arg(",".join(str(g) for g in groups), CANONICAL_GROUPS)


def selected_targets(keys):
    """Resolve public IDs, never user paths. Target order follows the allowlist."""
    if isinstance(keys, (tuple, list)) and all(isinstance(k, str) for k in keys):
        keys = ",".join(keys)
    allowed = tuple(meta[0] for meta in CLEAN_WHITELIST.values())
    selected = parse_groups_arg(keys, allowed)
    return selected, normalize_groups([meta[1] for meta in CLEAN_WHITELIST.values() if meta[0] in selected])


def trusted_cache_root(local: Path, rel: str) -> Path:
    if rel not in CLEAN_WHITELIST:
        raise ValidationError("缓存目录不在允许范围内")
    current = local
    for part in rel.split("/"):
        current = current / part
        try:
            current.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise ValidationError("无法核对缓存根目录") from exc
        if is_reparse_or_link(current):
            raise ValidationError("缓存根目录或其父目录包含链接，不处理此目录")
    if current.resolve() != current:
        raise ValidationError("缓存目录路径发生变化，请重新预览")
    return current


def _validate_local_appdata(local_appdata: str | Path) -> Path:
    if local_appdata is None or not str(local_appdata).strip():
        raise ValidationError("未能获取有效的 LOCALAPPDATA 路径，拒绝执行缓存清理计划")
    la_str = str(local_appdata)
    if "\x00" in la_str or any(ord(c) < 32 for c in la_str):
        raise ValidationError("LOCALAPPDATA 包含无效控制字符")
    prot, reason = is_protected_path(la_str)
    if prot:
        raise ValidationError(f"LOCALAPPDATA 路径被拒绝：{reason}")
    try:
        resolved = local_path(la_str).resolve()
    except (OSError, RuntimeError) as exc:
        raise ValidationError("LOCALAPPDATA 路径解析失败") from exc
    return resolved


def build_clean_targets(local_appdata: str, groups: list[str], *, targets=None) -> list[dict[str, Any]]:
    """Return the exact allowlisted target descriptors for selected groups.

    Never includes Steam `steamapps` or any game private cache path.
    """
    la_root = _validate_local_appdata(local_appdata)
    norm_groups = normalize_groups(groups)
    group_set = set(norm_groups)
    if targets is not None:
        targets, selected_groups = selected_targets(targets)
        if selected_groups != norm_groups:
            raise ValidationError("目录选择与分组不一致")

    out: list[dict[str, Any]] = []
    for rel, (tkey, group, label) in CLEAN_WHITELIST.items():
        if group not in group_set or (targets is not None and tkey not in targets):
            continue
        expected = la_root / rel
        try:
            trusted_cache_root(la_root, rel)
            unsafe = False
        except ValidationError:
            unsafe = True
        out.append({
            "target_key": tkey,
            "unsafe_root": unsafe,
            "target_rel_posix": rel,
            "group": group,
            "vendor_group": group,
            "name": label,
            "path": str(expected),
            "target_root": str(expected),
            "steam_lib_index": None,
        })
    return out


def _token_targets_digest(targets: list[dict[str, Any]]) -> list[list[Any]]:
    """Deterministic per-target token tuple list excluding elapsed_ms and volatile fields."""
    digest = []
    for t in targets:
        digest.append([
            str(t.get("target_rel_posix") or ""),
            int(t.get("file_count") or 0),
            int(t.get("total_bytes") or 0),
            str(t.get("status") or "unknown"),
            str(t.get("inventory") or ""),
        ])
    digest.sort(key=lambda row: row[0])
    return digest


def compute_confirm_token(plan_core: dict) -> str:
    """Compute stateless `CLEAN-<16 hex>` token bound to current candidate state."""
    core = {
        "local_appdata_norm": os.path.normcase(str(plan_core.get("local_appdata_norm") or "")),
        "groups": sorted(str(g) for g in (plan_core.get("groups") or [])),
        "targets": _token_targets_digest(plan_core.get("targets") or []),
    }
    raw = json.dumps(core, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "CLEAN-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16].upper()


def compute_restore_token(plan_core: dict) -> str:
    """Compute `RESTORE-<16 hex>` token bound to current restore plan state."""
    canonical = {
        "manifest_digest": str(plan_core.get("manifest_digest") or ""),
        "items": sorted(
            (
                str(i.get("target_rel_posix") or ""),
                str(i.get("relpath") or ""),
                str(i.get("action") or ""),
            )
            for i in (plan_core.get("items") or [])
        ),
    }
    raw = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return "RESTORE-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16].upper()


def scan_clean_candidates(
    local_appdata: str,
    groups: list[str],
    max_entries: int = 200000,
    time_budget_sec: float = 8.0,
    *, targets=None,
) -> dict[str, Any]:
    """Read-only scan of selected allowlisted targets; returns summary + CLEAN token."""
    norm_groups = normalize_groups(groups)
    la_root = _validate_local_appdata(local_appdata)
    targets_meta = build_clean_targets(str(la_root), norm_groups, targets=targets)

    targets_out: list[dict[str, Any]] = []
    total_files = 0
    total_bytes = 0
    skipped_links_total = 0
    skipped_protected_total = 0
    any_degraded = False

    import time as _time
    start_all = _time.monotonic()
    for t in targets_meta:
        remaining_budget = max(0.2, time_budget_sec - (_time.monotonic() - start_all))
        per_budget = min(8.0, remaining_budget)
        if t.get("unsafe_root"):
            st = {"file_count": 0, "total_bytes": 0, "status": "skipped_link", "skipped_links": 1}
        else:
            st = scan_directory_readonly(t["target_root"], max_entries=max_entries,
                                         time_budget_sec=per_budget, fingerprint=True)
        item = dict(t)
        item.update(st)
        item["total_mb"] = round(st["total_bytes"] / (1024 ** 2), 2)
        item["total_gb"] = round(st["total_bytes"] / (1024 ** 3), 3)
        # If scan is partial or truncated, refuse unsafe full-clean later; still show numbers.
        targets_out.append(item)
        total_files += int(st["file_count"])
        total_bytes += int(st["total_bytes"])
        skipped_links_total += int(st.get("skipped_links") or 0)
        skipped_protected_total += int(st.get("skipped_protected") or 0)
        if st["status"] not in ("ok", "not_found"):
            any_degraded = True

    token_core = {
        "local_appdata_norm": os.path.normcase(str(la_root)),
        "groups": norm_groups,
        "targets": targets_out,
    }
    token = compute_confirm_token(token_core)

    return {
        "local_appdata": str(la_root),
        "groups": norm_groups,
        "targets": targets_out,
        "total_files": total_files,
        "total_bytes": total_bytes,
        "total_mb": round(total_bytes / (1024 ** 2), 2),
        "total_gb": round(total_bytes / (1024 ** 3), 3),
        "required_backup_space_bytes": (int(total_bytes * SPACE_MARGIN_RATIO) + SPACE_SAFETY_PAD_BYTES) if total_files > 0 else 0,
        "skipped_links_total": skipped_links_total,
        "skipped_protected_total": skipped_protected_total,
        "scan_degraded": any_degraded,
        "confirm_token": token,
    }


def check_game_not_running(raw_blocks: dict | None) -> dict[str, Any]:
    """Check if game/launcher processes are running from read-only CIM `processes` block.

    Process matching: ProcessName stripped of `.exe` and lowercased must start with
    `x6game` or `infinitynikki` (covers X6Game-Win64-Shipping.exe and InfinityNikkiLauncher).
    Never kills or signals any process.
    """
    blocks = raw_blocks if isinstance(raw_blocks, dict) else None
    raw_procs = (blocks or {}).get("processes")
    proc_list = [raw_procs] if isinstance(raw_procs, dict) else raw_procs
    if not isinstance(proc_list, list) or any(
            not isinstance(p, dict) or not isinstance(p.get("ProcessName"), str)
            or not p["ProcessName"].strip() for p in proc_list):
        return {
            "checked": False,
            "status": "unknown",
            "is_running": None,
            "matched_process_names": [],
            "scanned_process_count": 0,
            "message": "未能获取进程列表（CIM 进程查询失败或未返回）；apply/回滚执行将按安全失败关闭原则拒绝运行。",
        }

    matched: list[str] = []
    for p in proc_list:
        raw_name = p.get("ProcessName")
        if raw_name is None:
            continue
        pname = str(raw_name).strip()
        low = pname.lower()
        if low.endswith(".exe"):
            low = low[:-4]
        if low.startswith("x6game") or low.startswith("infinitynikki"):
            if pname not in matched:
                matched.append(pname)

    is_running = len(matched) > 0
    msg = (
        f"检测到游戏/官方启动器进程正在运行：{'、'.join(matched)}。请先正常退出游戏与官方启动器后重试（本工具绝不代为结束进程）。"
        if is_running
        else "未检测到以 x6game 或 infinitynikki 开头的游戏/启动器进程在运行。"
    )
    return {
        "checked": True,
        "status": "ok",
        "is_running": is_running,
        "matched_process_names": sorted(matched),
        "scanned_process_count": len(proc_list),
        "message": msg,
    }


def estimate_backup_space_ok(free_bytes: int, required_source_bytes: int) -> tuple[bool, int]:
    """Return (enough_space_bool, required_total_bytes_with_margin)."""
    need = int(required_source_bytes * SPACE_MARGIN_RATIO) + SPACE_SAFETY_PAD_BYTES
    return int(free_bytes) >= need, need


def validate_backup_target_dir(
    raw_backup_dir: str,
    game_root: Path | str | None = None,
    steam_libraries: list[str] | None = None,
    local_appdata: str | Path | None = None,
    required_bytes: int = 0,
) -> Path:
    """Validate backup base directory and check free disk space via shutil.disk_usage."""
    resolved = validate_backup_base_path(
        raw_backup_dir,
        game_root=game_root,
        steam_libraries=steam_libraries,
        local_appdata=local_appdata,
    )
    try:
        usage = shutil.disk_usage(resolved)
    except OSError as exc:
        raise ValidationError("无法查询备份目录所在磁盘的可用空间（只读 disk_usage 调用失败）") from exc

    enough, need = estimate_backup_space_ok(usage.free, max(0, int(required_bytes)))
    if not enough:
        raise ValidationError(
            f"备份盘可用空间不足：当前可用约 {usage.free / (1024 ** 3):.2f} GB，"
            f"本次备份约需 {need / (1024 ** 3):.2f} GB（含 15% 余量与 64 MiB 安全垫）。"
            "请更换到空间充足的已存在备份目录，本工具不会开始任何备份或删除。"
        )

    # Sanity: backup dir must not sit inside any of the allowlisted clean roots (validate_backup_base_path covers this,
    # re-verified via explicit containment for defense in depth).
    la = Path(local_appdata) if local_appdata else Path(os.environ.get("LOCALAPPDATA", ""))
    for rel in ALLOWED_TARGET_REL_POSIX:
        if is_within(resolved, la / rel):
            raise ValidationError("备份目录不能位于任何待清理缓存目标内部")
    return resolved
