"""M1 verified cleaner — THE ONLY module in scripts/ permitted to call unlink()/rmdir().

Strict rules:
- Requires an in-memory `manifest` that passed `restore.validate_manifest` with `status="verified"`.
- Never imports `shutil` and never calls `open()` (hashing delegates to `backup.compute_sha256`).
- Re-checks `lstat` (plain non-link, non-reparse regular file) and current SHA-256 before every unlink.
- Modified-after-backup files go to `skipped_modified` and are NEVER deleted.
- Never removes the 7 cache root directories; only removes empty non-root subdirectories bottom-up via `rmdir` (never recursive).
- Any unexpected filesystem error during deletion immediately aborts the remaining loop and calls
  `restore.restore_from_manifest` for additive rollback of already-deleted files.
"""

from __future__ import annotations

import os
import stat as stat_module
from pathlib import Path
from typing import Any

from scripts import clean_backup as backup, clean_restore as restore
from scripts.validate import ValidationError, is_within

_REPARSE_POINT_FLAG = 0x400


def _is_reparse_stat(st: os.stat_result) -> bool:
    return bool((getattr(st, "st_file_attributes", 0) or 0) & _REPARSE_POINT_FLAG) or stat_module.S_ISLNK(st.st_mode)


def _parent_chain_safe_under(troot: Path, parent_dir: Path) -> bool:
    try:
        rel_parts = parent_dir.relative_to(troot).parts
    except ValueError:
        return False
    try:
        st_root = troot.lstat()
    except OSError:
        return False
    if _is_reparse_stat(st_root) or not stat_module.S_ISDIR(st_root.st_mode):
        return False

    cur = troot
    for part in rel_parts:
        cur = cur / part
        try:
            st = cur.lstat()
        except OSError:
            return False
        if _is_reparse_stat(st) or not stat_module.S_ISDIR(st.st_mode):
            return False
    return True


def _run_rollback(manifest: dict[str, Any], local_appdata: str, backup_root: Path) -> dict[str, Any]:
    try:
        return restore.restore_from_manifest(manifest, local_appdata, backup_root)
    except Exception as exc:  # pragma: no cover - defensive outer safety net
        return {
            "status": "partial",
            "restored_count": 0,
            "failed_count": -1,
            "error_type": type(exc).__name__,
            "failures": [{"path": "<rollback>", "reason": f"回滚调用异常：{type(exc).__name__}"}],
        }


def execute_clean_after_backup(
    manifest: dict,
    local_appdata: str,
    backup_root: Path,
) -> dict[str, Any]:
    """Delete only verified-backup files from the 7 cache roots; auto-rollback on abort."""
    # Raises ValidationError (caught by CLI -> exit 2) before ANY file is unlinked.
    norm_targets = restore.validate_manifest(manifest, local_appdata, backup_root)

    expected_local_appdata = Path(local_appdata).resolve()
    deleted_file_count = 0
    deleted_bytes = 0
    skipped_missing = 0
    skipped_modified = 0
    skipped_targets: list[dict[str, str]] = []
    skipped_modified_items: list[dict[str, str]] = []
    removed_empty_dirs = 0
    total_files_in_manifest = sum(len(t["files"]) for t in norm_targets)

    try:
        for t in norm_targets:
            rel_root = t["target_rel_posix"]
            troot = Path(t["target_root"])
            # Strict target containment check before touching anything in this target.
            expected_troot = expected_local_appdata / Path(rel_root)
            if not is_within(troot, expected_troot):
                raise ValidationError("目标缓存根不在预期 LOCALAPPDATA 白名单路径内，拒绝清理")

            try:
                st_troot = troot.lstat()
            except FileNotFoundError:
                # Target root disappeared; nothing to delete inside it.
                continue
            except OSError:
                raise

            if _is_reparse_stat(st_troot) or not stat_module.S_ISDIR(st_troot.st_mode):
                skipped_targets.append({"target_key": t["target_key"], "reason": "目标根在清理前变成了链接/重解析点，整目标跳过未删任何文件"})
                continue

            for item in t["files"]:
                rel_f = item["relpath"]
                src = troot / Path(rel_f)
                label = f"{rel_root}/{rel_f}"

                if not _parent_chain_safe_under(expected_local_appdata, src.parent):
                    skipped_modified += 1
                    if len(skipped_modified_items) < 200:
                        skipped_modified_items.append({"path": label, "reason": "父目录链包含链接/重解析点或非目录，未删除"})
                    continue

                try:
                    st_src = src.lstat()
                except FileNotFoundError:
                    skipped_missing += 1
                    continue

                if _is_reparse_stat(st_src) or st_src.st_nlink != 1 or not stat_module.S_ISREG(st_src.st_mode):
                    skipped_modified += 1
                    if len(skipped_modified_items) < 200:
                        skipped_modified_items.append({"path": label, "reason": "已变为链接或特殊非普通文件，未删除"})
                    continue

                if st_src.st_size != item["size_bytes"]:
                    skipped_modified += 1
                    if len(skipped_modified_items) < 200:
                        skipped_modified_items.append({"path": label, "reason": "文件体积在备份后发生变化，保留未删"})
                    continue

                try:
                    cur_sha = backup.compute_sha256(src)
                except FileNotFoundError:
                    skipped_missing += 1
                    continue
                # Hash read can itself raise PermissionError/OSError -> outer except handles abort+rollback.

                if cur_sha != item["sha256"]:
                    skipped_modified += 1
                    if len(skipped_modified_items) < 200:
                        skipped_modified_items.append({"path": label, "reason": "文件 SHA-256 在备份后发生变化，保留未删"})
                    continue

                try:
                    # The file may have been replaced while the digest was being read.
                    latest = src.lstat()
                    if (not os.path.samestat(st_src, latest) or _is_reparse_stat(latest) or latest.st_nlink != 1
                            or latest.st_mtime_ns != st_src.st_mtime_ns or latest.st_size != st_src.st_size
                            or not _parent_chain_safe_under(expected_local_appdata, src.parent)):
                        skipped_modified += 1
                        if len(skipped_modified_items) < 200:
                            skipped_modified_items.append({"path": label, "reason": "文件或目录在校验期间发生变化，保留未删"})
                        continue
                    src.unlink()
                    deleted_file_count += 1
                    deleted_bytes += int(item["size_bytes"])
                except FileNotFoundError:
                    skipped_missing += 1

            # Remove only empty non-root subdirectories, deepest first. Never remove cache root itself!
            subdirs = sorted(t.get("subdirs") or [], key=lambda s: s.count("/"), reverse=True)
            for rel_d in subdirs:
                dpath = troot / Path(rel_d)
                if dpath == troot or not _parent_chain_safe_under(expected_local_appdata, dpath):
                    continue
                try:
                    st_d = dpath.lstat()
                    if _is_reparse_stat(st_d) or not stat_module.S_ISDIR(st_d.st_mode):
                        continue
                    dpath.rmdir()
                    removed_empty_dirs += 1
                except OSError:
                    # Non-empty (e.g. modified files kept or skipped links inside) or permission: leave in place.
                    continue

        status = "ok" if not skipped_modified and not skipped_targets else "partial"
        exit_code_hint = 0 if status == "ok" else 4
        return {
            "status": status,
            "exit_code_hint": exit_code_hint,
            "aborted": False,
            "total_files_in_manifest": total_files_in_manifest,
            "deleted_file_count": deleted_file_count,
            "deleted_bytes": deleted_bytes,
            "skipped_missing": skipped_missing,
            "skipped_modified": skipped_modified,
            "skipped_modified_items": skipped_modified_items,
            "skipped_targets": skipped_targets,
            "removed_empty_dirs": removed_empty_dirs,
            "cache_roots_preserved": True,
            "summary_note": (
                "所有已备份校验通过的文件均已清理，保留所选缓存根目录。"
                if status == "ok"
                else "部分文件在备份后发生变化/类型改变，已保留未删；其余已删除文件有完整备份，可使用 rollback 恢复。"
            ),
        }

    except Exception as exc:
        # Immediate stop on non-benign error -> additive rollback of all manifest files currently missing.
        rollback_res = _run_rollback(manifest, local_appdata, backup_root)
        rb_failed = int(rollback_res.get("failed_count") or 0)
        status = "aborted_rolled_back" if rb_failed == 0 else "aborted_rollback_incomplete"
        exit_code_hint = 4 if isinstance(exc, OSError) else 3
        return {
            "status": status,
            "exit_code_hint": exit_code_hint,
            "aborted": True,
            "total_files_in_manifest": total_files_in_manifest,
            "deleted_file_count": deleted_file_count,
            "deleted_bytes": deleted_bytes,
            "skipped_missing": skipped_missing,
            "skipped_modified": skipped_modified,
            "skipped_modified_items": skipped_modified_items,
            "skipped_targets": skipped_targets,
            "removed_empty_dirs": removed_empty_dirs,
            "error_type": type(exc).__name__,
            "error_note": "删除阶段发生文件系统/安全异常，已立即停止剩余删除并执行纯增量回滚。",
            "rollback_result": rollback_res,
            "cache_roots_preserved": True,
        }
