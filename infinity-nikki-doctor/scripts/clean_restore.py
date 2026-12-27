"""M1 pure additive restore (zero deletion, never overwrites different content).

Strictly restores ONLY files that are currently missing from an allowlisted target
cache root, after verifying backup file SHA-256 against `manifest.json`.
- Never unlinks/rmdirs anything.
- Never overwrites an existing file with different bytes (`skipped_conflict`).
- Idempotent: a second run restores 0 files (`restored_count == 0`).
- Never rewrites timestamps via os.utime (documented behavior).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat as stat_module
from pathlib import Path
from typing import Any

from scripts import clean_backup as backup, clean_safety as safety
from scripts.validate import ValidationError, is_protected_dirname, is_protected_path

_REPARSE_POINT_FLAG = 0x400
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_MAX_ITEMS_LISTED = 200


def _is_reparse_stat(st: os.stat_result) -> bool:
    return bool((getattr(st, "st_file_attributes", 0) or 0) & _REPARSE_POINT_FLAG) or stat_module.S_ISLNK(st.st_mode)


def _validate_rel_path(rel: Any, kind_label: str = "relpath") -> str:
    if not isinstance(rel, str) or not rel or len(rel) > 1024:
        raise ValidationError(f"manifest 中的 {kind_label} 为空或超长")
    if "\\" in rel or ":" in rel or "\x00" in rel or rel.startswith("/") or rel.endswith("/"):
        raise ValidationError(f"manifest 中的 {kind_label} 包含盘符、反斜杠、ADS 冒号或前导斜杠，拒绝执行")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in rel):
        raise ValidationError(f"manifest 中的 {kind_label} 包含控制字符，拒绝执行")
    parts = rel.split("/")
    for seg in parts:
        if (seg in ("", ".", "..") or seg.endswith((" ", ".")) or is_protected_dirname(seg)
                or any(ch in seg for ch in '<>"|?*')
                or re.fullmatch(r"(?:CON|AUX|PRN|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", seg, flags=re.I)):
            raise ValidationError(f"manifest 中的 {kind_label} 包含非法路径段或反作弊目录名，整单拒绝")
    return "/".join(parts)


def validate_manifest(manifest: dict, local_appdata: str, backup_root: Path) -> list[dict[str, Any]]:
    """Validate full manifest against local allowlist. Raises ValidationError on ANY defect.

    Never partially validates — either the whole manifest is clean or nothing is restored.
    Returns canonical normalized target dicts.
    """
    if not isinstance(manifest, dict):
        raise ValidationError("manifest 内容不是 JSON 对象")
    if manifest.get("schema_version") != "m1.manifest.v1":
        raise ValidationError("manifest schema_version 不是 m1.manifest.v1，拒绝恢复")
    if manifest.get("status") != "verified":
        raise ValidationError("manifest status 不是 verified（备份未通过完整 SHA-256 校验），拒绝恢复与清理")

    prot_la, reason_la = is_protected_path(str(local_appdata or ""))
    if prot_la or not local_appdata:
        raise ValidationError(f"LOCALAPPDATA 路径非法或被拒绝：{reason_la}")
    la_root = Path(local_appdata).resolve()

    m_la = manifest.get("local_appdata")
    # Untrusted manifest fields never become input to a filesystem lookup.
    if not isinstance(m_la, str) or Path(m_la) != la_root:
        raise ValidationError("manifest 记录的 local_appdata 与当前 LOCALAPPDATA 环境不一致（拒绝跨环境恢复）")

    prot_b, reason_b = is_protected_path(str(backup_root))
    if prot_b:
        raise ValidationError(f"备份目录路径被拒绝：{reason_b}")
    raw_targets = manifest.get("targets")
    if not isinstance(raw_targets, list) or not raw_targets or len(raw_targets) > len(safety.CLEAN_WHITELIST):
        raise ValidationError("manifest.targets 不是数组")

    seen_targets: set[str] = set()
    norm_targets: list[dict[str, Any]] = []
    count_sum = 0

    for t in raw_targets:
        if not isinstance(t, dict):
            raise ValidationError("manifest.targets 元素不是对象")
        rel_root = t.get("target_rel_posix")
        if not isinstance(rel_root, str) or rel_root not in safety.CLEAN_WHITELIST:
            raise ValidationError("manifest.target_rel_posix 不在白名单通用缓存相对路径内，整单拒绝")

        expected_key = safety.ALLOWED_TARGET_KEY_BY_REL[rel_root]
        if t.get("target_key") != expected_key:
            raise ValidationError("manifest.target_key 与白名单映射不一致，整单拒绝")
        if rel_root in seen_targets:
            raise ValidationError("manifest 中出现重复的目标缓存根，整单拒绝")
        seen_targets.add(rel_root)

        expected_root = safety.trusted_cache_root(la_root, rel_root)
        t_root_raw = t.get("target_root")
        if not isinstance(t_root_raw, str) or not t_root_raw:
            raise ValidationError("manifest.target_root 缺失")
        if Path(t_root_raw) != expected_root:
            raise ValidationError("manifest.target_root 解析后不是当前 LOCALAPPDATA 下的对应白名单目录，拒绝越界写入")

        scan_status = t.get("scan_status") or "ok"
        if scan_status != "ok":
            raise ValidationError("manifest 包含非 ok 扫描状态的目标，禁止执行清理或恢复")

        raw_files = t.get("files")
        if not isinstance(raw_files, list):
            raise ValidationError("manifest 目标的 files 字段不是数组")

        norm_files: list[dict[str, Any]] = []
        seen_rel_files: set[str] = set()
        b_bytes = 0
        for f in raw_files:
            if not isinstance(f, dict):
                raise ValidationError("manifest 文件条目格式无效")
            rel_f = _validate_rel_path(f.get("relpath"), "relpath")
            if rel_f.casefold() in seen_rel_files:
                raise ValidationError("manifest 目标内存在重复 relpath，整单拒绝")
            seen_rel_files.add(rel_f.casefold())
            size_b = f.get("size_bytes")
            if isinstance(size_b, bool) or not isinstance(size_b, int) or size_b < 0:
                raise ValidationError("manifest 文件 size_bytes 必须为非负整数")
            sha = f.get("sha256")
            if not isinstance(sha, str) or not _SHA256_RE.fullmatch(sha):
                raise ValidationError("manifest 文件 sha256 不是合法的 64 位十六进制字符串")

            # Never resolve untrusted subpaths through a link. Check the parent chain
            # before inspecting the file, then repeat immediately before any write.
            if not _chain_is_safe(la_root, (expected_root / rel_f).parent):
                raise ValidationError("manifest 文件目标的父目录不是安全的普通目录")

            norm_files.append({"relpath": rel_f, "size_bytes": int(size_b), "sha256": sha.lower()})
            b_bytes += int(size_b)

        if type(t.get("backed_up_bytes")) is not int or t["backed_up_bytes"] != b_bytes:
            raise ValidationError("manifest 目标体积与实际文件条目不符")

        raw_subdirs = t.get("subdirs") or []
        if not isinstance(raw_subdirs, list):
            raise ValidationError("manifest 目标 subdirs 必须是数组")
        norm_subdirs = sorted({_validate_rel_path(s, "subdirs") for s in raw_subdirs})

        norm_targets.append({
            "target_key": expected_key,
            "target_rel_posix": rel_root,
            "target_root": str(expected_root),
            "local_root": str(la_root),
            "scan_status": "ok",
            "files": norm_files,
            "subdirs": norm_subdirs,
            "backed_up_bytes": b_bytes,
        })
        count_sum += len(norm_files)

    norm_targets.sort(key=lambda x: x["target_rel_posix"])

    declared_total = manifest.get("total_files")
    if type(declared_total) is not int or declared_total != count_sum:
        raise ValidationError("manifest.total_files 与实际文件条目数不一致（清单可能被篡改），整单拒绝")

    if (type(manifest.get("total_bytes")) is not int
            or manifest["total_bytes"] != sum(t["backed_up_bytes"] for t in norm_targets)):
        raise ValidationError("manifest 总体积与实际文件条目不符")
    groups = manifest.get("groups")
    expected_groups = {safety.CLEAN_WHITELIST[rel][1] for rel in seen_targets}
    if (not isinstance(groups, list) or not all(isinstance(group, str) for group in groups)
            or set(groups) != expected_groups or len(groups) != len(expected_groups)):
        raise ValidationError("manifest 分组与选定缓存目录不一致")
    return norm_targets


def _lstat_plain_file(p: Path) -> os.stat_result | None:
    try:
        st = p.lstat()
    except OSError:
        return None
    if _is_reparse_stat(st) or not stat_module.S_ISREG(st.st_mode):
        return None
    return st


def _chain_is_safe(root: Path, leaf: Path) -> bool:
    """Verify root and every existing parent directory up to leaf are plain non-reparse dirs."""
    try:
        rel_parts = leaf.relative_to(root).parts
    except ValueError:
        return False

    try:
        st_root = root.lstat()
    except OSError:
        return False
    if _is_reparse_stat(st_root) or not stat_module.S_ISDIR(st_root.st_mode):
        return False

    cur = root
    for part in rel_parts:
        cur = cur / part
        try:
            st = cur.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            return False
        if _is_reparse_stat(st) or not stat_module.S_ISDIR(st.st_mode):
            return False
    return True


def backup_issue(b_root: Path, backup_file: Path, item: dict[str, Any]) -> str | None:
    # Check backup integrity first (never restore unverified backup data).
    if not _chain_is_safe(b_root, backup_file.parent):
        return "备份目录链不是普通目录"
    b_st = _lstat_plain_file(backup_file)
    if b_st is None or b_st.st_nlink != 1:
        return "备份副本不存在或为非普通文件"
    try:
        b_sha = backup.compute_sha256(backup_file)
    except OSError:
        return "无法读取备份内容"
    if b_sha != item["sha256"] or b_st.st_size != item["size_bytes"]:
        return "备份副本 SHA-256 或体积与 manifest 不符"
    return None


def _classify_item(norm_target: dict[str, Any], item: dict[str, Any], b_root: Path) -> dict[str, Any]:
    troot = Path(norm_target["target_root"])
    rel_root = norm_target["target_rel_posix"]
    rel_f = item["relpath"]
    backup_file = b_root / Path(rel_root) / Path(rel_f)
    dest_file = troot / Path(rel_f)

    base_info = {
        "target_rel_posix": rel_root,
        "relpath": rel_f,
        "size_bytes": item["size_bytes"],
    }

    issue = backup_issue(b_root, backup_file, item)
    if issue:
        return {**base_info, "action": "unavailable", "reason": issue}
    if not _chain_is_safe(Path(norm_target["local_root"]), dest_file.parent):
        return {**base_info, "action": "unavailable", "reason": "目标父目录包含符号链接/Junction 或非目录节点，为安全跳过"}
    # Inspect destination current state (lstat only, never follow symlink).
    try:
        d_st = dest_file.lstat()
    except FileNotFoundError:
        return {**base_info, "action": "restore_missing", "reason": None}
    except OSError:
        return {**base_info, "action": "unavailable", "reason": "无法读取目标文件状态（权限或 I/O 限制）"}

    if _is_reparse_stat(d_st) or d_st.st_nlink != 1 or not stat_module.S_ISREG(d_st.st_mode):
        return {**base_info, "action": "conflict", "reason": "目标位置已被符号链接、目录或特殊节点占用，绝不覆盖"}

    try:
        d_sha = backup.compute_sha256(dest_file)
    except OSError:
        return {**base_info, "action": "conflict", "reason": "无法读取已有目标文件，予以保留"}
    if d_sha == item["sha256"]:
        return {**base_info, "action": "already_ok", "reason": None}
    return {**base_info, "action": "conflict", "reason": "目标已存在同名但内容不同的文件，绝不覆盖（保留现状）"}


def _manifest_digest(manifest: dict[str, Any]) -> str:
    raw = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def preview_restore(manifest: dict, local_appdata: str, backup_root: Path, *, verify_only=False) -> dict[str, Any]:
    """Read-only preview of additive restore. Zero writes, returns `RESTORE-` token."""
    norm_targets = validate_manifest(manifest, local_appdata, backup_root)
    b_root = Path(backup_root).resolve()

    all_items: list[dict[str, Any]] = []
    counts = {"restore_missing": 0, "already_ok": 0, "conflict": 0, "unavailable": 0}
    for t in norm_targets:
        for f in t["files"]:
            rec = _classify_item(t, f, b_root)
            counts[rec["action"]] += 1
            all_items.append(rec)

    token_core = {
        "manifest_digest": _manifest_digest(manifest),
        "items": all_items,
    }
    token = None if verify_only else safety.compute_restore_token(token_core)

    # Group compact summary per target
    per_target: list[dict[str, Any]] = []
    for t in norm_targets:
        t_items = [i for i in all_items if i["target_rel_posix"] == t["target_rel_posix"]]
        per_target.append({
            "target_key": t["target_key"],
            "target_rel_posix": t["target_rel_posix"],
            "files_total": len(t["files"]),
            "would_restore": sum(1 for i in t_items if i["action"] == "restore_missing"),
            "already_ok": sum(1 for i in t_items if i["action"] == "already_ok"),
            "conflict": sum(1 for i in t_items if i["action"] == "conflict"),
            "unavailable": sum(1 for i in t_items if i["action"] == "unavailable"),
        })

    return {
        "mode": "preview",
        "action_label": "回滚恢复预览（Dry-Run，未写入任何文件）",
        "total_files": sum(counts.values()),
        "would_restore": counts["restore_missing"],
        "already_ok": counts["already_ok"],
        "conflict_count": counts["conflict"],
        "unavailable_count": counts["unavailable"],
        "restore_token": token,
        "per_target": per_target,
        "item_details": all_items[:_MAX_ITEMS_LISTED],
        "item_details_truncated": len(all_items) > _MAX_ITEMS_LISTED,
        "mtime_note": "恢复不会回写原始 mtime（不调用 os.utime），恢复后文件修改时间为恢复时刻；内容按 SHA-256 保证一致。",
    }


def restore_from_manifest(
    manifest: dict,
    local_appdata: str,
    backup_root: Path,
    expected_token: str | None = None,
) -> dict[str, Any]:
    """Execute additive-only restore: copy missing files only, never overwrite, never delete."""
    norm_targets = validate_manifest(manifest, local_appdata, backup_root)

    if expected_token is not None:
        pv = preview_restore(manifest, local_appdata, backup_root)
        if pv["restore_token"] != expected_token:
            raise ValidationError("恢复计划确认令牌与当前状态不匹配（目标目录或备份已变化），拒绝执行")

    b_root = Path(backup_root).resolve()
    restored_count = 0
    restored_bytes = 0
    already_ok = 0
    conflicts: list[dict[str, str]] = []
    failures: list[dict[str, str]] = []
    conflict_total = 0
    failed_count = 0

    def _record_failure(label: str, reason: str) -> None:
        nonlocal failed_count
        failed_count += 1
        if len(failures) < _MAX_ITEMS_LISTED:
            failures.append({"path": label, "reason": reason})

    for t in norm_targets:
        troot = Path(t["target_root"])
        rel_root = t["target_rel_posix"]
        for item in t["files"]:
            rec = _classify_item(t, item, b_root)
            act = rec["action"]
            rel_f = item["relpath"]
            label = f"{rel_root}/{rel_f}"

            if act == "already_ok":
                already_ok += 1
                continue
            if act == "conflict":
                conflict_total += 1
                if len(conflicts) < _MAX_ITEMS_LISTED:
                    conflicts.append({"path": label, "reason": str(rec.get("reason") or "")})
                continue
            if act == "unavailable":
                _record_failure(label, str(rec.get("reason") or ""))
                continue

            # act == restore_missing: perform one final pre-copy guard and copy.
            backup_file = b_root / Path(rel_root) / Path(rel_f)
            dest_file = troot / Path(rel_f)
            try:
                # Ensure target root exists via mkdir only if chain from local_appdata is safe.
                la_root = Path(local_appdata).resolve()
                if not _chain_is_safe(la_root, dest_file.parent):
                    _record_failure(label, "目标缓存根或其上级包含非目录/链接节点，已安全跳过")
                    continue
                dest_file.parent.mkdir(parents=True, exist_ok=True)
                # Re-verify chain and non-existence immediately before copy (TOCTOU guard).
                if not _chain_is_safe(la_root, dest_file.parent) or not _chain_is_safe(b_root, backup_file.parent):
                    _record_failure(label, "目标父目录安全复核未通过，已跳过")
                    continue
                try:
                    dest_file.lstat()
                    # File appeared concurrently -> do NOT overwrite; treat as conflict/skip.
                    conflict_total += 1
                    if len(conflicts) < _MAX_ITEMS_LISTED:
                        conflicts.append({"path": label, "reason": "恢复前瞬间目标文件被并发创建，未覆盖"})
                    continue
                except FileNotFoundError:
                    pass

                # A file may be regenerated between lstat and open. Exclusive creation keeps it intact.
                try:
                    with open(backup_file, "rb") as source, open(dest_file, "xb") as destination:
                        shutil.copyfileobj(source, destination, length=1024 * 1024)
                except FileExistsError:
                    conflict_total += 1
                    if len(conflicts) < _MAX_ITEMS_LISTED:
                        conflicts.append({"path": label, "reason": "恢复时已有新文件，未覆盖"})
                    continue
                # Verify copied result hash matches manifest sha256.
                after_sha = backup.compute_sha256(dest_file)
                if after_sha != item["sha256"]:
                    _record_failure(label, "恢复后哈希校验未通过（文件已留在原地未删除）")
                    continue
                restored_count += 1
                restored_bytes += int(item["size_bytes"])
            except OSError:
                _record_failure(label, "文件系统写入失败（OSError），已跳过该文件继续恢复其余文件")

    total_files = sum(len(t["files"]) for t in norm_targets)
    remaining_unrecovered = failed_count
    status = "ok" if remaining_unrecovered == 0 else "partial"
    return {
        "mode": "execute",
        "status": status,
        "action_label": "纯增量恢复执行完成" if status == "ok" else "纯增量恢复部分完成（有未能恢复项）",
        "total_files": total_files,
        "restored_count": restored_count,
        "restored_bytes": restored_bytes,
        "already_ok": already_ok,
        "conflict_count": conflict_total,
        "failed_count": remaining_unrecovered,
        "conflicts": conflicts,
        "failures": failures,
        "mtime_note": "恢复文件内容按 SHA-256 校验一致；为遵守零属性修改约束未调用 os.utime，mtime 为恢复时刻。",
    }
