"""Bounded game path discovery and storage/ASCII inspection.

Never performs full-disk or recursive home/Downloads/Desktop searches.
Only probes fixed, well-known directory names via is_dir() checks.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from scripts.collect_win_cim import as_list
from scripts.validate import is_protected_path, validate_game_path

MIN_FREE_SPACE_GB = 60.0
BYTES_PER_GIB = 1024 ** 3

_GAME_FOLDER_NAMES = ("Infinity Nikki", "InfinityNikki")
_RELATIVE_UNDER_DRIVE = (
    "Infinity Nikki",
    "InfinityNikki",
    "InfinityNikki Launcher/InfinityNikki",
    "InfinityNikkiGlobal Launcher/InfinityNikki",
    "Games/Infinity Nikki",
    "Games/InfinityNikki",
    "Games/InfinityNikki Launcher/InfinityNikki",
    "Games/InfinityNikkiGlobal Launcher/InfinityNikki",
)


def parse_libraryfolders_vdf(text: str) -> list[str]:
    """Parse Steam libraryfolders.vdf for library root paths (handles escaped backslashes)."""
    if not text:
        return []
    paths: list[str] = []
    for m in re.finditer(r'"path"\s+"((?:[^"\\]|\\.)*)"', text, flags=re.IGNORECASE):
        raw = m.group(1)
        unescaped = raw.replace("\\\\", "\\")
        unescaped = unescaped.replace("\\/", "/").strip()
        if unescaped:
            paths.append(unescaped)
    return paths


def _dedup_paths(paths: list[str]) -> list[str]:
    seen = set()
    result = []
    for p in paths:
        if not p or not str(p).strip():
            continue
        norm = os.path.normcase(os.path.normpath(str(p)))
        if norm not in seen:
            seen.add(norm)
            result.append(str(Path(p)))
    return result


def collect_steam_libraries(raw_blocks: dict | None) -> list[str]:
    """Collect Steam library roots from registry hint and default install roots (read-only)."""
    raw = raw_blocks or {}
    steam_roots: list[Path] = []

    steam_hint = raw.get("steam_install")
    if isinstance(steam_hint, str) and steam_hint.strip():
        steam_roots.append(Path(steam_hint.strip()))

    for env_key in ("ProgramFiles(x86)", "ProgramFiles"):
        base = os.environ.get(env_key)
        if base:
            steam_roots.append(Path(base) / "Steam")

    libraries: list[str] = []
    for root in steam_roots:
        try:
            if not root.is_dir() or is_protected_path(root)[0]:
                continue
            libraries.append(str(root.resolve()))
            vdf = root / "steamapps" / "libraryfolders.vdf"
            if vdf.is_file() and not is_protected_path(vdf)[0]:
                if vdf.stat().st_size <= 2 * 1024 * 1024:
                    text = vdf.read_text(encoding="utf-8", errors="replace")
                    libraries.extend(parse_libraryfolders_vdf(text))
        except (OSError, RuntimeError):
            continue

    return _dedup_paths(libraries)


def _find_game_root_in_dir(candidate: Path) -> Path | None:
    """Return normalized install root containing X6Game, handling launcher nesting.

    Supported shapes (bounded checks only, never recursive search):
      - <install_dir>/X6Game
      - <install_dir> passed directly as .../X6Game (returns parent install root)
      - <launcher_root>/InfinityNikki/X6Game (official InfinityNikki Launcher layout)
      - <parent>/InfinityNikki Launcher/InfinityNikki/X6Game
    """
    try:
        if not candidate.is_dir() or is_protected_path(candidate)[0]:
            return None
        resolved = candidate.resolve()
        if (resolved / "X6Game").is_dir():
            return resolved
        if resolved.name.lower() == "x6game" and resolved.parent.is_dir():
            return resolved.parent
        nested_game = resolved / "InfinityNikki"
        if nested_game.name and (nested_game / "X6Game").is_dir() and not is_protected_path(nested_game)[0]:
            return nested_game.resolve()
        launcher_dir = resolved / "InfinityNikki Launcher"
        if (launcher_dir / "InfinityNikki" / "X6Game").is_dir():
            nested_launcher_game = (launcher_dir / "InfinityNikki").resolve()
            if not is_protected_path(nested_launcher_game)[0]:
                return nested_launcher_game
        launcher_global = resolved / "InfinityNikkiGlobal Launcher"
        if (launcher_global / "InfinityNikki" / "X6Game").is_dir():
            nested_global_game = (launcher_global / "InfinityNikki").resolve()
            if not is_protected_path(nested_global_game)[0]:
                return nested_global_game
    except OSError:
        return None
    return None


def discover_game_path(
    explicit_path: str | None = None,
    raw_blocks: dict | None = None,
    local_appdata: str | None = None,
) -> dict[str, Any]:
    """Discover game install root via explicit arg, Steam libraries, or bounded launcher/drive candidates."""
    raw = raw_blocks or {}
    steam_libraries = collect_steam_libraries(raw)
    notes: list[str] = []

    if explicit_path:
        validated = validate_game_path(explicit_path)
        normalized = _find_game_root_in_dir(validated)
        install_dir = normalized or validated
        x6 = install_dir / "X6Game"
        if normalized and normalized != validated:
            notes.append("检测到官方启动器嵌套目录形态，已将安装根自动归一到包含 X6Game 的目录")
        else:
            notes.append("使用用户通过 --game-path 指定的安装目录")
        if not x6.is_dir():
            notes.append("提示：该目录下未直接找到 X6Game 子目录，请确认传入的是游戏安装根目录")
        return {
            "found": True,
            "source": "explicit",
            "install_dir": str(install_dir),
            "x6game_dir": str(x6) if x6.is_dir() else None,
            "steam_libraries": steam_libraries,
            "notes": notes,
        }

    # 1) Steam library common directories (fixed candidate names only).
    for lib in steam_libraries:
        common = Path(lib) / "steamapps" / "common"
        for folder_name in _GAME_FOLDER_NAMES:
            found = _find_game_root_in_dir(common / folder_name)
            if found:
                notes.append(f"通过 Steam 库目录定位到游戏：{common}")
                return {
                    "found": True,
                    "source": "steam",
                    "install_dir": str(found),
                    "x6game_dir": str(found / "X6Game"),
                    "steam_libraries": steam_libraries,
                    "notes": notes,
                }

    # 2) Bounded fixed-name candidates at root/Games of local fixed drives (from Win32_LogicalDisk).
    drive_roots: list[Path] = []
    for ld in as_list(raw.get("logical_disks")):
        dev_id = str(ld.get("DeviceID") or "").strip()
        if re.match(r"^[A-Za-z]:$", dev_id):
            drive_roots.append(Path(dev_id + "\\"))

    for drive_root in drive_roots:
        for rel in _RELATIVE_UNDER_DRIVE:
            candidate = drive_root / rel
            found = _find_game_root_in_dir(candidate)
            if found:
                notes.append(f"通过固定候选目录名在本地固定磁盘定位到游戏：{drive_root}")
                return {
                    "found": True,
                    "source": "candidate",
                    "install_dir": str(found),
                    "x6game_dir": str(found / "X6Game"),
                    "steam_libraries": steam_libraries,
                    "notes": notes,
                }

    notes.append("未在 Steam 库及常见固定目录候选中定位到游戏；如需精确检查请使用 --game-path 指定安装目录（未进行全盘扫描）")
    return {
        "found": False,
        "source": None,
        "install_dir": None,
        "x6game_dir": None,
        "steam_libraries": steam_libraries,
        "notes": notes,
    }


def _analyze_path_string(path_str: str) -> dict[str, Any]:
    is_ascii = path_str.isascii()
    non_ascii_chars = [c for c in path_str if ord(c) > 127]
    cjk_count = sum(1 for c in non_ascii_chars if "\u4e00" <= c <= "\u9fff")
    allowed_ascii = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:/\\._-() ")
    special_chars = sorted({c for c in path_str if c not in allowed_ascii})
    return {
        "is_ascii": is_ascii,
        "non_ascii_count": len(non_ascii_chars),
        "cjk_char_count": cjk_count,
        "special_chars_found": special_chars,
    }


def _detect_media_type(drive_letter: str | None, raw: dict) -> str:
    """Return SSD / HDD / mixed / unknown for the volume's backing physical disk(s)."""
    if not drive_letter:
        return "unknown"
    letter = drive_letter.rstrip(":\\").upper()
    disk_numbers: list[str] = []
    for part in as_list(raw.get("partitions")):
        dl = str(part.get("DriveLetter") or "").upper()
        if dl == letter and part.get("DiskNumber") is not None:
            disk_numbers.append(str(part.get("DiskNumber")))

    if not disk_numbers:
        return "unknown"

    media_types: set[str] = set()
    for pd in as_list(raw.get("physical_disks")):
        if str(pd.get("DeviceId")) in disk_numbers:
            mt = pd.get("MediaType")
            if isinstance(mt, str):
                low = mt.strip().lower()
                if low == "ssd":
                    media_types.add("SSD")
                elif low == "hdd":
                    media_types.add("HDD")
            else:
                try:
                    n = int(mt)
                    if n == 4:
                        media_types.add("SSD")
                    elif n == 3:
                        media_types.add("HDD")
                except (TypeError, ValueError):
                    pass

    if not media_types:
        return "unknown"
    if len(media_types) == 1:
        return next(iter(media_types))
    return "mixed"


def inspect_path_and_storage(install_dir: str | None, raw_blocks: dict | None) -> dict[str, Any]:
    """Inspect path ASCII compliance and target drive free space / media type."""
    raw = raw_blocks or {}
    if not install_dir:
        return {
            "install_dir": None,
            "path_analysis": None,
            "drive": None,
            "total_gb": None,
            "free_gb": None,
            "min_recommended_free_gb": MIN_FREE_SPACE_GB,
            "meets_60gb_recommendation": None,
            "media_type": "unknown",
            "reason": "未定位到游戏安装目录，无法检查游戏所在盘的空间与介质",
        }

    p = Path(install_dir)
    path_str = str(p)
    drive_root = p.anchor  # e.g. 'D:\\'
    drive_letter = drive_root.rstrip("\\") if drive_root else None  # e.g. 'D:'

    total_bytes = None
    free_bytes = None
    file_system = None
    for ld in as_list(raw.get("logical_disks")):
        if str(ld.get("DeviceID") or "").upper() == (drive_letter or "").upper():
            try:
                total_bytes = int(ld.get("Size")) if ld.get("Size") is not None else None
            except (TypeError, ValueError):
                total_bytes = None
            try:
                free_bytes = int(ld.get("FreeSpace")) if ld.get("FreeSpace") is not None else None
            except (TypeError, ValueError):
                free_bytes = None
            file_system = ld.get("FileSystem")
            break

    # Fallback to volumes list if logical_disks lacked this drive.
    if free_bytes is None and drive_letter:
        dl_single = drive_letter.rstrip(":")
        for vol in as_list(raw.get("volumes")):
            if str(vol.get("DriveLetter") or "").upper() == dl_single.upper():
                try:
                    total_bytes = int(vol.get("Size")) if vol.get("Size") is not None else total_bytes
                    free_bytes = int(vol.get("SizeRemaining")) if vol.get("SizeRemaining") is not None else free_bytes
                except (TypeError, ValueError):
                    pass
                file_system = file_system or vol.get("FileSystemType")
                break

    free_gb = round(free_bytes / BYTES_PER_GIB, 2) if free_bytes is not None else None
    total_gb = round(total_bytes / BYTES_PER_GIB, 2) if total_bytes is not None else None
    meets_60 = (free_bytes >= int(MIN_FREE_SPACE_GB * BYTES_PER_GIB)) if free_bytes is not None else None
    media_type = _detect_media_type(drive_letter, raw)

    return {
        "install_dir": path_str,
        "path_analysis": _analyze_path_string(path_str),
        "drive": drive_letter,
        "file_system": file_system,
        "total_gb": total_gb,
        "free_gb": free_gb,
        "free_bytes": free_bytes,
        "min_recommended_free_gb": MIN_FREE_SPACE_GB,
        "meets_60gb_recommendation": meets_60,
        "media_type": media_type,
        "unit_note": "报告中 GB 按 1024³ 字节（GiB）口径计算",
        "reason": None if free_bytes is not None else "未能读取该盘的可用空间数据",
    }
