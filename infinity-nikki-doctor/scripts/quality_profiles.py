"""Opt-in, per-user graphics presets. No device access on ordinary save/list/show/compare."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata
from uuid import uuid4

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import SKILL_VERSION
from scripts.diagnosis_summary import device_facts, _CPU, _GPU
from scripts.player_context import timestamp
from scripts.quality_advice import LABELS, LEVELS, GOALS
from scripts.scene_guidance import SCENES
from scripts.validate import ValidationError, is_protected_path, is_reparse_or_link, local_path

SCHEMA = "quality_profile.v1"
MAX_BYTES = 8192
_INVALID = "画质方案内容无效。请选择暖暖诊所生成的画质建议。"
_UNSAFE = "本机画质方案目录或文件不可用。请检查权限，避免链接和共享目录。"


def _require(ok, note=_INVALID):
    if not ok:
        raise ValidationError(note)


def _name(text):
    _require(isinstance(text, str))
    name = unicodedata.normalize("NFKC", text).strip()
    _require(re.fullmatch(r"[一-鿿A-Za-z0-9][一-鿿A-Za-z0-9 _·()\-]{0,31}", name)
             and not re.search(r"(?i)uid|账号|验证码|执行\s*[a-z]\d|run\s*[a-z]\d|\d{6}|(?:clean|restore)-", name),
             "请用 1–32 个汉字、英文字母、短数字或常用分隔符命名，避免账号、路径及指令。")
    return name


def _filename(name):
    return "profile-" + hashlib.sha256(_name(name).casefold().encode("utf8")).hexdigest() + ".json"


def _encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True).encode("utf8")


def _unique(pairs):
    data = dict(pairs)
    _require(len(data) == len(pairs))
    return data


def _validate(p):
    _require(isinstance(p, dict) and set(p) == {"schema", "name", "saved_at", "goal", "scenario",
             "resolution", "target_fps", "hardware", "settings", "ray_tracing"} and p["schema"] == SCHEMA)
    _require(_name(p["name"]) == p["name"] and timestamp(p["saved_at"]) is not None
             and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?\+00:00", p["saved_at"]))
    _require(isinstance(p["goal"], str) and p["goal"] in GOALS
             and isinstance(p["scenario"], str) and p["scenario"] in SCENES)
    res, fps = p["resolution"], p["target_fps"]
    _require(res is None or (isinstance(res, list) and len(res) == 2 and all(type(v) is int and 320 <= v <= 16384 for v in res)))
    _require(fps is None or type(fps) is int and 15 <= fps <= 1000)
    _require(isinstance(p["settings"], dict) and p["settings"].keys() == LABELS.keys()
             and all(type(n) is int and 0 <= n <= 3 for n in p["settings"].values())
             and type(p["ray_tracing"]) is bool)
    hw = p["hardware"]
    _require(isinstance(hw, dict) and set(hw) == {"cpu", "gpu", "ram_gb", "vram_mb"})
    for k, pattern in (("cpu", _CPU), ("gpu", _GPU)):
        _require(hw[k] is None or isinstance(hw[k], str) and pattern.fullmatch(hw[k]))
    _require(hw["ram_gb"] is None or type(hw["ram_gb"]) in (float, int) and 0 < hw["ram_gb"] <= 4096)
    _require(hw["vram_mb"] is None or type(hw["vram_mb"]) is int and 128 <= hw["vram_mb"] <= 524288)
    return p


def profile_from_report(name, report):
    """Project the exact displayed settings. Never serialize the input report."""
    try:
        _require(isinstance(report, dict) and report.get("schema_version") == "quality.v1"
                 and report["redaction"]["applied"] is True and report["mode"] == "quality")
        advice, pref = report["quality_advice"], report["input"]
        device = device_facts(report)
        hw = {k: device[k] for k in ("cpu", "gpu", "ram_gb")}
        hw["vram_mb"] = pref.get("vram_mb")
        return _validate(dict(schema=SCHEMA, name=_name(name), saved_at=datetime.now(timezone.utc).isoformat(),
                              goal=advice["goal"], scenario=advice["scenario"], hardware=hw,
                              resolution=pref.get("resolution"), target_fps=pref.get("target_fps"),
                              settings=dict(advice["settings"]), ray_tracing=advice["ray_tracing"]))
    except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
        raise ValidationError(_INVALID) from None


def _folder(create=False):
    base = local_path(os.environ.get("LOCALAPPDATA", ""))
    _require(base.is_absolute() and base != base.parent and not is_protected_path(base)[0] and
             all(part not in (".", "..") and part == part.rstrip(" .") and ":" not in part
                 and part.casefold() not in ("paperbin", "x6game", "steamapps", "windows")
                 for part in base.parts[1:]), _UNSAFE)
    for parent in (*reversed(base.parents), base):
        _require(not is_reparse_or_link(parent) and parent.is_dir(), _UNSAFE)
    for part in ("NikkiDoctor", "QualityProfiles"):
        base = base / part
        try:
            base.lstat()
        except FileNotFoundError:
            if not create:
                return None
            base.mkdir()
        _require(not is_reparse_or_link(base) and base.is_dir(), _UNSAFE)
    return base


def _read(file):
    try:
        meta = file.lstat()
    except FileNotFoundError:
        return None
    _require(not is_reparse_or_link(file) and stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1
             and 0 < meta.st_size <= MAX_BYTES, _UNSAFE)
    try:
        with file.open(mode="rb") as stream:
            _require(os.path.samestat(meta, os.fstat(stream.fileno())), _UNSAFE)
            payload = stream.read(MAX_BYTES + 1)
        _require(len(payload) == meta.st_size)
        p = _validate(json.loads(payload.decode("utf8"), object_pairs_hook=_unique))
        _require(_filename(p["name"]) == file.name)
        return p
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise ValidationError(_INVALID) from None


def _lookup(name):
    filename = _filename(name)
    folder = _folder()
    return _read(folder / filename) if folder is not None else None


def read_profile(name):
    p = _lookup(name)
    _require(p and p["name"].casefold() == _name(name).casefold(), "没有找到这个画质方案，请先查看方案列表。")
    return p


def list_profiles():
    """Look only inside our own directory on an explicit list request."""
    folder = _folder()
    items, skipped = [], 0
    if folder:
        for file in folder.iterdir():
            if re.fullmatch(r"profile-[0-9a-f]{64}\.json", file.name):
                try:
                    p = _read(file)
                    if p:
                        items.append({k: p[k] for k in ("name", "scenario", "goal", "saved_at")})
                except (OSError, ValidationError):
                    skipped += 1
    return {"profiles": sorted(items, key=lambda item: item["name"].casefold()), "skipped": skipped}


def _mutate(name, new, confirmation):
    filename = _filename(name)
    original_folder = _folder()
    old = _read(original_folder / filename) if original_folder else None
    action = "delete" if new is None else "overwrite" if old else "save"
    if action == "delete":
        _require(old, "未找到待删除的画质方案。")
    if old:
        proposed = {k: v for k, v in new.items() if k != "saved_at"} if new else None
        digest = hashlib.sha256(_encode([str(original_folder), action, old, proposed])).hexdigest()[:24]
        token = action.upper() + "-" + digest
        if confirmation is None:
            return {"status": "preview", "action": action, "current": old, "proposed": new, "confirm_token": token}
        _require(confirmation == token, "画质方案或本次操作已变化，请重新预览并确认。")
    else:
        _require(confirmation is None, "目标已变化，请重新查看画质方案。")
    folder = _folder(create=action == "save")
    _require(folder is not None and (original_folder is None or original_folder == folder), _UNSAFE)
    file = folder / filename
    if action == "delete":
        _require(_folder() == folder and _read(file) == old, _UNSAFE)
        file.unlink()
        return {"status": "deleted", "name": old["name"]}
    # Create new files exclusively. For replacement, only publish a complete,
    # flushed sibling after rechecking both the target and the parent directory.
    dest = file if not old else folder / ("pending-" + uuid4().hex + ".tmp")
    payload = _encode(new)
    _require(len(payload) <= MAX_BYTES)
    created, complete = None, False
    try:
        with dest.open(mode="xb") as out:
            created = os.fstat(out.fileno())
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        complete = True
        if old:
            _require(_folder() == folder and _read(file) == old and not is_reparse_or_link(dest)
                     and os.path.samestat(created, dest.lstat()) and dest.lstat().st_nlink == 1, _UNSAFE)
            dest.replace(file)
        _require(read_profile(name) == new, "无法复核画质方案，请重新查看。")
    finally:
        # A failed exclusive first write must not leave a broken, unreplaceable profile.
        if ((old or not complete) and created and _folder() == folder and dest.exists()
                and not is_reparse_or_link(dest) and os.path.samestat(created, dest.lstat())
                and dest.lstat().st_nlink == 1):
            dest.unlink()
    return {"status": "saved", "name": new["name"], "action": action}


def save_profile(name, report, *, confirmation=None):
    return _mutate(name, profile_from_report(name, report), confirmation)


def delete_profile(name, *, confirmation=None):
    return _mutate(name, None, confirmation)


def _values(profile, en):
    empty = "Unknown" if en else "未提供"
    size = profile["resolution"]
    hardware = profile["hardware"]
    values = [
        ("Scenario" if en else "场景", SCENES[profile["scenario"]][en]),
        ("Goal" if en else "偏好", GOALS[profile["goal"]][en]),
        ("Resolution" if en else "分辨率", f"{size[0]} × {size[1]}" if size else empty),
        ("Target FPS" if en else "目标帧率", f"{profile['target_fps']} FPS" if profile["target_fps"] else empty),
        *[(label[en], LEVELS[en][profile["settings"][key]]) for key, label in LABELS.items()],
        ("Ray tracing" if en else "光线追踪", (("开", "On") if profile["ray_tracing"] else ("关", "Off"))[en]),
    ]
    for key, label, suffix in (("gpu", "GPU", ""), ("vram_mb", "VRAM" if en else "显存", " MB"),
                               ("cpu", "CPU", ""), ("ram_gb", "RAM" if en else "内存", " GB")):
        values.append((label, f"{hardware[key]}{suffix}" if hardware[key] else empty))
    return values


def _warnings(first, other, en):
    changed, unknown = [], []
    for k, label in (("resolution", "Resolution" if en else "分辨率"), ("gpu", "GPU"), ("cpu", "CPU"),
                     ("vram_mb", "VRAM" if en else "显存"), ("ram_gb", "RAM" if en else "内存")):
        a, b = (p[k] if k == "resolution" else p["hardware"][k] for p in (first, other))
        if a is None or b is None:
            unknown.append(label)
        elif a != b:
            changed.append(label)
    notes = []
    if changed:
        notes.append(("Reassess the recommendations. Different " if en else "建议重新评估，以下条件有变化 · ") + " / ".join(changed))
    if unknown:
        notes.append(("Unable to compare " if en else "暂时无法核对 · ") + " / ".join(unknown))
    return notes


def profile_view(name, *, current=None, lang="zh-CN"):
    p = read_profile(name)
    en = lang == "en"
    notes = _warnings(p, profile_from_report("Current", current), en) if current else [
        "Current hardware and resolution were not checked." if en else "本次仅读取已存方案，未检查当前硬件和分辨率。"]
    return {"name": p["name"], "rows": _values(p, en), "limitations": notes, "saved_at": p["saved_at"]}


def comparison_report(first, second, *, lang="zh-CN", current=None):
    """Compare in memory with no file discovery, monitoring or game configuration writes."""
    a, b = _validate(first), _validate(second)
    en = lang == "en"
    rows = [(label, left, right) for (label, left), (_, right) in zip(_values(a, en), _values(b, en))]
    changed = [k for k, x, y in rows[2:-len(a["hardware"])] if x != y]
    notes = _warnings(a, b, en)
    if current:
        context = profile_from_report("Current", current)
        for p in (a, b):
            notes.extend(p["name"] + " · " + ln for ln in _warnings(p, context, en))
    else:
        notes.append("Current device not checked." if en else "未核对本机当前配置。")
    notes.append("Adjust these options in the game. No settings were changed." if en else
                 "请在游戏内「设置 → 图像」逐项调整，已保留游戏原设置。")
    summary = (("Different targets and settings · " if en else "目标与设置差异 · ") +
               (" / ".join(changed) or ("None" if en else "无")))
    view = {"kind": "profiles", "names": [a["name"], b["name"]], "rows": rows,
            "summary": summary, "limitations": notes}
    return {"schema_version": "quality_comparison.v1", "mode": "quality_comparison", "skill_version": SKILL_VERSION,
            "lang": "en" if en else "zh-CN", "redaction": {"applied": True}, "comparison": {"versions": view}}


def compare_profiles(first, second, **options):
    _require(_name(first).casefold() != _name(second).casefold(), "请选择两套不同的画质方案。")
    return comparison_report(read_profile(first), read_profile(second), **options)


def main(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False, description="管理暖暖诊所本机画质方案。不会改写游戏画质。")
    commands = parser.add_subparsers(dest="command", required=True)
    for key in ("list", "show", "compare", "save", "delete"):
        command = commands.add_parser(key, allow_abbrev=False)
        if key != "list":
            command.add_argument("name")
        if key in ("save", "delete"):
            command.add_argument("--confirm", help="核对覆盖或删除的当前预览后，传入本次令牌")
        if key in ("show", "compare"):
            command.add_argument("--lang", choices=("zh-CN", "en"), default="zh-CN")
            command.add_argument("--check-current", action="store_true", help="额外核对当前硬件和能读取的分辨率")
            command.add_argument("--resolution", help="配合 --check-current 指定当前游戏分辨率")
        if key == "compare":
            command.add_argument("other")
            command.add_argument("--output", help="另存为新的本地 HTML")
    args = parser.parse_args(argv)
    try:
        current = None
        if getattr(args, "resolution", None) is not None and not args.check_current:
            raise ValidationError("核对当前分辨率时请指定 --check-current")
        if getattr(args, "check_current", False):
            from scripts.collect_game_config import inspect_quality_settings
            from scripts.collect_win_cim import collect_quality_hardware
            from scripts.quality_advice import quality_delivery, quality_preferences
            quality_preferences("balanced", resolution=args.resolution)
            read_profile(args.name)
            if args.command == "compare":
                _require(_name(args.name).casefold() != _name(args.other).casefold(), "请选择两套不同的画质方案。")
                read_profile(args.other)
            current = quality_delivery("balanced", hardware=collect_quality_hardware(), resolution=args.resolution,
                                       settings=inspect_quality_settings(None, os.environ.get("LOCALAPPDATA")))
        if args.command == "list":
            result = list_profiles()
        elif args.command == "show":
            result = profile_view(args.name, current=current, lang=args.lang)
        elif args.command == "compare":
            result = compare_profiles(args.name, args.other, current=current, lang=args.lang)
            if args.output:
                from scripts.report_writer import export_delivery
                export_delivery(result, args.output)
        elif args.command == "save":
            _require(not sys.stdin.isatty(), "请通过标准输入传入本次画质咨询的脱敏 JSON。")
            raw = sys.stdin.read(524289)
            _require(0 < len(raw) <= 524288)
            result = save_profile(args.name, json.loads(raw, object_pairs_hook=_unique), confirmation=args.confirm)
        else:
            result = delete_profile(args.name, confirmation=args.confirm)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0
    except ValidationError as exc:
        print(str(exc), file=sys.stderr)
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        print("画质方案操作未完成，请检查本机目录、输入数据和可用空间。", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
