"""打包 Skill：把 Skill 目录写成可上传的 zip，并强制「根目录/二级目录/文件」两级结构。

用法（项目根目录下执行）:
    python -B tools\\package_skill.py [Skill目录] [--marketplace] [--suffix 标记]

规则:
    1. 版本号取自 SKILL.md front matter 的 version，产出 dist/<Skill目录名>-<version>[-marketplace][-标记].zip（同名文件会被覆盖）；
    2. zip 内保留外层目录 <Skill目录名>/，条目使用正斜杠，与历史包一致；
    3. 只打包 tools/release_files.txt 列出的文件，缺少发行文件时停止打包；
    4. 写入前对全部条目做层级检查：出现三级及更深条目则不写文件，退出码 2 并列出违规项；
    5. 先写 .partial 临时文件，复核通过后才改成正式文件名；复核条目数、层级与 CRC。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
import zipfile
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = PROJECT_ROOT / "dist"
DEFAULT_SKILL_DIR = PROJECT_ROOT / "infinity-nikki-doctor"
RELEASE_FILES = Path(__file__).with_name("release_files.txt")
_VERSION_RE = re.compile(r'^\s*version:\s*"?(\d+\.\d+\.\d+)"?\s*$', re.MULTILINE)


class PackageError(Exception):
    """打包前置条件不满足，或产物复核未通过。"""


def read_version(skill_root: Path) -> str:
    skill_md = skill_root / "SKILL.md"
    if not skill_md.is_file():
        raise PackageError(f"不是 Skill 目录（缺少 SKILL.md）：{skill_root}")
    text = skill_md.read_text(encoding="utf-8")
    parts = text.split("---", 2)
    match = _VERSION_RE.search(parts[1]) if text.startswith("---") and len(parts) == 3 else None
    if match is None:
        raise PackageError("SKILL.md front matter 缺少 version（期望 X.Y.Z）")
    return match.group(1)


def marketplace_skill_md(path: Path, version: str) -> bytes:
    """仅在上传包中扩展本项目的单行 YAML 字段，保留原文和换行符。"""
    lines = path.read_bytes().decode("utf-8").splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        raise PackageError("SKILL.md 缺少 front matter 起始分隔符")
    top_level: set[str] = set()
    metadata: dict[str, str] = {}
    metadata_start = None
    in_metadata = False
    for index, line in enumerate(lines[1:], 1):
        if line.rstrip("\r\n") == "---":
            break
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, _, value = line.strip().partition(":")
        key = key.strip().strip("'\"")
        if not line[0].isspace():
            if key in top_level:
                raise PackageError(f"SKILL.md 顶层字段重复：{key}")
            top_level.add(key)
            in_metadata = key == "metadata"
            if in_metadata:
                metadata_start = index
        elif in_metadata:
            if key in metadata:
                raise PackageError(f"SKILL.md metadata 字段重复：{key}")
            metadata[key] = value.strip().strip("'\"").strip()
    else:
        raise PackageError("SKILL.md 缺少 front matter 结束分隔符")

    if metadata_start is None or metadata.get("version") != version:
        raise PackageError("SKILL.md metadata.version 缺失或与安装包版本不一致")
    if not metadata.get("display_description"):
        raise PackageError("SKILL.md 缺少非空的 metadata.display_description")
    fields = {
        "version": version,
        "display_name": "暖暖诊所",
        "display_name_en": "Nikki Doctor",
        "description_zh": metadata["display_description"],
        "description_en": (
            "Troubleshoot Infinity Nikki crashes, stutter, sign-in and connectivity on Windows. "
            "Compare graphics tests and check updates. Opt in to local history for recurring symptoms and monthly trends. "
            "Offline by default. Review time, difficulty and restart needs before approving a repair."
        ),
    }
    conflicts = top_level.intersection(fields)
    if conflicts:
        raise PackageError("SKILL.md 已有同名平台顶层字段：" + "、".join(sorted(conflicts)))
    newline = lines[0][3:]
    lines[metadata_start:metadata_start] = [
        f"{key}: {json.dumps(value, ensure_ascii=False)}{newline}" for key, value in fields.items()
    ]
    return "".join(lines).encode("utf-8")


def shipped_files(skill_root: Path) -> list[Path]:
    """只收录已登记的普通文件，保留发布目录的深度检查。"""
    try:
        names = RELEASE_FILES.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise PackageError(f"无法读取发行清单：{exc}") from exc
    if "SKILL.md" not in names or len(set(names)) != len(names):
        raise PackageError("发行清单缺少 SKILL.md 或包含重复条目")
    for name in names:
        if not re.fullmatch(r"SKILL\.md|LICENSE|NOTICE|scripts/(?:\w+\.py|clean_README\.md|check_environment\.ps1|check_network\.ps1|repair_windows\.ps1)|assets/guide\.html|assets/[\w-]+\.json|references/[\w-]+\.md", name):
            raise PackageError(f"发行清单包含非法路径：{name}")
    listed = set(names)
    files: dict[str, Path] = {}
    for base, dirs, filenames in os.walk(skill_root):
        folder = Path(base)
        for child in dirs[:]:
            path = folder / child
            if (child.startswith(".") or child == "__pycache__"
                    or (folder == skill_root and child not in {"scripts", "assets", "references"})):
                dirs.remove(child)
            elif _is_link(path):
                raise PackageError(f"发布目录不能是链接：{path}")
            elif folder != skill_root:
                raise PackageError(f"发布目录层级超限：{path.relative_to(skill_root)}")
        for filename in filenames:
            path = folder / filename
            rel = path.relative_to(skill_root).as_posix()
            if rel in listed:
                if _is_link(path) or not path.is_file():
                    raise PackageError(f"发行文件必须是普通文件：{rel}")
                files[rel] = path
    missing = sorted(listed - files.keys())
    if missing:
        raise PackageError("缺少发行文件：" + "、".join(missing))
    return [files[name] for name in sorted(listed)]


def _is_link(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def find_overdeep(rel_paths: Sequence[str]) -> list[str]:
    """返回层级超限的条目。`rel_paths` 为相对 Skill 根目录的 POSIX 路径，最多允许 2 段。"""
    return sorted(rel for rel in rel_paths if len(PurePosixPath(rel).parts) > 2)


def verify_zip(zip_path: Path, expected_count: int) -> None:
    with zipfile.ZipFile(zip_path) as archive:
        corrupt = archive.testzip()
        names = archive.namelist()
    if corrupt is not None:
        raise PackageError(f"zip 复核失败（CRC 错误）：{corrupt}")
    if len(names) != expected_count:
        raise PackageError(f"zip 条目数不符：写入 {expected_count}，读回 {len(names)}")
    # 条目带一层外层目录，因此允许 3 段：<外层目录>/<二级目录>/<文件>。
    overdeep = [name for name in names if len(PurePosixPath(name).parts) > 3]
    if overdeep:
        raise PackageError("zip 内出现三级及更深条目：\n" + "\n".join(overdeep))


def build_zip(skill_root: Path, target: Path, *, marketplace_version: str | None = None) -> int:
    files = shipped_files(skill_root)
    rel_paths = [path.relative_to(skill_root).as_posix() for path in files]
    overdeep = find_overdeep(rel_paths)
    if overdeep:
        raise PackageError("Skill 包存在三级及更深目录（平台会拒绝解析）：\n" + "\n".join(overdeep))
    skill_md = None
    if marketplace_version is not None:
        skill_md = marketplace_skill_md(skill_root / "SKILL.md", marketplace_version)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".partial")
    try:
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for path, rel in zip(files, rel_paths):
                name = f"{skill_root.name}/{rel}"
                if rel == "SKILL.md" and skill_md is not None:
                    info = zipfile.ZipInfo.from_file(path, name)
                    archive.writestr(info, skill_md, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
                else:
                    archive.write(path, name)
        verify_zip(partial, expected_count=len(files))
        partial.replace(target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    return len(files)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="打包 Skill（强制两级目录结构）")
    parser.add_argument("skill_dir", nargs="?", default=str(DEFAULT_SKILL_DIR), help="Skill 根目录（默认：项目根下的 infinity-nikki-doctor）")
    parser.add_argument("--marketplace", action="store_true", help="生成带顶层版本号及中英文展示信息的独立平台上传包")
    parser.add_argument("--suffix", help="在版本号后追加文件名标记，例如 --suffix agent 生成 …-agent.zip")
    args = parser.parse_args(argv)
    if args.suffix is not None and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.suffix):
        parser.error("--suffix 须以英文字母或数字开头，仅可包含英文字母、数字、下划线和连字符")
    suffix = f"-{args.suffix}" if args.suffix else ""
    if args.marketplace:
        suffix = "-marketplace" + suffix
    skill_root = Path(args.skill_dir).resolve()
    try:
        if not skill_root.is_dir():
            raise PackageError(f"目录不存在：{skill_root}")
        version = read_version(skill_root)
        target = DIST_DIR / f"{skill_root.name}-{version}{suffix}.zip"
        count = build_zip(skill_root, target, marketplace_version=version if args.marketplace else None)
    except PackageError as exc:
        print(f"打包失败：{exc}", file=sys.stderr)
        return 2
    print(f"已生成 {target}（{count} 个条目，两级目录检查通过）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
