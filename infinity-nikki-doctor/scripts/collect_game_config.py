"""Read-only whitelisted `.ini` parsing for Infinity Nikki (M3/T3).

Reuse over reinvention: Python's stdlib `configparser` handles UE's simple
`Key=Value` ini dialect; we only add a strict key allowlist, bounded reads and
reparse-point refusal. No ini is ever written, no attribute is ever changed.

Boundary: reading `X6Game\\Saved\\PSOVersion.ini` was previously excluded on purpose.
Here it is *read-only*, only for the allowlisted keys, and values are echoed only when
they are explicitly whitelisted (never raw file lines). The community "set
PreCompiledPSOVersion=0 and mark read-only" hack is never applied or recommended.
"""

from __future__ import annotations

import configparser
import datetime as _dt
from pathlib import Path
from typing import Any

from scripts.validate import is_protected_path, is_reparse_or_link

MAX_INI_BYTES = 128 * 1024

PSOVERSION_KEYS: tuple[str, ...] = ("PreCompiledPSOVersion",)

GAME_USER_SETTINGS_KEYS: tuple[str, ...] = (
    "ResolutionSizeX",
    "ResolutionSizeY",
    "FullscreenMode",
    "LastConfirmedFullscreenMode",
    "bUseVSync",
    "FrameRateLimit",
    "sg.ResolutionQuality",
    "sg.AntiAliasingQuality",
    "sg.ShadowQuality",
    "sg.GlobalIlluminationQuality",
    "sg.ReflectionQuality",
    "sg.TextureQuality",
    "sg.EffectsQuality",
    "sg.FoliageQuality",
    "sg.ShadingQuality",
    "sg.ViewDistanceQuality",
    "sg.PostProcessQuality",
)

_LABELS = {
    "psoversion": "PSOVersion.ini",
    "user_settings": "Saved\\Config\\Windows\\GameUserSettings.ini",
    "user_engine_ini": "Saved\\Config\\Windows\\Engine.ini（玩家可编辑的引擎配置）",
}

# M4/T6: Engine.ini is where "画质/着色器优化偏方" land. We only read these keys, and only to
# detect that a custom override exists — never to recommend writing one.
ENGINE_INI_KEYS: tuple[str, ...] = (
    "r.ScreenPercentage",
    "r.Streaming.PoolSize",
    "r.Streaming.LimitPoolSizeToVRAM",
    "r.Streaming.MaxTempMemoryAllowed",
    "t.MaxFPS",
    "r.VSync",
    "r.AntiAliasingMethod",
    "r.Shadow.Virtual.Enable",
    "r.Lumen.ScreenProbeGather.DownsampleFactor",
)
ENGINE_INI_DEFAULTS: dict[str, str] = {
    "r.ScreenPercentage": "100",
    "t.MaxFPS": "0",
    "r.VSync": "0",
    "r.Streaming.LimitPoolSizeToVRAM": "0",
}
ENGINE_INI_AGGRESSIVE_SCREEN_PERCENTAGE = 50


def _mtime_iso(st) -> str | None:
    try:
        return _dt.datetime.fromtimestamp(st.st_mtime, tz=_dt.timezone.utc).isoformat(timespec="seconds")
    except (OSError, OverflowError, ValueError):
        return None


def _safe_meta(path: Path) -> dict[str, Any]:
    try:
        st = path.lstat()
    except OSError:
        return {"exists": False, "size_bytes": None, "mtime_utc": None, "status": "not_found"}
    return {"exists": True, "size_bytes": int(st.st_size), "mtime_utc": _mtime_iso(st), "status": "ok"}


def _read_bytes_bounded(path: Path, max_bytes: int = MAX_INI_BYTES) -> tuple[bytes | None, str]:
    """Read at most `max_bytes` of a regular non-link file as raw bytes; return (data, status)."""
    try:
        st = path.lstat()
    except OSError:
        return None, "not_found"
    if is_reparse_or_link(path):
        return None, "skipped_link"
    if st.st_size > max_bytes:
        return None, "skipped_oversize"
    try:
        with open(path, "rb") as fh:
            return fh.read(max_bytes), "ok"
    except OSError:
        return None, "read_error"


def decode_ini_bytes(raw: bytes) -> tuple[str, str]:
    """Decode ini bytes across UTF-8 / UTF-8-BOM / UTF-16 LE/BE (with or without BOM) / GBK."""
    if not raw:
        return "", "empty"
    if raw[:3] == b"\xef\xbb\xbf":
        try:
            return raw.decode("utf-8-sig"), "utf-8-sig"
        except UnicodeDecodeError:
            return raw.decode("utf-8-sig", errors="replace"), "utf-8-sig"
    if raw[:2] == b"\xff\xfe":
        return raw[2:].decode("utf-16-le", errors="replace"), "utf-16-le"
    if raw[:2] == b"\xfe\xff":
        return raw[2:].decode("utf-16-be", errors="replace"), "utf-16-be"
    probe = raw[:1024]
    if probe and probe.count(b"\x00") / len(probe) > 0.2:
        return raw.decode("utf-16-le", errors="replace"), "utf-16-le"
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("gb18030", errors="replace"), "gb18030"


def read_text_bounded(path: Path, max_bytes: int = MAX_INI_BYTES) -> tuple[str | None, str]:
    """Read at most `max_bytes` of a regular non-link file; return (text, status)."""
    raw, status = _read_bytes_bounded(path, max_bytes)
    if raw is None:
        return None, status
    text, _enc = decode_ini_bytes(raw)
    return text, status


def _empty_diagnostics(note: str = "") -> dict[str, Any]:
    return {
        "format": "unknown",
        "encoding": None,
        "scanned_key_count": 0,
        "whitelist_matched_count": 0,
        "sg_matched_count": 0,
        "sg_keys_observed": [],
        "read_note": note,
    }


def _build_ini_diagnostics(
    text: str | None,
    raw: bytes | None,
    status: str,
    values: dict[str, str],
) -> dict[str, Any]:
    if raw is not None and raw.startswith(b"_XYP_"):
        return {
            "format": "xyp_private_encoded",
            "encoding": "xyp_private",
            "scanned_key_count": 0,
            "whitelist_matched_count": 0,
            "sg_matched_count": 0,
            "sg_keys_observed": [],
            "read_note": (
                "该配置文件为游戏 _XYP_ 私有编码格式（非明文 INI，本机实测确认）；"
                "按合规红线本工具绝不逆向解密或修改该文件，因此无法从本地 ini 直接读取当前游戏内画质子项。"
                "可以在游戏的「设置 → 图像」中查看当前画质预设和各项设置。"
            ),
        }
    if text is None or status != "ok":
        notes = {
            "not_found": "未找到该配置文件（可能尚未启动过游戏或不在常规配置路径）。",
            "skipped_oversize": "文件体积超过 128 KB 安全上限，已按只读安全规则跳过。",
            "skipped_link": "配置路径为符号链接/Junction，已按只读安全规则拒绝跟随。",
            "read_error": "配置文件读取失败（系统拒绝或 IO 异常），不影响其余只读诊断。",
        }
        return _empty_diagnostics(notes.get(status, f"配置文件状态为 {status}，未解析键值。"))

    encoding = decode_ini_bytes(raw or b"")[1]
    scanned_keys: set[str] = set()
    sg_keys: list[str] = []
    seen_sg: set[str] = set()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith((";", "#", "[")) or "=" not in line:
            continue
        k = line.split("=", 1)[0].strip().lstrip("+.!-")
        if not k or len(k) > 64:
            continue
        scanned_keys.add(k.lower())
        if k.lower().startswith("sg.") and k not in seen_sg and all(ch.isalnum() or ch in "._" for ch in k):
            seen_sg.add(k)
            sg_keys.append(k)
            if len(sg_keys) >= 30:
                break
    sg_matched = sum(1 for k in values if k.lower().startswith("sg."))
    if values:
        note = (
            f"明文 INI（编码 {encoding}）共识别 {len(scanned_keys)} 个键，命中白名单 {len(values)} 个"
            f"（其中画质子项 sg.* 命中 {sg_matched} 个）。"
        )
    elif not text.strip():
        note = f"配置文件已读取（编码 {encoding}），但文件内容为空。"
    else:
        extra = f"；文件内出现但未纳入白名单的 sg.* 键名示例：{'、'.join(sg_keys[:8])}" if sg_keys else "（文件内未见标准 UE sg.* 画质键名）"
        note = f"明文 INI（编码 {encoding}）共识别 {len(scanned_keys)} 个键，白名单命中 0 个{extra}。"
    return {
        "format": "plain_ini",
        "encoding": encoding,
        "scanned_key_count": len(scanned_keys),
        "whitelist_matched_count": len(values),
        "sg_matched_count": sg_matched,
        "sg_keys_observed": sg_keys,
        "read_note": note,
    }


def _parse_lines_fallback(text: str, allowed_keys: tuple[str, ...] | list[str]) -> dict[str, str]:
    """Line-based fallback for UE ini dialects configparser rejects (+Key=, stray lines)."""
    allowed_lower = {k.lower(): k for k in allowed_keys}
    out: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith((";", "#", "[")):
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().lstrip("+.!-")
        canon = allowed_lower.get(key.lower())
        if canon and canon not in out:
            out[canon] = value.strip().strip('"')
    return out


def parse_ini_text(text: str, allowed_keys: tuple[str, ...] | list[str]) -> dict[str, str]:
    """Parse ini text and return only allowlisted keys (case-insensitive match).

    Never raises: malformed ini falls back to a line-based scan with the same allowlist.
    """
    parser = configparser.ConfigParser(
        interpolation=None,
        strict=False,
        delimiters=("=",),
        comment_prefixes=(";", "#"),
        inline_comment_prefixes=None,
    )
    parser.optionxform = str  # type: ignore[assignment]
    try:
        parser.read_string(text)
    except (configparser.Error, UnicodeError):
        return _parse_lines_fallback(text, allowed_keys)

    allowed_lower = {k.lower(): k for k in allowed_keys}
    out: dict[str, str] = {}
    for section in parser.sections():
        try:
            items = parser.items(section=section, raw=True)
        except (configparser.Error, ValueError):
            continue
        for key, value in items:
            canon = allowed_lower.get(str(key).strip().lstrip("+").lower())
            if canon and canon not in out:
                out[canon] = str(value).strip()
    # Some UE files keep keys without a section header.
    for key, value in parser.defaults().items():
        canon = allowed_lower.get(str(key).strip().lstrip("+").lower())
        if canon and canon not in out:
            out[canon] = str(value).strip()
    return out


def _first_existing(candidates: list[Path]) -> Path | None:
    for cand in candidates:
        try:
            protected, _ = is_protected_path(cand)
        except (TypeError, ValueError):
            continue
        if protected:
            continue
        if cand.exists() and cand.is_file():
            return cand
    return None


def _read_user_settings(result, user_candidates):
    # --- GameUserSettings.ini ---
    user_path = _first_existing(user_candidates)
    if user_path is not None:
        result["user_settings"].update(_safe_meta(user_path))
        raw, status = _read_bytes_bounded(user_path)
        is_xyp = raw is not None and raw.startswith(b"_XYP_")
        eff_status = "private_encoded" if is_xyp else status
        result["user_settings"]["status"] = eff_status
        text = None
        if raw is not None and not is_xyp:
            text, _enc = decode_ini_bytes(raw)
            result["user_settings"]["values"] = parse_ini_text(text, GAME_USER_SETTINGS_KEYS)
        result["user_settings"]["diagnostics"] = _build_ini_diagnostics(
            text, raw, eff_status, result["user_settings"]["values"]
        )


def inspect_quality_settings(install_dir=None, local_appdata=None):
    """Check only GameUserSettings.ini at fixed game locations."""
    paths = []
    if install_dir:
        base = Path(install_dir)
        paths.extend([base / "X6Game", base])
    if local_appdata:
        paths.append(Path(local_appdata) / "X6Game")
    result = {"user_settings": {"exists": False, "status": "not_found", "values": {},
                                "path_label": _LABELS["user_settings"]}}
    candidates = [path / "Saved" / "Config" / "Windows" / "GameUserSettings.ini" for path in paths]
    _read_user_settings(result, [p for p in candidates if not any(is_reparse_or_link(d) for d in p.parents)])
    return result["user_settings"]


def inspect_game_config(
    install_dir: str | Path | None,
    local_appdata: str | Path | None = None,
) -> dict[str, Any]:
    """Collect allowlisted values from game ini files (read-only, zero writes)."""
    result: dict[str, Any] = {
        "available": False,
        "reason": None,
        "read_only": True,
        "psoversion": {"exists": False, "status": "not_found", "values": {}, "path_label": _LABELS["psoversion"]},
        "user_settings": {"exists": False, "status": "not_found", "values": {}, "path_label": _LABELS["user_settings"]},
        "user_engine_ini": {
            "exists": False,
            "status": "not_found",
            "values": {},
            "overridden_keys": [],
            "path_label": _LABELS["user_engine_ini"],
            "note": "仅只读解析白名单键，用于判断是否存在玩家自建覆盖；本工具永不写 Engine.ini",
        },
        "derived": {},
        "warnings": [],
        "note": (
            "仅以只读方式解析白名单键；不写入、不修改只读属性、不回显白名单外内容。"
            "社区“改 PreCompiledPSOVersion=0 并置只读”的做法本工具永不执行。"
        ),
    }
    if not install_dir:
        result["reason"] = "未定位到游戏安装目录，跳过 .ini 只读解析"
        return result

    install = Path(install_dir)
    x6 = install / "X6Game" if (install / "X6Game").is_dir() else install
    saved = x6 / "Saved"

    pso_path = saved / "PSOVersion.ini"
    user_candidates = [saved / "Config" / "Windows" / "GameUserSettings.ini"]
    engine_candidates = [saved / "Config" / "Windows" / "Engine.ini"]
    if local_appdata:
        user_candidates.append(Path(local_appdata) / "X6Game" / "Saved" / "Config" / "Windows" / "GameUserSettings.ini")
        engine_candidates.append(Path(local_appdata) / "X6Game" / "Saved" / "Config" / "Windows" / "Engine.ini")

    # --- PSOVersion.ini ---
    if pso_path.exists():
        result["psoversion"].update(_safe_meta(pso_path))
        raw, status = _read_bytes_bounded(pso_path)
        is_xyp = raw is not None and raw.startswith(b"_XYP_")
        eff_status = "private_encoded" if is_xyp else status
        result["psoversion"]["status"] = eff_status
        text = None
        if raw is not None and not is_xyp:
            text, _enc = decode_ini_bytes(raw)
            result["psoversion"]["values"] = parse_ini_text(text, PSOVERSION_KEYS)
        result["psoversion"]["diagnostics"] = _build_ini_diagnostics(
            text, raw, eff_status, result["psoversion"]["values"]
        )

    _read_user_settings(result, user_candidates)

    # --- Engine.ini (player-authored overrides, read-only) ---
    engine_path = _first_existing(engine_candidates)
    if engine_path is not None:
        result["user_engine_ini"].update(_safe_meta(engine_path))
        text, status = read_text_bounded(engine_path)
        result["user_engine_ini"]["status"] = status
        if text is not None:
            values = parse_ini_text(text, ENGINE_INI_KEYS)
            result["user_engine_ini"]["values"] = values
            overridden = [
                k for k, v in values.items()
                if ENGINE_INI_DEFAULTS.get(k) != str(v).strip()
            ]
            result["user_engine_ini"]["overridden_keys"] = overridden
            if overridden:
                result["warnings"].append({
                    "code": "engine_ini_override_detected",
                    "message": (
                        f"检测到 Engine.ini 中 {len(overridden)} 个白名单键被覆盖（{'、'.join(overridden)}）。"
                        "这类手工覆盖常来自“画质/着色器优化”教程，与版本更新后容易冲突；"
                        "建议先把该文件改名备份再启动游戏做对照，本工具不代改。"
                    ),
                    "evidence_level": "社区高频",
                })
            screen_pct = values.get("r.ScreenPercentage")
            pool_size = str(values.get("r.Streaming.PoolSize", "")).strip()
            aggressive = False
            try:
                if screen_pct is not None and int(float(screen_pct)) < ENGINE_INI_AGGRESSIVE_SCREEN_PERCENTAGE:
                    aggressive = True
            except (TypeError, ValueError):
                pass
            if pool_size in ("0", "-1"):
                aggressive = True
            if aggressive:
                result["warnings"].append({
                    "code": "engine_ini_aggressive_override",
                    "message": (
                        "Engine.ini 中存在较激进的覆盖（分辨率百分比过低或纹理池被设为 0/-1）："
                        "低分辨率百分比会放大画面异常，纹理池设 0 会让显存/内存压力转移到别处，建议先恢复默认再排查。"
                    ),
                    "evidence_level": "技术推断",
                })

    result["available"] = bool(result["psoversion"]["exists"] or result["user_settings"]["exists"])
    if not result["available"]:
        result["reason"] = "未找到 PSOVersion.ini 或 GameUserSettings.ini（可能尚未启动过游戏）"
        return result

    pso_val = str(result["psoversion"]["values"].get("PreCompiledPSOVersion", "")).strip()
    if pso_val == "0":
        result["warnings"].append({
            "code": "psoversion_precompiled_disabled",
            "message": (
                "检测到 PreCompiledPSOVersion=0：这通常是套用社区“强制重新编译 PSO”偏方后的残留状态。"
                "官方 1.0 已修复特定光追闪退，建议先更新游戏并观察；本工具不代改该文件，也不建议继续沿用该偏方。"
            ),
            "evidence_level": "社区高频",
        })

    res_x = result["user_settings"]["values"].get("ResolutionSizeX")
    res_y = result["user_settings"]["values"].get("ResolutionSizeY")
    try:
        if res_x is not None and res_y is not None:
            result["derived"]["resolution"] = f"{int(res_x)}x{int(res_y)}"
    except (TypeError, ValueError):
        pass
    vsync = str(result["user_settings"]["values"].get("bUseVSync", "")).strip().lower()
    if vsync in ("true", "1"):
        result["derived"]["vsync_enabled"] = True
    if result["derived"]:
        result["derived"]["note"] = "以上值来自本地配置只读解析，用于与崩溃场景对照，不构成根因结论。"
    return result