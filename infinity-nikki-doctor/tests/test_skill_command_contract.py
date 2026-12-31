"""SKILL.md thin-instruction & CLI command contract tests (offline, zero I/O side effects).

Verifies:
1. UTF-8 no BOM, line budget (<150, target <=140), minimal YAML frontmatter contract
   (unique top-level and metadata keys, string metadata values, version 0.13.0 / M1+M2+M3+M4+M5+M6+M7+M8+M9+M10+M11+M12+M13+M14+M15).
2. Every `--flag` appearing anywhere in SKILL.md really exists in `run_diagnosis.build_parser()`
   or in `clean_cache.build_parser()` / its subparsers (`plan`, `apply`, `verify`, `rollback`).
3. Every documented fenced command line obeys its *specific* parser's option set and subcommand
   position rules, and successfully passes real `argparse.parse_args` (never calls `main()`).
4. Negative controls prove both flag extraction/validation and argparse smoke checks catch
   fake flags, wrong-subcommand flags, misplaced flags, and duplicate frontmatter keys.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import re
import sys
import unittest
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT))
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import run_diagnosis  # noqa: E402
from scripts import clean_cache  # noqa: E402

FLAG_RE = re.compile(r"--[a-z0-9][a-z0-9-]*")


def collect_option_strings(parser: argparse.ArgumentParser) -> set[str]:
    opts: set[str] = set()
    for action in parser._actions:
        opts.update(action.option_strings)
    return opts


def collect_subparsers(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    subs: dict[str, argparse.ArgumentParser] = {}
    for action in parser._actions:
        choices = getattr(action, "choices", None)
        if isinstance(choices, dict):
            for name, sub in choices.items():
                if isinstance(sub, argparse.ArgumentParser):
                    subs[str(name)] = sub
    return subs


def build_parser_contract() -> tuple[set[str], set[str], dict[str, set[str]]]:
    diag_opts = collect_option_strings(run_diagnosis.build_parser())
    cc_subs_parsers = collect_subparsers(clean_cache.build_parser())
    cc_sub_opts = {name: collect_option_strings(sub) for name, sub in cc_subs_parsers.items()}
    cc_top_opts = collect_option_strings(clean_cache.build_parser())
    all_known = set(diag_opts) | set(cc_top_opts)
    for opts in cc_sub_opts.values():
        all_known |= opts
    return all_known, diag_opts, cc_sub_opts


def extract_flags(text: str) -> list[str]:
    return FLAG_RE.findall(text)


def find_unknown_flags(text: str, allowed: set[str]) -> set[str]:
    return set(extract_flags(text)) - set(allowed)


def check_command_line_flags(
    line: str,
    diag_opts: set[str],
    cc_sub_opts: dict[str, set[str]],
) -> list[str]:
    """Context-aware flag validator for a single command line mentioning our entry scripts."""
    errors: list[str] = []
    tokens = [t.strip('"') for t in re.findall(r'"[^"]*"|\'[^\']*\'|\S+', line)]
    for idx, tok in enumerate(tokens):
        norm = tok.replace("/", "\\")
        if norm.endswith("scripts\\run_diagnosis.py") or norm.endswith("run_diagnosis.py"):
            seg_tokens = tokens[idx + 1:]
            seg = " ".join(seg_tokens)
            bad = find_unknown_flags(seg, diag_opts)
            for f in sorted(bad):
                errors.append(f"run_diagnosis.py 未知参数 {f}")
        elif norm.endswith("clean_cache.py"):
            after = tokens[idx + 1:]
            if not after:
                errors.append("clean_cache.py 缺少子命令 plan/apply/verify/rollback")
                continue
            sub = after[0]
            if sub not in cc_sub_opts:
                errors.append(f"clean_cache.py 未知子命令 {sub}")
                continue
            # Flags before subcommand are invalid because common options belong to subparsers.
            pre_flags = find_unknown_flags(sub, set())
            for f in pre_flags:
                errors.append(f"clean_cache.py 在子命令前误放参数 {f}")
            seg = " ".join(after[1:])
            bad = find_unknown_flags(seg, cc_sub_opts[sub])
            for f in sorted(bad):
                errors.append(f"clean_cache.py {sub} 不支持参数 {f}")
    return errors


def extract_fenced_command_lines(text: str) -> list[str]:
    cmds: list[str] = []
    in_block = False
    for raw_line in text.splitlines():
        s = raw_line.strip()
        if s.startswith("```"):
            in_block = not in_block
            continue
        if not in_block or not s or s.startswith("#"):
            continue
        if "run_diagnosis.py" in s or "clean_cache.py" in s:
            cmds.append(s)
    return cmds


def command_line_to_argv(line: str) -> tuple[str, list[str]]:
    tokens = [t.strip('"').strip("'") for t in re.findall(r'"[^"]*"|\'[^\']*\'|\S+', line)]
    for idx, tok in enumerate(tokens):
        base = tok.replace("/", "\\").rsplit("\\", 1)[-1]
        if base in ("run_diagnosis.py", "clean_cache.py"):
            return base, tokens[idx + 1:]
    raise ValueError(f"不是受支持的入口命令行：{line}")


def parse_minimal_frontmatter(text: str) -> tuple[dict[str, Any], int]:
    raw_lines = text.splitlines()
    if not raw_lines or raw_lines[0].strip() != "---":
        raise ValueError("首行必须是 ---")
    end_idx = None
    for i in range(1, len(raw_lines)):
        if raw_lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        raise ValueError("缺少 frontmatter 结束 ---")

    data: dict[str, Any] = {}
    current_map: dict[str, str] | None = None
    for line in raw_lines[1:end_idx]:
        if not line.strip() or line.strip().startswith("#"):
            continue
        if line.startswith("  ") and current_map is not None:
            k, sep, v = line.strip().partition(":")
            if not sep:
                raise ValueError(f"无效 metadata 行：{line}")
            key = k.strip()
            if key in current_map:
                raise ValueError(f"metadata 重复键：{key}")
            current_map[key] = v.strip().strip('"').strip("'")
        else:
            k, sep, v = line.partition(":")
            if not sep:
                raise ValueError(f"无效 frontmatter 行：{line}")
            key = k.strip()
            if key in data:
                raise ValueError(f"顶层重复键：{key}")
            if v.strip() == "":
                data[key] = {}
                current_map = data[key]
            else:
                data[key] = v.strip().strip('"').strip("'")
                current_map = None
    return data, end_idx


class TestSkillCommandContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raw_bytes = (SKILL_ROOT / "SKILL.md").read_bytes()
        cls.text = cls.raw_bytes.decode("utf-8")
        cls.all_known, cls.diag_opts, cls.cc_sub_opts = build_parser_contract()

    def test_01_encoding_line_budget_and_frontmatter_contract(self):
        self.assertFalse(self.raw_bytes.startswith(b"\xef\xbb\xbf"), "SKILL.md 不得含 UTF-8 BOM")
        lines = self.text.splitlines()
        self.assertLess(len(lines), 150, f"SKILL.md 总行数须 <150，实测 {len(lines)}")
        self.assertLessEqual(len(lines), 140, f"目标正文薄指令 <=140 行，实测 {len(lines)}")

        fm, end_idx = parse_minimal_frontmatter(self.text)
        self.assertEqual(fm.get("name"), "infinity-nikki-doctor")
        self.assertEqual(fm.get("name"), SKILL_ROOT.name)
        self.assertEqual(fm.get("license"), "MIT")
        desc = fm.get("description")
        self.assertIsInstance(desc, str)
        self.assertTrue(desc)
        self.assertLessEqual(len(desc), 300)
        self.assertIn("M2", desc)
        self.assertIn("只读", desc)
        self.assertIn("M1", desc)
        self.assertTrue("备份" in desc and "确认" in desc, "description 需覆盖 M1 备份与确认要求")

        meta = fm.get("metadata")
        self.assertIsInstance(meta, dict)
        self.assertEqual(meta.get("display_name"), "Nikki Doctor · 暖暖诊所")
        self.assertTrue(meta.get("display_description"))
        self.assertEqual(meta.get("version"), "0.13.0")
        self.assertEqual(meta.get("milestone"), "M1+M2+M3+M4+M5+M6+M7+M8+M9+M10+M11+M12+M13+M14+M15")
        for k, v in meta.items():
            self.assertIsInstance(v, str, f"metadata.{k} 必须为字符串")
            self.assertTrue(v, f"metadata.{k} 不能为空")

        # Negative control: minimal parser rejects duplicate top-level and metadata keys.
        dup_top = "---\nname: a\nname: b\n---\n"
        with self.assertRaises(ValueError):
            parse_minimal_frontmatter(dup_top)
        dup_meta = "---\nmetadata:\n  version: \"1\"\n  version: \"2\"\n---\n"
        with self.assertRaises(ValueError):
            parse_minimal_frontmatter(dup_meta)

    def test_02_all_flags_in_skill_md_exist_in_real_parsers(self):
        found = set(extract_flags(self.text))
        self.assertGreaterEqual(len(found), 10, "SKILL.md 应明确记录实际 CLI 参数")
        unknown = find_unknown_flags(self.text, self.all_known)
        self.assertEqual(unknown, set(), f"SKILL.md 出现解析器中不存在的 --参数：{sorted(unknown)}；全集={sorted(found)}")

        # Negative control: fake flags and flag-like placeholders are caught.
        self.assertEqual(
            find_unknown_flags("示例 --nonexistent-flag-xyz 与 --apply", self.all_known),
            {"--nonexistent-flag-xyz", "--apply"},
        )
        # No `--<placeholder>` pseudo-option syntax in documentation.
        self.assertIsNone(re.search(r"--<[^>]+>", self.text), "占位符应写 <名称> 而不是 --<名称>")

    def test_03_subcommands_and_context_aware_flag_placement(self):
        self.assertTrue({"plan", "apply", "verify", "rollback"}.issubset(set(self.cc_sub_opts.keys())))
        for sub in ("plan", "apply", "verify", "rollback"):
            self.assertIn(sub, self.text)
        self.assertIn("clean_cache.py", self.text)

        # Top-level clean_cache parser must NOT carry common flags (they belong after subcommand).
        cc_top = collect_option_strings(clean_cache.build_parser())
        self.assertNotIn("--groups", cc_top)
        self.assertIn("--groups", self.cc_sub_opts["plan"])
        self.assertIn("--targets", self.cc_sub_opts["plan"])
        self.assertIn("--targets", self.cc_sub_opts["apply"])
        self.assertIn("--manifest", self.cc_sub_opts["verify"])
        self.assertNotIn("--confirm-token", self.cc_sub_opts["verify"])
        self.assertIn("--backup-dir", self.cc_sub_opts["apply"])
        self.assertNotIn("--backup-dir", self.cc_sub_opts["rollback"])
        self.assertIn("--manifest", self.cc_sub_opts["rollback"])
        self.assertNotIn("--manifest", self.cc_sub_opts["apply"])

        lines = extract_fenced_command_lines(self.text)
        self.assertGreaterEqual(len(lines), 6, "SKILL.md 应提供可直接参照的诊断与清理命令示例")
        for line in lines:
            errs = check_command_line_flags(line, self.diag_opts, self.cc_sub_opts)
            self.assertEqual(errs, [], f"示例命令参数上下文不匹配：{line} -> {errs}")

        # Negative controls proving context validator catches real misplacements.
        bad_cases = [
            r'python -B "C:\s\clean_cache.py" rollback --manifest "a.json" --backup-dir "b"',
            r'python -B "C:\s\clean_cache.py" apply --backup-dir "b" --confirm-token "CLEAN-X" --manifest "a.json"',
            r'python -B "C:\s\clean_cache.py" --groups "DirectX" plan',
            r'python -B "C:\s\clean_cache.py" frobnicate --groups "DirectX"',
            r'python -B "C:\s\run_diagnosis.py" --groups "DirectX"',
        ]
        for bad in bad_cases:
            self.assertTrue(
                check_command_line_flags(bad, self.diag_opts, self.cc_sub_opts),
                f"上下文校验器漏检了错误示例（测试无效）：{bad}",
            )
        good = r'python -B "C:\s\clean_cache.py" apply --groups "DirectX" --backup-dir "b" --confirm-token "CLEAN-X"'
        self.assertEqual(check_command_line_flags(good, self.diag_opts, self.cc_sub_opts), [])

    def test_04_fenced_commands_pass_real_argparse_parse_args_offline(self):
        lines = extract_fenced_command_lines(self.text)
        self.assertGreaterEqual(len(lines), 6)
        diag_parser = run_diagnosis.build_parser()
        clean_parser = clean_cache.build_parser()
        parsed_diag = 0
        parsed_clean = 0
        for line in lines:
            script, argv = command_line_to_argv(line)
            argv = [
                a.replace("<CLEAN-令牌>", "CLEAN-0123456789ABCDEF").replace("<RESTORE-令牌>", "RESTORE-0123456789ABCDEF")
                for a in argv
            ]
            stderr_buf = io.StringIO()
            try:
                with contextlib.redirect_stderr(stderr_buf):
                    if script == "run_diagnosis.py":
                        ns = diag_parser.parse_args(argv)
                        self.assertTrue(hasattr(ns, "format"))
                        parsed_diag += 1
                    else:
                        ns = clean_parser.parse_args(argv)
                        sub_val = getattr(ns, "subcommand", None)
                        if sub_val is None:
                            # Fallback: detect via subparser namespace attrs
                            sub_val = next((s for s in ("plan", "apply", "verify", "rollback") if getattr(ns, f"_{s}_seen", False)), None)
                        self.assertIn(argv[0], ("plan", "apply", "verify", "rollback"))
                        if sub_val is not None:
                            self.assertEqual(sub_val, argv[0])
                        parsed_clean += 1
            except SystemExit as exc:  # pragma: no cover - failure path
                self.fail(f"SKILL.md 示例命令未通过真实 argparse.parse_args：{line}\n退出码={exc.code}\nstderr={stderr_buf.getvalue()}")

        self.assertGreaterEqual(parsed_diag, 2)
        self.assertGreaterEqual(parsed_clean, 3)

        # Negative controls: real argparse must reject fake flag and fake subcommand.
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            run_diagnosis.build_parser().parse_args(["--nonexistent-flag-xyz"])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            clean_cache.build_parser().parse_args(["nonexistent-subcommand"])

    def test_05_required_scope_redlines_output_and_reference_index(self):
        required_snippets = [
            # Boundaries (implemented vs not implemented)
            "M1", "M2", "M3", "ETW", "GUI", ".dmp", ".ini", "_XYP_", "PSOVersion.ini",
            # Redlines
            "反作弊", "EasyAntiCheat", "BattlEye", "注册表", "steamapps", "符号链接",
            "D3DSCache", "NVIDIA\\DXCache", "NVIDIA\\VkCache", "AMD\\DXCache", "Intel\\ShaderCache",
            # M1 flow & tokens
            "plan", "apply", "verify", "rollback", "CLEAN-", "RESTORE-", "明确同意", "--backup-dir", "--confirm-token", "--manifest",
            # Output interpretation discipline
            "【官方资料】", "【本机证据】", "【技术推断】",
            "crash_classification", "top_reasons", "insufficient_evidence",
            "不搜索、收集或引用玩家帖", "不把偏方写入方案", "低风险、可恢复的对照测试",
            "暂时无法确定原因", "0 至 3 项", "--case-summary",
            "driver_changed_since_log", "fixed_in_version_notes", "acknowledged_in_statement", "无（原文未标修复版本）",
            # Reference index
            "references/m1_clean_safety.md", "references/m2_crash_signatures.md",
            "references/official_facts.md", "references/community_signals.md", "references/ue5_gpu_crash.md",
            "references/schema.md", "assets/official_links.json", "assets/official_known_issues.json",
            "scripts/clean_README.md",
        ]
        for s in required_snippets:
            self.assertIn(s, self.text, f"SKILL.md 缺少必需契约内容：{s}")

        # Every relative file path cited in SKILL.md must exist on disk.
        cited = set(re.findall(r"`((?:references|assets|scripts)/[^`\s]+)`", self.text))
        self.assertGreaterEqual(len(cited), 9)
        for rel in cited:
            self.assertTrue((SKILL_ROOT / rel).exists(), f"SKILL.md 索引的文件不存在：{rel}")

        # Forbidden / stale M0 claims or auto-launch instructions must not appear.
        for bad in (
            "Start-Process",
            "os.startfile",
            "webbrowser.open",
            "M1 才会有",
            "没有任何缓存清理",
            "`--apply`",
            "本版本没有任何",
            "里程碑 M0）",
        ):
            self.assertNotIn(bad, self.text, f"SKILL.md 含有过时或违规表述：{bad}")

        # Diagnosis script path and clean script path match real files.
        self.assertTrue((SKILL_ROOT / "scripts" / "run_diagnosis.py").exists())
        self.assertTrue((SKILL_ROOT / "scripts" / "clean_cache.py").exists())


if __name__ == "__main__":
    unittest.main()
