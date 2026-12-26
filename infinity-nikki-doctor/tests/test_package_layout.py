"""Skill 包目录层级守卫：Skill 本体只允许两级目录（根目录/二级目录/文件）。

Why this test exists（背景）:
    Skill 包平台解析时拒绝三级及更深的目录（报错「目录层级超限 — Skill 包仅支持两级目录
    结构」）。0.4.1 之前的 scripts/ 下有 6 个 Python 子包，另有 assets/i18n/ 与
    tests/fixtures/。任何子目录嵌套一旦回退，包就无法导入。本测试把这类回退变成红灯。

判定规则:
    1. 根目录下的文件、以及根目录下一级子目录内的文件 -> 合规；
    2. 任何深度 ≥2 的目录 -> 违规，返回相对根目录的 POSIX 路径（排序稳定）；
    3. 点目录（如插件状态 .mimosa/）与 __pycache__ 不属于发布内容（打包时排除），跳过不报。

零 I/O 风险：只读目录结构（用例只写系统临时目录），不写 Skill 目录、不起子进程、不联网。
"""

from __future__ import annotations

import os
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]

# 发布包必须自带的入口文件；缺任何一个，SKILL.md 的命令契约就无法执行。
REQUIRED_ENTRY_FILES = (
    "SKILL.md",
    "scripts/run_diagnosis.py",
    "scripts/validate.py",
    "scripts/clean_cache.py",
    "assets/i18n_zh-CN.json",
    "assets/i18n_en.json",
)


def _is_shipped_dir(path: Path, skip_names: Sequence[str]) -> bool:
    return not path.name.startswith(".") and path.name not in skip_names


def find_nested_dirs(root: Path, skip_names: Sequence[str] = ("__pycache__",)) -> list[str]:
    """返回 `root` 下深度 ≥2 的目录（相对 `root` 的 POSIX 路径，已排序）；空列表表示两级合规。"""
    if not root.is_dir():
        raise FileNotFoundError(f"Skill 根目录不存在或不是目录：{root}")
    nested: list[str] = []
    for dirpath, dirnames, _files in os.walk(root):
        # 原地裁剪，让 os.walk 不再进入被跳过的目录。
        dirnames[:] = sorted(name for name in dirnames if _is_shipped_dir(Path(dirpath, name), skip_names))
        base = Path(dirpath)
        if base != root:
            nested.extend((base / name).relative_to(root).as_posix() for name in dirnames)
    return sorted(nested)


def _make_tree(base: Path, rel_files: Sequence[str]) -> None:
    for rel in rel_files:
        target = base.joinpath(*rel.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"")


class FindNestedDirsTests(unittest.TestCase):
    """用临时目录验证判定规则本身（正常 / 边界 / 异常）。"""

    def test_flat_two_level_layout_is_clean(self) -> None:
        """正常：根目录文件 + 二级目录内的文件，无违规。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_tree(root, ["SKILL.md", "scripts/run_diagnosis.py", "assets/x.json"])
            self.assertEqual([], find_nested_dirs(root))

    def test_empty_second_level_dir_is_allowed(self) -> None:
        """边界：二级目录本身（含空目录）合规，只报它里面的目录。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            _make_tree(root, ["references/a.md"])
            self.assertEqual([], find_nested_dirs(root))

    def test_tool_state_and_pycache_are_ignored(self) -> None:
        """边界：点目录与 __pycache__ 不属于发布内容，其中的深层目录不报。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_tree(
                root,
                [
                    ".mimosa/finding-ledger/v1/events/x.json",
                    "scripts/__pycache__/x.cpython-312.pyc",
                    "scripts/run_diagnosis.py",
                ],
            )
            self.assertEqual([], find_nested_dirs(root))

    def test_nested_dir_is_reported(self) -> None:
        """异常：二级目录里再出现目录即违规，返回其相对路径。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_tree(root, ["scripts/collect/win_cim.py"])
            self.assertEqual(["scripts/collect"], find_nested_dirs(root))

    def test_multiple_violations_are_sorted(self) -> None:
        """异常：多处嵌套全部返回，顺序稳定便于比对。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _make_tree(root, ["tests/fixtures/b.log", "assets/i18n/a.json", "scripts/collect/win_cim.py"])
            self.assertEqual(
                ["assets/i18n", "scripts/collect", "tests/fixtures"],
                find_nested_dirs(root),
            )

    def test_missing_root_raises(self) -> None:
        """异常：根目录不存在时抛 FileNotFoundError，不静默当作合规。"""
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "no_such_skill"
            with self.assertRaises(FileNotFoundError):
                find_nested_dirs(missing)


class SkillPackageLayoutTests(unittest.TestCase):
    """对真实 Skill 根目录把关（修复前必须红灯）。"""

    def test_skill_root_is_two_level(self) -> None:
        """正常：真实 Skill 根目录下没有任何深度 ≥2 的目录。"""
        nested = find_nested_dirs(SKILL_ROOT)
        self.assertEqual([], nested, "Skill 包出现三级及更深目录（平台会拒绝解析）：\n" + "\n".join(nested))

    def test_required_entry_files_exist(self) -> None:
        """正常：SKILL.md 命令契约依赖的入口文件都在两级结构内的预期位置。"""
        missing = [rel for rel in REQUIRED_ENTRY_FILES if not SKILL_ROOT.joinpath(*rel.split("/")).is_file()]
        self.assertEqual([], missing, "Skill 包缺少入口文件：\n" + "\n".join(missing))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
