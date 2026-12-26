"""M1+M2 parameter validation, knowledge-base schema, and redaction unit tests."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT))

from scripts import validate as val_mod
from scripts.report_markdown_report import render_markdown_report
from scripts.report_redact import Redactor
from scripts.validate import ValidationError

LINKS_PATH = SKILL_ROOT / "assets" / "official_links.json"
KNOWN_ISSUES_PATH = SKILL_ROOT / "assets" / "official_known_issues.json"


class TestValidateM1M2(unittest.TestCase):
    def test_crash_days_normal(self):
        self.assertEqual(val_mod.validate_crash_days(7), 7)
        self.assertEqual(val_mod.validate_crash_days("1"), 1)
        self.assertEqual(val_mod.validate_crash_days(90), 90)
        self.assertEqual(val_mod.validate_crash_days(" 30 "), 30)

    def test_crash_days_invalid(self):
        for bad in (0, 91, -1, "abc", "", None, True, 1.5, "7.5", "1 2"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    val_mod.validate_crash_days(bad)  # type: ignore[arg-type]

    def test_symptom_hint_normal_and_boundary(self):
        self.assertEqual(val_mod.validate_symptom_hint("  开启光线追踪后闪退  "), "开启光线追踪后闪退")
        self.assertEqual(len(val_mod.validate_symptom_hint("x" * 200)), 200)
        for bad in ("", "   ", "x" * 201, "abc\n", "a\tb", "a\x00b", None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    val_mod.validate_symptom_hint(bad)  # type: ignore[arg-type]

    def test_groups_normal_and_invalid(self):
        self.assertEqual(val_mod.parse_groups_arg("nvidia, directx,NVIDIA"), ["DirectX", "NVIDIA"])
        self.assertEqual(val_mod.parse_groups_arg("AMD，Intel"), ["AMD", "Intel"])
        self.assertEqual(val_mod.parse_groups_arg("nvidia"), ["NVIDIA"])
        for bad in ("", "  ", "Unknown", "DirectX,,NVIDIA", "DirectX,", None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    val_mod.parse_groups_arg(bad)  # type: ignore[arg-type]

    def test_log_path_validation_normal_and_rejections(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            log_dir = base / "CopiedLogs"
            log_dir.mkdir()
            self.assertEqual(val_mod.validate_log_path(str(log_dir)), log_dir.resolve())

            f = base / "a.log"
            f.write_text("hello", encoding="utf-8")
            with self.assertRaises(ValidationError):
                val_mod.validate_log_path(str(f))
            with self.assertRaises(ValidationError):
                val_mod.validate_log_path(str(base / "missing_dir"))

            ac_dir = base / "EasyAntiCheat"
            ac_dir.mkdir()
            with self.assertRaises(ValidationError):
                val_mod.validate_log_path(str(ac_dir))

            win_dir = Path(r"C:\Windows")
            with self.assertRaises(ValidationError):
                val_mod.validate_log_path(str(win_dir))
            self.assertEqual(
                val_mod.validate_log_path(str(log_dir), system_root=base / "Win"),
                log_dir.resolve(),
            )

    def test_log_path_reparse_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "Links"
            d.mkdir()
            with mock.patch.object(val_mod, "is_reparse_or_link", return_value=True):
                with self.assertRaises(ValidationError):
                    val_mod.validate_log_path(str(d))

    def test_backup_base_path_normal_and_forbidden_locations(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            backup_dir = base / "SafeBackups"
            backup_dir.mkdir()
            game_root = base / "GameRoot"
            (game_root / "X6Game" / "Saved").mkdir(parents=True)
            la = base / "FakeLocalAppData"
            (la / "D3DSCache").mkdir(parents=True)
            steam_lib = base / "SteamLib"
            (steam_lib / "steamapps").mkdir(parents=True)
            x6_named = base / "Parent" / "X6Game" / "BkDir"
            x6_named.mkdir(parents=True)
            steamapps_named = base / "steamapps" / "BkDir"
            steamapps_named.mkdir(parents=True)

            self.assertEqual(
                val_mod.validate_backup_base_path(str(backup_dir), game_root, [str(steam_lib)], la),
                backup_dir,
            )

            bad_targets = [
                str(game_root / "X6Game" / "Saved"),
                str(backup_dir) if False else str(game_root),
                str(la / "D3DSCache"),
                str(steam_lib / "steamapps"),
                str(x6_named),
                str(steamapps_named),
                str(base / "DoesNotExist"),
                str(Path(r"C:\Windows")),
                "",
                "bad\x00path",
            ]
            for bt in bad_targets:
                with self.subTest(bt=bt):
                    with self.assertRaises(ValidationError):
                        val_mod.validate_backup_base_path(bt, game_root, [str(steam_lib)], la)

            with mock.patch.object(val_mod, "is_reparse_or_link", return_value=True):
                with self.assertRaises(ValidationError):
                    val_mod.validate_backup_base_path(str(backup_dir), game_root, [str(steam_lib)], la)

    def test_manifest_path_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            good = d / "manifest.json"
            good.write_text('{"status": "verified"}', encoding="utf-8")
            self.assertEqual(val_mod.validate_manifest_file_path(str(good)), good.resolve())

            other = d / "other.json"
            other.write_text("{}", encoding="utf-8")
            with self.assertRaises(ValidationError):
                val_mod.validate_manifest_file_path(str(other))
            with self.assertRaises(ValidationError):
                val_mod.validate_manifest_file_path(str(d / "manifest.json") + ".missing")

            missing = d / "sub" / "manifest.json"
            with self.assertRaises(ValidationError):
                val_mod.validate_manifest_file_path(str(missing))

            with mock.patch.object(val_mod, "MANIFEST_MAX_BYTES", 4):
                with self.assertRaises(ValidationError):
                    val_mod.validate_manifest_file_path(str(good))
            with mock.patch.object(val_mod, "is_reparse_or_link", return_value=True):
                with self.assertRaises(ValidationError):
                    val_mod.validate_manifest_file_path(str(good))


class TestKnowledgeBaseAndRedactM12(unittest.TestCase):
    def test_official_links_and_known_issues_schema(self):
        links = json.loads(LINKS_PATH.read_text(encoding="utf-8"))
        issues = json.loads(KNOWN_ISSUES_PATH.read_text(encoding="utf-8"))
        self.assertEqual(issues.get("schema_version"), "1.0")
        self.assertGreaterEqual(len(issues["items"]), 5)

        statuses = set()
        for item in issues["items"]:
            self.assertIn(item["source_link_key"], links)
            self.assertTrue(item["title"])
            self.assertIsInstance(item["match_keywords"], list)
            self.assertIsInstance(item["match_tags"], list)
            statuses.add(item["status"])
            if item["status"] == "fixed_in_version_notes":
                self.assertIsNotNone(item["fixed_in_version"])
            elif item["status"] == "acknowledged_in_statement":
                self.assertIsNone(item["fixed_in_version"])
            else:
                self.fail(f"未知状态：{item['status']}")
        self.assertEqual(statuses, {"fixed_in_version_notes", "acknowledged_in_statement"})

        # Every URL is either an https link or an official ms-settings URI; no fabricated game URI scheme.
        ms_count = 0
        for k, item in links.items():
            url = item["url"]
            if url.startswith("ms-settings:"):
                ms_count += 1
                self.assertEqual(item.get("scheme_type"), "ms-settings")
            else:
                self.assertTrue(url.startswith("https://"), f"非 HTTPS 链接：{k} -> {url}")
            self.assertFalse("infinitynikki:" in url.lower())
        self.assertGreaterEqual(ms_count, 3)

    def test_ms_links_rendered_in_report_table(self):
        links = json.loads(LINKS_PATH.read_text(encoding="utf-8"))
        md = render_markdown_report({}, links)
        for k, item in links.items():
            self.assertIn(item["url"], md)
            if item.get("scheme_type") == "ms-settings":
                self.assertIn(f"`{item['url']}`", md)

    def test_redact_email_hex32_forward_slash_and_versions(self):
        r = Redactor(
            game_root=r"D:\玩家游戏目录\Infinity Nikki",
            local_appdata=r"C:\Users\SecretUser\AppData\Local",
            username="SecretUser",
        )
        email = "someone.private@example.com"
        hex32 = "a1b2c3d4e5f60718293a4b5c6d7e8f90"
        sha64 = "a" * 64
        text = (
            f"联系邮箱 {email}，账号ID {hex32}，哈希 {sha64}；"
            f"路径 D:/玩家目录/子文件夹/log.log 与 C:\\Users\\SecretUser\\AppData\\Local\\Temp；"
            f"错误码 0x887A0005 驱动 15.6.5.199 internal 31.0.15.4617"
        )
        out = r.redact(text)
        self.assertNotIn(email, out)
        self.assertNotIn("someone.private", out)
        self.assertNotIn(hex32, out)
        self.assertIn("<EMAIL>", out)
        self.assertIn("<ID_32HEX>", out)
        self.assertIn(sha64, out, "64 位文件哈希不应被 32 位账号 ID 规则截断误伤")
        self.assertNotIn("玩家目录", out)
        self.assertNotIn("子文件夹", out)
        self.assertIn("D:/<非ASCII目录>", out)
        self.assertIn("SecretUser", text)  # sanity
        self.assertNotIn("SecretUser", out)
        self.assertIn("0x887A0005", out)
        self.assertIn("15.6.5.199", out)
        self.assertIn("31.0.15.4617", out)

        data = r.redact_data({"build_version": "5.3.2.100", "source_path": r"E:\中文目录\a.log"})
        self.assertEqual(data["build_version"], "5.3.2.100")
        self.assertNotIn("中文目录", data["source_path"])


if __name__ == "__main__":
    unittest.main()
