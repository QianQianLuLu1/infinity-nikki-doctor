"""Bounded read-only scanner for Windows Error Reporting (WER) `Report.wer` files.

Scans ONLY the four standard WER roots (direct child report folders, never deep recursion):
  %ProgramData%\\Microsoft\\Windows\\WER\\ReportArchive
  %ProgramData%\\Microsoft\\Windows\\WER\\ReportQueue
  %LOCALAPPDATA%\\Microsoft\\Windows\\WER\\ReportArchive
  %LOCALAPPDATA%\\Microsoft\\Windows\\WER\\ReportQueue

- Never follows symlinks or reparse points; prunes anti-cheat named folders.
- Never modifies ACLs, never requests elevation; PermissionError degrades to `partial`.
- Size cap (default 256 KiB) and count/time budgets enforced; raw bytes returned for pure parser.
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
DEFAULT_MAX_DIRS = 300
DEFAULT_MAX_WER_BYTES = 256 * 1024
DEFAULT_TIME_BUDGET_SEC = 5.0


def _iso_utc(ts: float) -> str:
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OSError, OverflowError):
        return ""


def build_wer_roots(program_data: str | None = None, local_appdata: str | None = None) -> list[tuple[Path, str]]:
    pd = program_data if program_data is not None else os.environ.get("ProgramData", r"C:\ProgramData")
    la = local_appdata if local_appdata is not None else os.environ.get("LOCALAPPDATA", "")
    roots: list[tuple[Path, str]] = []
    if pd:
        base = Path(pd) / "Microsoft" / "Windows" / "WER"
        roots.append((base / "ReportArchive", "WER ReportArchive (系统公共目录)"))
        roots.append((base / "ReportQueue", "WER ReportQueue (系统公共目录)"))
    if la:
        base_la = Path(la) / "Microsoft" / "Windows" / "WER"
        roots.append((base_la / "ReportArchive", "WER ReportArchive (当前用户)"))
        roots.append((base_la / "ReportQueue", "WER ReportQueue (当前用户)"))
    return roots


def collect_wer_files(
    program_data: str | None = None,
    local_appdata: str | None = None,
    max_dirs: int = DEFAULT_MAX_DIRS,
    max_wer_bytes: int = DEFAULT_MAX_WER_BYTES,
    time_budget_sec: float = DEFAULT_TIME_BUDGET_SEC,
) -> dict[str, Any]:
    """Read recent Report.wer files read-only and return raw bytes + folder metadata."""
    start = time.monotonic()
    stats = {
        "roots_scanned": 0,
        "roots_missing": 0,
        "dirs_listed": 0,
        "reports_read": 0,
        "skipped_oversize": 0,
        "skipped_links": 0,
        "skipped_protected": 0,
        "permission_denied_count": 0,
        "errors_count": 0,
        "truncated_by_budget": False,
    }

    report_dirs: list[tuple[Path, float, str]] = []
    seen_dirs: set[str] = set()
    had_permission = False
    had_error = False

    for root, label in build_wer_roots(program_data=program_data, local_appdata=local_appdata):
        try:
            if not root.is_dir() or root.is_symlink():
                if not root.exists():
                    stats["roots_missing"] += 1
                else:
                    stats["skipped_links"] += 1
                continue
            st_root = root.lstat()
            if (getattr(st_root, "st_file_attributes", 0) or 0) & _REPARSE_POINT_FLAG:
                stats["skipped_links"] += 1
                continue
        except PermissionError:
            stats["permission_denied_count"] += 1
            had_permission = True
            continue
        except OSError:
            stats["errors_count"] += 1
            had_error = True
            continue

        stats["roots_scanned"] += 1
        try:
            with os.scandir(root) as it:
                for entry in it:
                    name = entry.name
                    if is_protected_dirname(name) or is_protected_path(entry.path)[0]:
                        stats["skipped_protected"] += 1
                        continue
                    try:
                        if entry.is_symlink():
                            stats["skipped_links"] += 1
                            continue
                        st = entry.stat(follow_symlinks=False)
                    except PermissionError:
                        stats["permission_denied_count"] += 1
                        had_permission = True
                        continue
                    except OSError:
                        stats["errors_count"] += 1
                        had_error = True
                        continue
                    attrs = getattr(st, "st_file_attributes", 0) or 0
                    if attrs & _REPARSE_POINT_FLAG or stat_module.S_ISLNK(st.st_mode):
                        stats["skipped_links"] += 1
                        continue
                    if not stat_module.S_ISDIR(st.st_mode):
                        continue
                    stats["dirs_listed"] += 1
                    key = os.path.normcase(os.path.normpath(str(entry.path)))
                    if key not in seen_dirs:
                        seen_dirs.add(key)
                        report_dirs.append((Path(entry.path), st.st_mtime, label))
        except PermissionError:
            stats["permission_denied_count"] += 1
            had_permission = True
        except OSError:
            stats["errors_count"] += 1
            had_error = True

    # Sort newest first; only open the newest max_dirs report folders.
    report_dirs.sort(key=lambda item: item[1], reverse=True)
    reports: list[dict[str, Any]] = []
    budget_hit = False

    for dpath, _mtime, label in report_dirs[:max_dirs]:
        if (time.monotonic() - start) >= time_budget_sec:
            budget_hit = True
            break
        wer_path = dpath / "Report.wer"
        try:
            st = wer_path.lstat()
        except FileNotFoundError:
            continue
        except PermissionError:
            stats["permission_denied_count"] += 1
            had_permission = True
            continue
        except OSError:
            stats["errors_count"] += 1
            had_error = True
            continue

        attrs = getattr(st, "st_file_attributes", 0) or 0
        if attrs & _REPARSE_POINT_FLAG or stat_module.S_ISLNK(st.st_mode) or not stat_module.S_ISREG(st.st_mode):
            stats["skipped_links"] += 1
            continue
        if st.st_size <= 0 or st.st_size > max_wer_bytes:
            stats["skipped_oversize"] += 1
            continue

        try:
            with open(wer_path, mode="rb") as fh:
                raw = fh.read(max_wer_bytes)
            reports.append({
                "path": str(wer_path),
                "dir_name": dpath.name,
                "mtime_utc": _iso_utc(st.st_mtime),
                "source_label": label,
                "raw": raw,
            })
            stats["reports_read"] += 1
        except PermissionError:
            stats["permission_denied_count"] += 1
            had_permission = True
        except OSError:
            stats["errors_count"] += 1
            had_error = True

    if budget_hit:
        stats["truncated_by_budget"] = True

    if budget_hit or had_permission or had_error:
        status = "partial"
    elif stats["roots_scanned"] == 0:
        status = "not_found"
    else:
        status = "ok"

    return {
        "status": status,
        "reports": reports,
        "stats": stats,
        "elapsed_ms": int((time.monotonic() - start) * 1000),
    }
