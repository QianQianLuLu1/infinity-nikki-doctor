"""Bounded read-only collection of UE .log/.txt windows, CrashContext XML, and dump metadata.

I/O boundary rules (audited by static AST tests):
- Opens files ONLY in read-binary mode ("rb") and ONLY for:
  * regular non-link `.log` / `.txt` files inside fixed Saved\\Logs, Saved\\Crashes, or validated extra dir
  * files named exactly `CrashContext.runtime-xml`
- NEVER opens any `.ini` file (PSOVersion.ini is never even lstat-touched beyond directory listing
  and is filtered out by exact filename before any file open).
- NEVER opens `.dmp` files: only `lstat` metadata (size, mtime) is recorded.
- Skips symlinks, Junctions/Reparse Points, and any anti-cheat-named directory or file.
- Enforces file-count, per-file window, total byte, and wall-clock time budgets.
"""

from __future__ import annotations

import os
import stat as stat_module
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.validate import is_protected_dirname, is_protected_path

_REPARSE_POINT_FLAG = 0x400
DEFAULT_MAX_LOG_FILES = 16
DEFAULT_MAX_CRASH_DIRS = 12
DEFAULT_HEAD_BYTES = 64 * 1024
DEFAULT_TAIL_BYTES = 512 * 1024
DEFAULT_TOTAL_BYTE_BUDGET = 8 * 1024 * 1024
DEFAULT_TIME_BUDGET_SEC = 5.0
MAX_CONTEXT_XML_BYTES = 512 * 1024
MAX_CRASH_LOGS_PER_DIR = 1


def _iso_utc(ts: float) -> str:
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OSError, OverflowError):
        return ""


def _lstat_plain_file(p: Path) -> os.stat_result | None:
    """Return lstat result iff p is a regular non-symlink/non-reparse file; else None."""
    try:
        st = p.lstat()
    except OSError:
        return None
    attrs = getattr(st, "st_file_attributes", 0) or 0
    if attrs & _REPARSE_POINT_FLAG or stat_module.S_ISLNK(st.st_mode):
        return None
    if not stat_module.S_ISREG(st.st_mode):
        return None
    return st


def _read_bounded_bytes(p: Path, size_bytes: int, head_bytes: int, tail_bytes: int) -> tuple[bytes, bytes, bool]:
    """Read non-overlapping [0, head_n) and [tail_start, size) byte windows of file."""
    head_n = min(size_bytes, head_bytes)
    tail_start = max(head_n, size_bytes - tail_bytes)
    tail_n = max(0, size_bytes - tail_start)
    noncontiguous = tail_start > head_n

    head = b""
    tail = b""
    with open(p, mode="rb") as fh:
        if head_n > 0:
            head = fh.read(head_n)
        if tail_n > 0:
            fh.seek(tail_start)
            tail = fh.read(tail_n)
    return head, tail, noncontiguous


def _scan_flat_files(
    folder: Path,
    suffixes: tuple[str, ...],
    exact_names: tuple[str, ...] = (),
    skip_exact_names: tuple[str, ...] = ("psoverson.ini",),
    stats: dict[str, Any] | None = None,
) -> list[tuple[Path, os.stat_result]]:
    """Non-recursively list matching plain files inside one directory with OSError accounting."""
    found: list[tuple[Path, os.stat_result]] = []
    try:
        with os.scandir(folder) as it:
            for entry in it:
                name = entry.name
                low = name.lower()
                if is_protected_dirname(low):
                    if stats is not None:
                        stats["skipped_protected"] += 1
                    continue
                if low.endswith(".ini") and stats is not None:
                    stats["skipped_ini_never_read"] += 1
                if low in skip_exact_names or is_protected_path(entry.path)[0]:
                    continue
                is_match = any(low.endswith(sfx) for sfx in suffixes) or low in exact_names
                if not is_match:
                    continue
                ep = Path(entry.path)
                st = _lstat_plain_file(ep)
                if st is None:
                    try:
                        st_raw = ep.lstat()
                        a2 = getattr(st_raw, "st_file_attributes", 0) or 0
                        if a2 & _REPARSE_POINT_FLAG or stat_module.S_ISLNK(st_raw.st_mode) or ep.is_symlink():
                            if stats is not None:
                                stats["skipped_links"] += 1
                    except OSError:
                        if stats is not None:
                            stats["errors_count"] += 1
                    continue
                found.append((ep, st))
    except OSError:
        if stats is not None:
            stats["errors_count"] += 1
    found.sort(key=lambda pair: pair[1].st_mtime, reverse=True)
    return found


def _list_plain_subdirs(root: Path, stats: dict[str, Any] | None = None) -> list[tuple[Path, float]]:
    subdirs: list[tuple[Path, float]] = []
    try:
        with os.scandir(root) as it:
            for entry in it:
                if is_protected_dirname(entry.name) or is_protected_path(entry.path)[0]:
                    if stats is not None and is_protected_dirname(entry.name):
                        stats["skipped_protected"] += 1
                    continue
                try:
                    if entry.is_symlink():
                        if stats is not None:
                            stats["skipped_links"] += 1
                        continue
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    if stats is not None:
                        stats["errors_count"] += 1
                    continue
                attrs = getattr(st, "st_file_attributes", 0) or 0
                if attrs & _REPARSE_POINT_FLAG or stat_module.S_ISLNK(st.st_mode):
                    if stats is not None:
                        stats["skipped_links"] += 1
                    continue
                if stat_module.S_ISDIR(st.st_mode):
                    subdirs.append((Path(entry.path), st.st_mtime))
    except OSError:
        if stats is not None:
            stats["errors_count"] += 1
    subdirs.sort(key=lambda item: item[1], reverse=True)
    return subdirs


def collect_log_sources(
    install_dir: str | None = None,
    local_appdata: str | None = None,
    extra_log_dir: str | None = None,
    max_log_files: int = DEFAULT_MAX_LOG_FILES,
    max_crash_dirs: int = DEFAULT_MAX_CRASH_DIRS,
    head_bytes: int = DEFAULT_HEAD_BYTES,
    tail_bytes: int = DEFAULT_TAIL_BYTES,
    total_byte_budget: int = DEFAULT_TOTAL_BYTE_BUDGET,
    time_budget_sec: float = DEFAULT_TIME_BUDGET_SEC,
) -> dict[str, Any]:
    """Collect bounded raw windows + XML bytes + dump metadata for the pure parsers."""
    start = time.monotonic()
    result: dict[str, Any] = {
        "status": "ok",
        "logs": [],
        "contexts": [],
        "dumps": [],
        "stats": {
            "candidate_log_files": 0,
            "logs_read": 0,
            "crash_dirs_scanned": 0,
            "context_files_read": 0,
            "dump_files_meta_count": 0,
            "bytes_read": 0,
            "skipped_links": 0,
            "skipped_protected": 0,
            "skipped_ini_never_read": 0,
            "skipped_oversize_context": 0,
            "errors_count": 0,
            "truncated_by_budget": False,
        },
        "elapsed_ms": 0,
        "error_note": None,
    }

    log_dir_candidates: list[tuple[Path, str]] = []
    crash_roots: list[Path] = []

    if install_dir and not is_protected_path(install_dir)[0]:
        p_x6_saved = Path(install_dir) / "X6Game" / "Saved"
        log_dir_candidates.append((p_x6_saved / "Logs", "install_saved_logs"))
        crash_roots.append(p_x6_saved / "Crashes")

    la = local_appdata if local_appdata is not None else os.environ.get("LOCALAPPDATA", "")
    if la and not is_protected_path(la)[0]:
        p_la_saved = Path(la) / "X6Game" / "Saved"
        log_dir_candidates.append((p_la_saved / "Logs", "local_saved_logs"))
        crash_roots.append(p_la_saved / "Crashes")

    if extra_log_dir and not is_protected_path(extra_log_dir)[0]:
        ep = Path(extra_log_dir)
        log_dir_candidates.append((ep, "explicit_log_dir"))
        # Convenience: if user points --log-path at a Saved folder, also include its Logs child.
        nested_logs = ep / "Logs"
        try:
            if ep.name.lower() != "logs" and nested_logs.is_dir() and not is_reparse_dir(nested_logs):
                log_dir_candidates.append((nested_logs, "explicit_log_dir"))
        except OSError:
            pass

    candidate_logs: list[tuple[Path, os.stat_result, str]] = []
    seen_log_keys: set[str] = set()
    dirs_existed = 0

    for folder, kind in log_dir_candidates:
        try:
            if folder.is_symlink() or is_reparse_dir(folder):
                result["stats"]["skipped_links"] += 1
                continue
            if not folder.is_dir():
                continue
            dirs_existed += 1
        except OSError:
            result["stats"]["errors_count"] += 1
            continue

        # Count skipped links/inis for audit transparency via lightweight listing is already
        # done inside _scan_flat_files (which never opens skipped files).
        for fp, st in _scan_flat_files(folder, (".log", ".txt"), stats=result["stats"]):
            key = os.path.normcase(os.path.normpath(str(fp)))
            if key in seen_log_keys:
                continue
            seen_log_keys.add(key)
            candidate_logs.append((fp, st, kind))

    # Crash subdirectories (bounded, newest mtime first)
    crash_dirs_all: list[tuple[Path, float]] = []
    seen_cd: set[str] = set()
    for cr in crash_roots:
        try:
            if not cr.is_dir() or cr.is_symlink() or is_reparse_dir(cr):
                continue
            dirs_existed += 1
        except OSError:
            continue
        for sp, mt in _list_plain_subdirs(cr, stats=result["stats"]):
            k = os.path.normcase(os.path.normpath(str(sp)))
            if k not in seen_cd:
                seen_cd.add(k)
                crash_dirs_all.append((sp, mt))

    crash_dirs_all.sort(key=lambda item: item[1], reverse=True)
    selected_crash_dirs = crash_dirs_all[:max_crash_dirs]
    result["stats"]["crash_dirs_scanned"] = len(selected_crash_dirs)

    context_candidates: list[tuple[Path, os.stat_result]] = []
    seen_ctx: set[str] = set()

    for cdir, _mt in selected_crash_dirs:
        # Dump files: metadata only (lstat), NEVER opened.
        for dp, st in _scan_flat_files(cdir, (".dmp",), stats=result["stats"]):
            result["dumps"].append({
                "path": str(dp),
                "size_bytes": st.st_size,
                "mtime_utc": _iso_utc(st.st_mtime),
            })
        # CrashContext.runtime-xml (bounded size, non-link, exact filename).
        for cp, st in _scan_flat_files(cdir, (), ("crashcontext.runtime-xml",), stats=result["stats"]):
            if st.st_size > MAX_CONTEXT_XML_BYTES:
                result["stats"]["skipped_oversize_context"] += 1
                continue
            key = os.path.normcase(os.path.normpath(str(cp)))
            if key not in seen_ctx:
                seen_ctx.add(key)
                context_candidates.append((cp, st))
        # Crash-time log copy inside crash folder (newest log only, subject to global cap).
        for lp, st in _scan_flat_files(cdir, (".log", ".txt"), stats=result["stats"])[:MAX_CRASH_LOGS_PER_DIR]:
            key = os.path.normcase(os.path.normpath(str(lp)))
            if key not in seen_log_keys:
                seen_log_keys.add(key)
                candidate_logs.append((lp, st, "crash_folder_log"))

    # Global log cap by newest mtime across all candidates.
    candidate_logs.sort(key=lambda item: item[1].st_mtime, reverse=True)
    result["stats"]["candidate_log_files"] = len(candidate_logs)
    selected_logs = candidate_logs[:max_log_files]

    bytes_read = 0
    logs_read = 0
    context_read = 0
    budget_hit = False

    for fp, st, kind in selected_logs:
        if (time.monotonic() - start) >= time_budget_sec:
            budget_hit = True
            break
        est_window = min(st.st_size, head_bytes + tail_bytes)
        if logs_read >= 1 and (bytes_read + est_window) > total_byte_budget:
            budget_hit = True
            break
        try:
            head, tail, noncontiguous = _read_bounded_bytes(fp, st.st_size, head_bytes, tail_bytes)
            n_read = len(head) + len(tail)
            bytes_read += n_read
            result["logs"].append({
                "path": str(fp),
                "source_kind": kind,
                "size_bytes": st.st_size,
                "mtime_utc": _iso_utc(st.st_mtime),
                "head_raw": head,
                "tail_raw": tail,
                "window_noncontiguous": noncontiguous,
            })
            logs_read += 1
        except OSError:
            result["stats"]["errors_count"] += 1
            continue

    for cp, st in context_candidates:
        if (time.monotonic() - start) >= time_budget_sec:
            budget_hit = True
            break
        if (bytes_read + st.st_size) > total_byte_budget:
            budget_hit = True
            break
        try:
            with open(cp, mode="rb") as fh:
                raw = fh.read(MAX_CONTEXT_XML_BYTES)
            bytes_read += len(raw)
            result["contexts"].append({
                "path": str(cp),
                "mtime_utc": _iso_utc(st.st_mtime),
                "xml_raw": raw,
            })
            context_read += 1
        except OSError:
            result["stats"]["errors_count"] += 1
            continue

    result["dumps"].sort(key=lambda d: d.get("mtime_utc") or "", reverse=True)
    result["stats"]["logs_read"] = logs_read
    result["stats"]["context_files_read"] = context_read
    result["stats"]["dump_files_meta_count"] = len(result["dumps"])
    result["stats"]["bytes_read"] = bytes_read
    result["stats"]["truncated_by_budget"] = budget_hit

    if budget_hit or result["stats"]["errors_count"] > 0:
        result["status"] = "partial"
        notes: list[str] = []
        if budget_hit:
            notes.append("触发时间或字节预算上限，日志窗口按策略截断（至少保证首份日志样本）")
        if result["stats"]["errors_count"] > 0:
            notes.append(f"部分目录/文件扫描遇到权限或 I/O 错误（errors_count={result['stats']['errors_count']}），扫描结果可能不完整")
        result["error_note"] = "；".join(notes)
    elif dirs_existed == 0 and logs_read == 0 and context_read == 0 and not result["dumps"]:
        result["status"] = "not_found"
    else:
        result["status"] = "ok"

    result["elapsed_ms"] = int((time.monotonic() - start) * 1000)
    return result


def is_reparse_dir(path: Path) -> bool:
    """Read-only reparse attribute check for directories."""
    try:
        st = path.lstat()
    except OSError:
        return True
    attrs = getattr(st, "st_file_attributes", 0) or 0
    return bool(attrs & _REPARSE_POINT_FLAG) or path.is_symlink()
