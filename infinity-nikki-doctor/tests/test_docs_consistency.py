"""Check local links and command paths in the published project and Skill guides."""

from __future__ import annotations

import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

SKILL_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = SKILL_ROOT.parent
SAMPLES = PROJECT_ROOT / "evidence" / "quality-review"
_LINK = re.compile(r"\]\(([^)\n]+)\)")
_FILE = re.compile(
    r"(?<![\w.-])(?:scripts|tests|assets|references|tools)/[\w./-]+\.(?:py|ps1|md|json|txt|html)\b"
)


def _documents() -> list[Path]:
    # Explicit project entry points keep private reports and editor state out of the scan.
    return [
        *(PROJECT_ROOT / name for name in ("README.md", "README.en.md", "CHANGELOG.md", "CONTRIBUTING.md")),
        SAMPLES / "README.md",
        SKILL_ROOT / "SKILL.md",
        *sorted((SKILL_ROOT / "references").glob("*.md")),
        *sorted((SKILL_ROOT / "scripts").glob("*.md")),
    ]


def find_missing_paths(text: str, document: Path) -> list[str]:
    """Resolve Markdown links from their document and command examples from their working directory."""
    missing = []
    for number, line in enumerate(text.splitlines(), 1):
        for raw in _LINK.findall(line):
            link = urlsplit(raw)
            if link.scheme or link.netloc or not link.path:
                continue
            if not (document.parent / unquote(link.path)).exists():
                missing.append(f"{number}:{raw}")
        # Package commands run from the Skill root. Repository tools run one level higher.
        code = _LINK.sub("", line).replace("\\", "/")
        for path in _FILE.findall(code):
            base = PROJECT_ROOT if path.startswith("tools/") else SKILL_ROOT
            if not (base / path).is_file():
                missing.append(f"{number}:{path}")
    return missing


class DocsConsistencyTests(unittest.TestCase):
    def test_player_facing_quick_start_and_boundaries_are_present(self):
        chinese = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
        english = (PROJECT_ROOT / "README.en.md").read_text(encoding="utf-8")
        skill = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        for text, labels in (
            (chinese, ("30 秒开始", "首次最少提供什么", "当前边界")),
            (english, ("Start in 30 seconds", "symptom, approximate time", "Current boundaries")),
            (skill, ("玩家可见概览", "支持范围与当前边界", "权限与隐私摘要")),
        ):
            with self.subTest(labels=labels):
                for label in labels:
                    self.assertIn(label, text)

    def test_guides_use_official_sources_and_selected_personal_history(self):
        # Release history describes previous versions. Check current instructions only.
        retired = re.compile(
            r"public_cases\.json|steamcommunity\.com|【官方确认】|社区高频|公开案例|公开原帖|"
            r"public (?:cases|community reports|Steam discussions)|community threads?",
            re.IGNORECASE,
        )
        for doc in _documents():
            if doc.name == "CHANGELOG.md":
                continue
            with self.subTest(document=doc.relative_to(PROJECT_ROOT).as_posix()):
                self.assertNotRegex(doc.read_text(encoding="utf-8"), retired)
        for filename in ("README.md", "README.en.md"):
            text = (PROJECT_ROOT / filename).read_text(encoding="utf-8")
            self.assertIn("--case-summary", text)
            self.assertIn("(evidence/quality-review/cases.html)", text)

    def test_every_referenced_path_exists(self):
        for doc in _documents():
            with self.subTest(document=doc.relative_to(PROJECT_ROOT).as_posix()):
                self.assertEqual([], find_missing_paths(doc.read_text(encoding="utf-8"), doc))

    def test_links_and_windows_commands_use_their_own_base(self):
        text = (
            "[项目](../../README.md#安装) [样例](P1.html) [网页](https://example.org/a.md)\n"
            r".\scripts\check_environment.ps1 tools\package_skill.py references/schema.md"
        )
        self.assertEqual([], find_missing_paths(text, SAMPLES / "README.md"))

    def test_missing_links_and_commands_are_reported_even_in_comparisons(self):
        text = "[旧名](gone.md#历史)\n对照 scripts/missing.py\n" + r"tools\missing.ps1"
        self.assertEqual(
            ["1:gone.md#历史", "2:scripts/missing.py", "3:tools/missing.ps1"],
            find_missing_paths(text, PROJECT_ROOT / "README.md"),
        )

    def test_sample_index_covers_all_html_reports(self):
        index = (SAMPLES / "README.md").read_text(encoding="utf-8")
        linked = {link for link in _LINK.findall(index) if link.endswith(".html")}
        self.assertEqual({p.name for p in SAMPLES.glob("*.html")}, linked)
        allowlist = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf8")
        self.assertEqual(set(re.findall(r"^!/evidence/quality-review/([\w-]+\.html)$", allowlist, re.M)), linked)


if __name__ == "__main__":
    unittest.main()
