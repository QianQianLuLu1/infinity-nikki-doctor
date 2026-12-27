"""M1 verified backup with two-way SHA-256 verification and exclusive manifest writing.

I/O capability boundary (enforced by static AST tests):
- `shutil.copyfile` to new backup subdirectories; `Path.mkdir` inside backup_root.
- `open(..., "rb")` for SHA-256 hashing ONLY.
- Write-mode `open` ONLY with mode `"x"` (exclusive create) for `manifest.json` and `audit_log.json`.
- NEVER calls `unlink`, `rmdir`, `os.remove`, or `shutil.rmtree` — failed backups leave only
  leftover backup files in the newly created backup dir for manual user inspection/removal,
  never deleting or touching any source cache file.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat as stat_module
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts import SKILL_VERSION
from scripts import clean_safety as safety, validate
from scripts.collect_shader_cache import inventory_fingerprint
from scripts.validate import is_protected_dirname

_REPARSE_POINT_FLAG = 0x400


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_reparse_stat(st: os.stat_result) -> bool:
    return bool((getattr(st, "st_file_attributes", 0) or 0) & _REPARSE_POINT_FLAG) or stat_module.S_ISLNK(st.st_mode)


def compute_sha256(path: Path | str) -> str:
    """Stream-compute SHA-256 of a regular file (read-only `"rb"` mode)."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def collect_target_files(
    target_root: Path,
    max_entries: int = 200000,
    time_budget_sec: float = 30.0,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Collect plain regular files under target_root without following links or AC dirs.

    Returns `(files, meta)` where `files` items have `{relpath, size_bytes}` and `meta`
    carries `status`, `subdirs` (relative POSIX), skipped counts, and errors.
    """
    troot = Path(target_root)
    meta: dict[str, Any] = {
        "status": "ok",
        "subdirs": [],
        "skipped_links": 0,
        "skipped_protected": 0,
        "errors_count": 0,
        "truncated": False,
        "files_seen": 0,
    }
    files: list[dict[str, Any]] = []
    start = time.monotonic()
    processed = 0

    try:
        st_root = troot.lstat()
    except FileNotFoundError:
        meta["status"] = "not_found"
        return [], meta
    except OSError:
        meta.update(status="partial", errors_count=1)
        return [], meta

    if _is_reparse_stat(st_root) or not stat_module.S_ISDIR(st_root.st_mode):
        meta["status"] = "skipped_link" if _is_reparse_stat(st_root) else "not_found"
        return [], meta

    stack: list[Path] = [troot]
    while stack and not meta["truncated"]:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    processed += 1
                    if is_protected_dirname(entry.name):
                        meta["skipped_protected"] += 1
                        continue
                    try:
                        ep = Path(entry.path)
                        st = ep.lstat()
                    except OSError:
                        meta["errors_count"] += 1
                        continue
                    if _is_reparse_stat(st):
                        meta["skipped_links"] += 1
                        continue
                    if stat_module.S_ISDIR(st.st_mode):
                        rel_d = ep.relative_to(troot).as_posix()
                        meta["subdirs"].append(rel_d)
                        stack.append(ep)
                    elif stat_module.S_ISREG(st.st_mode):
                        if st.st_nlink != 1:
                            meta["skipped_links"] += 1
                            continue
                        rel_f = ep.relative_to(troot).as_posix()
                        files.append({"relpath": rel_f, "size_bytes": int(st.st_size), "modified": st.st_mtime_ns})
                        meta["files_seen"] += 1

                    if processed >= max_entries or (time.monotonic() - start) >= time_budget_sec:
                        meta["truncated"] = True
                        break
        except OSError:
            meta["errors_count"] += 1

    files.sort(key=lambda x: x["relpath"])
    meta["subdirs"] = sorted(set(meta["subdirs"]))
    if meta["truncated"]:
        meta["status"] = "truncated"
    elif meta["errors_count"] > 0:
        meta["status"] = "partial"
    return files, meta


def _allocate_backup_dir(backup_base: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    for _ in range(20):
        candidate = Path(backup_base) / f"nikki_cache_backup_{stamp}_{uuid.uuid4().hex[:6]}"
        try:
            candidate.mkdir(parents=False, exist_ok=False)
            return candidate
        except FileExistsError:
            continue
        except OSError as exc:
            raise RuntimeError("无法在指定备份目录下创建时间戳子目录") from exc
    raise RuntimeError("备份子目录命名连续冲突，无法分配安全备份目录")


def _write_manifest_once(manifest_json_path: Path, manifest: dict[str, Any]) -> None:
    payload = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    if len(payload.encode("utf-8")) > validate.MANIFEST_MAX_BYTES:
        raise RuntimeError("备份清单超出恢复时的读取上限，请缩小范围后重新预览")
    with open(manifest_json_path, "x", encoding="utf-8", newline="\n") as fh:
        fh.write(payload)


def write_audit_log(backup_root: Path | str, events: list[dict[str, Any]]) -> Path:
    """Write immutable `audit_log.json` once using exclusive `"x"` mode."""
    audit_log_json_path = Path(backup_root) / "audit_log.json"
    payload = {
        "schema_version": "m1.audit.v1",
        "generated_at_utc": _utc_now_iso(),
        "events": events,
    }
    with open(audit_log_json_path, "x", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return audit_log_json_path


def create_verified_backup(
    plan_targets: list[dict[str, Any]],
    backup_base: Path,
    groups: list[str],
    local_appdata: str | None = None,
) -> dict[str, Any]:
    """Copy all candidate files to a fresh backup dir and verify SHA-256 both ways.

    Writes `manifest.json` (`status="verified"`) ONLY when 100% of target files pass
    two-way hash verification. Any failure returns `ok=False` and NEVER calls cleaner.
    """
    events: list[dict[str, Any]] = [{"time_utc": _utc_now_iso(), "event": "backup_started"}]
    backup_root: Path | None = None

    try:
        la_root = safety._validate_local_appdata(local_appdata or os.environ.get("LOCALAPPDATA", ""))
        norm_groups = safety.normalize_groups(groups)
        # Verify every target descriptor belongs to allowlist and resolves under la_root.
        safe_targets: list[dict[str, str]] = []
        for t in plan_targets:
            rel = str(t.get("target_rel_posix") or "")
            if rel not in safety.CLEAN_WHITELIST:
                raise RuntimeError("备份目标不在白名单内，拒绝备份")
            tkey_expected = safety.ALLOWED_TARGET_KEY_BY_REL[rel]
            if str(t.get("target_key")) != tkey_expected:
                raise RuntimeError("备份目标 target_key 与白名单映射不一致，拒绝备份")
            expected_root = safety.trusted_cache_root(la_root, rel)
            actual_root = Path(str(t.get("target_root") or t.get("path") or "")).resolve()
            if os.path.normcase(str(actual_root)) != os.path.normcase(str(expected_root)):
                raise RuntimeError("备份目标根路径与白名单不一致，拒绝备份")
            safe_targets.append({"target_key": tkey_expected, "target_rel_posix": rel, "target_root": str(expected_root)})

        backup_root = _allocate_backup_dir(Path(backup_base).resolve())

        manifest_targets: list[dict[str, Any]] = []
        total_files = 0
        total_bytes = 0

        for st, planned in zip(safe_targets, plan_targets):
            troot = Path(st["target_root"])
            rel_root = st["target_rel_posix"]
            files, meta = collect_target_files(troot)
            if "inventory" in planned and planned["inventory"] != inventory_fingerprint(
                    (row["relpath"], row["size_bytes"], row["modified"]) for row in files):
                raise RuntimeError("备份前目录内容发生变化，请重新预览")
            if planned.get("status") == "not_found" and files:
                raise RuntimeError("预览后出现新的缓存文件，请重新预览")

            # If root is skipped (e.g. link) or scan incomplete, mark and exclude from deletion set by setting scan_status != ok.
            dest_target_root = backup_root / Path(rel_root)
            backed_files: list[dict[str, Any]] = []
            backed_bytes = 0
            target_status = meta["status"]

            if target_status in ("ok", "not_found"):
                # `not_found` simply means this allowlisted cache root does not currently exist (0 files).
                for item in files:
                    rel_f = item["relpath"]
                    # Relpath validation (no traversal / colon / backslash).
                    if not rel_f or "\\" in rel_f or ":" in rel_f or rel_f.startswith("/") or ".." in rel_f.split("/"):
                        raise RuntimeError("收集到的相对路径格式不合法，中止备份")
                    if any(is_protected_dirname(seg) for seg in rel_f.split("/")):
                        raise RuntimeError("收集到的相对路径包含反作弊目录段，中止备份")

                    src = troot / Path(rel_f)
                    dst = dest_target_root / Path(rel_f)
                    st_src_before = src.lstat()
                    if _is_reparse_stat(st_src_before) or st_src_before.st_nlink != 1 or not stat_module.S_ISREG(st_src_before.st_mode):
                        # Became a link between listing and copy: abort backup to be safe.
                        raise RuntimeError("待备份源文件在备份前变成了符号链接或特殊文件，中止备份")

                    if st_src_before.st_size != item["size_bytes"] or st_src_before.st_mtime_ns != item["modified"]:
                        raise RuntimeError("源文件在预览后发生变化，请重新预览")
                    sha_src_before = compute_sha256(src)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(str(src), str(dst))

                    # Two-way hash verification: re-hash source AFTER copy AND hash destination copy.
                    st_src_after = src.lstat()
                    if (not os.path.samestat(st_src_before, st_src_after) or st_src_after.st_nlink != 1
                            or _is_reparse_stat(st_src_after) or st_src_after.st_size != st_src_before.st_size
                            or st_src_after.st_mtime_ns != st_src_before.st_mtime_ns):
                        raise RuntimeError("备份期间源文件状态发生变化，请重新预览")
                    sha_src_after = compute_sha256(src)
                    sha_dst = compute_sha256(dst)
                    if sha_src_before != sha_src_after or sha_src_before != sha_dst:
                        raise RuntimeError("文件备份过程中源文件发生变化或副本哈希不一致，中止备份（未进入删除）")

                    backed_files.append({
                        "relpath": rel_f,
                        "size_bytes": int(st_src_before.st_size),
                        "sha256": sha_src_before,
                    })
                    backed_bytes += int(st_src_before.st_size)
                    events.append({"time_utc": _utc_now_iso(), "event": "file_verified", "target_key": st["target_key"], "relpath": rel_f})
            else:
                # Scan encountered errors/truncation or root link: NEVER allow deletion from this target.
                events.append({"time_utc": _utc_now_iso(), "event": "target_scan_not_clean_ok", "target_key": st["target_key"], "scan_status": target_status})

            manifest_targets.append({
                "target_key": st["target_key"],
                "target_rel_posix": rel_root,
                "target_root": st["target_root"],
                "scan_status": "ok" if target_status in ("ok", "not_found") else target_status,
                "files": backed_files,
                "subdirs": list(meta.get("subdirs") or []),
                "backed_up_bytes": backed_bytes,
                "skipped_links": int(meta.get("skipped_links") or 0),
                "skipped_protected": int(meta.get("skipped_protected") or 0),
            })
            total_files += len(backed_files)
            total_bytes += backed_bytes

        # If any target could not be cleanly enumerated, refuse to issue verified manifest so cleaner never runs.
        non_ok_targets = [t["target_key"] for t in manifest_targets if t["scan_status"] != "ok"]
        if non_ok_targets:
            events.append({"time_utc": _utc_now_iso(), "event": "backup_aborted_untrusted_scan", "targets": non_ok_targets})
            return {
                "ok": False,
                "status": "backup_failed",
                "backup_root": str(backup_root),
                "manifest": None,
                "error": "部分缓存目录在备份时状态为 skipped_link/partial/truncated，已中止备份，未写入 verified manifest，未删除任何源文件。",
                "events": events,
            }

        manifest = {
            "schema_version": "m1.manifest.v1",
            "status": "verified",
            "created_at_utc": _utc_now_iso(),
            "skill_version": SKILL_VERSION,
            "local_appdata": str(la_root),
            "groups": norm_groups,
            "backup_root": str(backup_root),
            "targets": manifest_targets,
            "total_files": total_files,
            "total_bytes": total_bytes,
        }
        _write_manifest_once(backup_root / "manifest.json", manifest)
        events.append({
            "time_utc": _utc_now_iso(),
            "event": "manifest_written",
            "status": "verified",
            "total_files": total_files,
            "total_bytes": total_bytes,
        })

        return {
            "ok": True,
            "status": "verified",
            "backup_root": str(backup_root),
            "manifest": manifest,
            "error": None,
            "events": events,
        }
    except (OSError, RuntimeError, ValueError, safety.ValidationError) as exc:
        msg = str(exc) if isinstance(exc, RuntimeError) else f"{type(exc).__name__}：备份文件系统操作失败"
        events.append({"time_utc": _utc_now_iso(), "event": "backup_failed", "reason_type": type(exc).__name__})
        return {
            "ok": False,
            "status": "backup_failed",
            "backup_root": str(backup_root) if backup_root is not None else None,
            "manifest": None,
            "error": f"备份校验未通过，已中止在删除前（源缓存文件未被删除）：{msg}",
            "events": events,
        }
