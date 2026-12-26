"""文档一致性守卫：文档里出现的 scripts/tests/assets/references 路径必须真实存在。

Why this test exists（背景）:
    计划文档在实施期改过 3 次文件名（`.dmp` 解析从 `parse/` 挪到 `collect/`、HTML 与 i18n
    测试合并成 `test_m3_report.py`、`ctypes` 版 `window_scan.py` 作废）。文档一旦继续引用
    旧文件名，读者会照着不存在的路径执行命令，属于"文档说谎"。本测试把这类漂移变成红灯。

判定规则（三档）:
    1. 文档中的路径真实存在 -> 通过；
    2. 路径不存在但该行带"实施偏差/实施修正/作废/原计划/对照/旧名"标记 -> 容忍（历史记录）；
    3. 路径不存在且无标记，或不在 `OBSOLETE_PATHS` 内 -> 断言失败并打印 文件:行号 与路径。

零 I/O 风险：只读文档文本 + `Path.exists()`，不写文件、不起子进程、不联网。
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = SKILL_ROOT.parent

# 计划文档明确登记为"作废/未创建"的路径：即使出现在无标记的行里也容忍。
OBSOLETE_PATHS: frozenset[str] = frozenset(
    {
        "scripts/parse/dump_parser.py",
        "tests/test_dump_parser.py",
        "tests/test_html_report.py",
        "tests/test_i18n.py",
        "scripts/collect/window_scan.py",
        "assets/i18n/en-US.json",
    }
)

# 行内出现这些词，说明该行本身就在讲"旧名字作废/计划与实际不同"，允许指向不存在的文件。
_OBSOLETE_MARKERS = ("实施偏差", "实施修正", "作废", "原计划", "对照", "旧名", "未创建")

_REF_RE = re.compile(r"(?<![\w/.-])((?:scripts|tests|assets|references)[/\\][A-Za-z0-9_./\\-]*\.(?:py|md|json))")


def _documents() -> list[Path]:
    """参与校验的文档：Skill 自身文档 + 项目根的两份规划文档（缺失则跳过）。"""
    docs: list[Path] = []
    skill_md = SKILL_ROOT / "SKILL.md"
    if skill_md.exists():
        docs.append(skill_md)
    refs = SKILL_ROOT / "references"
    if refs.is_dir():
        docs.extend(sorted(refs.glob("*.md")))
    for name in ("实施计划-M3全量补全.md", "无限暖暖闪退修复工具Skill可行性分析.md", "README.md"):
        candidate = PROJECT_ROOT / name
        if candidate.exists():
            docs.append(candidate)
    return docs


def _normalize(raw: str) -> str:
    return raw.replace("\\", "/").strip()


def find_missing_paths(text: str, base: Path) -> list[str]:
    """返回 `行号:路径` 形式的缺失清单（空列表表示全部存在）。"""
    missing: list[str] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        tolerant = any(marker in line for marker in _OBSOLETE_MARKERS)
        for match in _REF_RE.finditer(line):
            rel = _normalize(match.group(1))
            if rel.startswith(("./", "/")):
                continue
            if tolerant or rel in OBSOLETE_PATHS:
                continue
            if not (base / rel).exists():
                missing.append(f"{lineno}:{rel}")
    return missing


class DocsConsistencyTests(unittest.TestCase):
    def test_every_referenced_path_exists(self) -> None:
        """正常：所有文档引用的脚本/测试/资源/参考文件都真实存在。"""
        problems: list[str] = []
        for doc in _documents():
            for item in find_missing_paths(doc.read_text(encoding="utf-8"), SKILL_ROOT):
                problems.append(f"{doc.name} -> {item}")
        self.assertEqual([], problems, "文档引用了不存在的文件：\n" + "\n".join(problems))

    def test_obsolete_marked_lines_are_tolerated(self) -> None:
        """边界：带作废标记的行、以及 OBSOLETE_PATHS 内置清单允许指向不存在的文件。"""
        text = (
            "| `tests/test_html_report.py` | 实施偏差：已合并为 `tests/test_m3_report.py` |\n"
            "- 参见 `assets/i18n/en-US.json`\n"  # 无标记，但在 OBSOLETE_PATHS 内
        )
        self.assertEqual([], find_missing_paths(text, SKILL_ROOT))

    def test_unknown_missing_path_is_reported(self) -> None:
        """异常：无作废标记且不在清单内的缺失路径必须被报出（防止文档说谎）。"""
        text = "- 运行 `scripts/collect/not_exist_probe.py` 查看结果"
        missing = find_missing_paths(text, SKILL_ROOT)
        self.assertEqual(["1:scripts/collect/not_exist_probe.py"], missing)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()