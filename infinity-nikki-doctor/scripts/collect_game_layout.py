"""Read-only inspection of game-private cache metadata (existence/size/mtime only).

Strictly obeys feasibility report §4.2 & §6.4:
- NEVER modifies PSOVersion.ini, PaperBin, or *.upipelinecache.
- NEVER sets read-only attributes.
- Does NOT read PSOVersion.ini contents; only stat metadata is reported.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.collect_shader_cache import scan_directory_readonly
from scripts.validate import is_protected_dirname, is_protected_path


def _iso_utc(ts: float | None) -> str | None:
    if ts is None:
        return None
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OSError, OverflowError):
        return None


def _file_meta_lstat(path: Path) -> dict[str, Any]:
    if not path.exists() and not path.is_symlink():
        return {"exists": False, "size_bytes": None, "mtime_utc": None, "is_link": False}
    try:
        st = path.lstat()
        return {
            "exists": True,
            "size_bytes": st.st_size if os.path.isfile(path) and not path.is_symlink() else (st.st_size if not path.is_symlink() else None),
            "mtime_utc": _iso_utc(st.st_mtime),
            "is_link": path.is_symlink(),
        }
    except OSError:
        return {"exists": True, "size_bytes": None, "mtime_utc": None, "is_link": False, "stat_error": True}


def inspect_game_layout(
    install_dir: str | None,
    local_appdata: str | None = None,
) -> dict[str, Any]:
    """Inspect Saved directories and private cache file/directory metadata read-only."""
    note = "仅展示存在性、体积与修改时间元数据；未读取配置文件内容，未做任何修改、删除或只读属性变更"
    if not install_dir:
        return {
            "available": False,
            "reason": "未定位到游戏安装目录，跳过游戏私有缓存元数据检查",
            "x6game_dir": None,
            "saved_dirs": [],
            "read_only_metadata_only": True,
            "note": note,
        }

    la = local_appdata or os.environ.get("LOCALAPPDATA") or ""
    base = Path(install_dir)
    if base.name.lower() == "x6game":
        x6_dir = base
    elif (base / "X6Game").is_dir():
        x6_dir = base / "X6Game"
    elif (base / "InfinityNikki" / "X6Game").is_dir():
        # Official launcher root passed in: <launcher>/InfinityNikki/X6Game
        x6_dir = base / "InfinityNikki" / "X6Game"
    else:
        x6_dir = base / "X6Game"

    candidates: list[tuple[str, Path]] = []
    if x6_dir.is_dir() and not is_protected_path(x6_dir)[0]:
        candidates.append(("游戏安装目录下 X6Game\\Saved", x6_dir / "Saved"))
    if la:
        candidates.append(("用户 LocalAppData 下 X6Game\\Saved", Path(la) / "X6Game" / "Saved"))

    seen = set()
    saved_entries: list[dict[str, Any]] = []

    for label, saved_dir in candidates:
        norm = os.path.normcase(os.path.normpath(str(saved_dir)))
        if norm in seen or is_protected_path(saved_dir)[0]:
            continue
        seen.add(norm)
        try:
            exists = saved_dir.is_dir() and not saved_dir.is_symlink()
        except OSError:
            exists = False
        if not exists:
            continue

        pso_path = saved_dir / "PSOVersion.ini"
        pso_meta = _file_meta_lstat(pso_path) if not is_protected_dirname(pso_path.name) else {"exists": False}

        paper_dir = saved_dir / "PaperBin"
        paper_stats = scan_directory_readonly(paper_dir)

        upipeline_files: list[dict[str, Any]] = []
        try:
            with os.scandir(saved_dir) as entries:
                for entry in entries:
                    if is_protected_dirname(entry.name):
                        continue
                    if not entry.name.lower().endswith(".upipelinecache"):
                        continue
                    try:
                        if entry.is_symlink():
                            continue
                        st = entry.stat(follow_symlinks=False)
                        if os.path.isfile(entry.path):
                            upipeline_files.append({
                                "name": entry.name,
                                "size_bytes": st.st_size,
                                "mtime_utc": _iso_utc(st.st_mtime),
                            })
                    except OSError:
                        continue
        except (PermissionError, OSError):
            pass

        upipeline_files.sort(key=lambda x: x["name"])

        saved_entries.append({
            "location_label": label,
            "path": str(saved_dir),
            "PSOVersion_ini": pso_meta,
            "PaperBin": {
                "exists": paper_stats["exists"],
                "file_count": paper_stats["file_count"],
                "total_bytes": paper_stats["total_bytes"],
                "total_mb": round(paper_stats["total_bytes"] / (1024 ** 2), 2),
                "latest_mtime_utc": paper_stats["latest_mtime_utc"],
                "status": paper_stats["status"],
            },
            "upipelinecache_files": upipeline_files,
            "upipelinecache_count": len(upipeline_files),
            "upipelinecache_total_bytes": sum(f["size_bytes"] or 0 for f in upipeline_files),
        })

    return {
        "available": True,
        "x6game_dir": str(x6_dir) if x6_dir.is_dir() else None,
        "saved_dirs": saved_entries,
        "saved_dirs_found": len(saved_entries),
        "read_only_metadata_only": True,
        "note": note,
    }
