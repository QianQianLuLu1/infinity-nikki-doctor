"""Tests for read-only whitelisted `.ini` parsing (M3/T3)."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from scripts.collect_game_config import (
    MAX_INI_BYTES,
    inspect_game_config,
    parse_ini_text,
    read_text_bounded,
)

PSO_TEXT = """[/Script/Engine.PSOFileCache]
PreCompiledPSOVersion=1
SomePrivateKey=should-not-appear
"""

USER_TEXT = """[/Script/InfinityNikki.NikkiGameUserSettings]
ResolutionSizeX=2560
ResolutionSizeY=1440
FullscreenMode=1
bUseVSync=False
FrameRateLimit=120.000000
sg.ShadowQuality=3
PrivateAccountToken=secret-value
"""


def _build_install(tmp: Path, pso: str = PSO_TEXT, user: str | None = USER_TEXT) -> Path:
    install = tmp / "InfinityNikki"
    saved = install / "X6Game" / "Saved"
    saved.mkdir(parents=True, exist_ok=True)
    if pso is not None:
        (saved / "PSOVersion.ini").write_text(pso, encoding="utf-8")
    if user is not None:
        cfg = saved / "Config" / "Windows"
        cfg.mkdir(parents=True, exist_ok=True)
        (cfg / "GameUserSettings.ini").write_text(user, encoding="utf-8")
    return install


class TestParseIni(unittest.TestCase):
    def test_only_allowlisted_keys_returned(self):
        vals = parse_ini_text(USER_TEXT, ("ResolutionSizeX", "ResolutionSizeY", "sg.ShadowQuality"))
        self.assertEqual(vals, {"ResolutionSizeX": "2560", "ResolutionSizeY": "1440", "sg.ShadowQuality": "3"})

    def test_case_insensitive_and_plus_prefix(self):
        text = "[Scalability]\n+sg.shadowquality=2\nresolutionSIZEX=1920\n"
        vals = parse_ini_text(text, ("sg.ShadowQuality", "ResolutionSizeX"))
        self.assertEqual(vals["sg.ShadowQuality"], "2")
        self.assertEqual(vals["ResolutionSizeX"], "1920")

    def test_malformed_ini_falls_back_without_raising(self):
        text = "PreCompiledPSOVersion=0\nthis line has no delimiter\n; comment\n"
        vals = parse_ini_text(text, ("PreCompiledPSOVersion",))
        self.assertEqual(vals["PreCompiledPSOVersion"], "0")

    def test_empty_text(self):
        self.assertEqual(parse_ini_text("", ("A",)), {})


class TestBoundedRead(unittest.TestCase):
    def test_oversize_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "big.ini"
            p.write_bytes(b"A" * (MAX_INI_BYTES + 1))
            text, status = read_text_bounded(p)
        self.assertIsNone(text)
        self.assertEqual(status, "skipped_oversize")

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as td:
            text, status = read_text_bounded(Path(td) / "nope.ini")
        self.assertIsNone(text)
        self.assertEqual(status, "not_found")


class TestInspectGameConfig(unittest.TestCase):
    def test_normal_parse_with_derived_values(self):
        with tempfile.TemporaryDirectory() as td:
            install = _build_install(Path(td))
            rep = inspect_game_config(install)
        self.assertTrue(rep["available"])
        self.assertTrue(rep["read_only"])
        self.assertEqual(rep["psoversion"]["values"], {"PreCompiledPSOVersion": "1"})
        self.assertEqual(rep["user_settings"]["values"]["ResolutionSizeX"], "2560")
        self.assertEqual(rep["derived"]["resolution"], "2560x1440")
        self.assertEqual(rep["warnings"], [])
        self.assertNotIn("secret-value", repr(rep))
        self.assertNotIn("should-not-appear", repr(rep))

    def test_psoversion_zero_reports_value_without_inferring_origin(self):
        with tempfile.TemporaryDirectory() as td:
            install = _build_install(Path(td), pso="PreCompiledPSOVersion=0\n")
            rep = inspect_game_config(install)
        self.assertEqual(len(rep["warnings"]), 1)
        self.assertEqual(rep["warnings"][0]["code"], "psoversion_precompiled_disabled")
        self.assertIn("不代改", rep["warnings"][0]["message"])
        self.assertIn("PreCompiledPSOVersion=0", rep["warnings"][0]["message"])
        self.assertEqual(rep["warnings"][0]["evidence_level"], "本机证据")
        self.assertNotRegex(str(rep), "偏方|残留|社区|已修复")

    def test_custom_engine_values_only_prompt_in_game_checks(self):
        with tempfile.TemporaryDirectory() as td:
            install = _build_install(Path(td))
            cfg = install / "X6Game" / "Saved" / "Config" / "Windows" / "Engine.ini"
            contents = "[SystemSettings]\nr.ScreenPercentage=40\nr.Streaming.PoolSize=0\n"
            cfg.write_text(contents, encoding="utf-8")
            rep = inspect_game_config(install)
            self.assertEqual(cfg.read_text(encoding="utf-8"), contents)
        self.assertEqual({row["code"] for row in rep["warnings"]},
                         {"engine_ini_override_detected", "engine_ini_aggressive_override"})
        self.assertIn("保留 Engine.ini 原样", str(rep["warnings"]))
        self.assertIn("游戏内", str(rep["warnings"]))
        self.assertNotRegex(str(rep), "偏方|教程|改名|社区|玩家自建")

    def test_only_observed_settings_are_named(self):
        with tempfile.TemporaryDirectory() as td:
            install = _build_install(Path(td))
            cfg = install / "X6Game" / "Saved" / "Config" / "Windows" / "Engine.ini"
            cfg.write_text("[SystemSettings]\nr.ScreenPercentage=40\n", encoding="utf-8")
            warnings = inspect_game_config(install)["warnings"]
        self.assertIn("分辨率比例低于 50%", str(warnings))
        self.assertNotIn("纹理池", str(warnings))

    def test_missing_install_dir_degrades(self):
        rep = inspect_game_config(None)
        self.assertFalse(rep["available"])
        self.assertIn("未定位", rep["reason"])

    def test_no_ini_files_reports_reason(self):
        with tempfile.TemporaryDirectory() as td:
            install = Path(td) / "InfinityNikki"
            (install / "X6Game").mkdir(parents=True)
            rep = inspect_game_config(install)
        self.assertFalse(rep["available"])
        self.assertIn("未找到", rep["reason"])

    def test_oversize_psoversion_marked_and_values_empty(self):
        with tempfile.TemporaryDirectory() as td:
            install = _build_install(Path(td))
            (install / "X6Game" / "Saved" / "PSOVersion.ini").write_bytes(b"x" * (MAX_INI_BYTES + 10))
            rep = inspect_game_config(install)
        self.assertEqual(rep["psoversion"]["status"], "skipped_oversize")
        self.assertEqual(rep["psoversion"]["values"], {})
        self.assertTrue(rep["user_settings"]["exists"])

    def test_localappdata_fallback_location(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            install = root / "InfinityNikki"
            (install / "X6Game" / "Saved").mkdir(parents=True)
            la_cfg = root / "LocalAppData" / "X6Game" / "Saved" / "Config" / "Windows"
            la_cfg.mkdir(parents=True)
            (la_cfg / "GameUserSettings.ini").write_text(USER_TEXT, encoding="utf-8")
            rep = inspect_game_config(install, local_appdata=root / "LocalAppData")
        self.assertTrue(rep["user_settings"]["exists"])
        self.assertEqual(rep["user_settings"]["values"]["FullscreenMode"], "1")

    def test_postprocess_quality_whitelisted(self):
        text = "[Scalability]\nsg.PostProcessQuality=3\n"
        vals = parse_ini_text(text, ("sg.PostProcessQuality",))
        self.assertEqual(vals["sg.PostProcessQuality"], "3")

    def test_utf16_and_gbk_ini_decoding(self):
        sample = "[Scalability]\nsg.ShadowQuality=3\nsg.PostProcessQuality=2\nResolutionSizeX=1920\n"
        for enc_name in ("utf-8-sig", "utf-16-le", "gbk"):
            with self.subTest(enc=enc_name):
                with tempfile.TemporaryDirectory() as td:
                    install = _build_install(Path(td), user=None)
                    p = install / "X6Game" / "Saved" / "Config" / "Windows" / "GameUserSettings.ini"
                    p.parent.mkdir(parents=True, exist_ok=True)
                    payload = sample.encode("utf-16-le") if enc_name == "utf-16-le" else sample.encode(enc_name)
                    p.write_bytes(payload)
                    rep = inspect_game_config(install)
                vals = rep["user_settings"]["values"]
                self.assertEqual(vals["sg.ShadowQuality"], "3")
                self.assertEqual(vals["sg.PostProcessQuality"], "2")
                self.assertEqual(rep["user_settings"]["status"], "ok")
                self.assertEqual(rep["user_settings"]["diagnostics"]["format"], "plain_ini")

    def test_utf16le_with_bom_ini_decoding(self):
        sample = "[Scalability]\nsg.ShadowQuality=2\n"
        with tempfile.TemporaryDirectory() as td:
            install = _build_install(Path(td), user=None)
            p = install / "X6Game" / "Saved" / "Config" / "Windows" / "GameUserSettings.ini"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"\xff\xfe" + sample.encode("utf-16-le"))
            rep = inspect_game_config(install)
        self.assertEqual(rep["user_settings"]["values"]["sg.ShadowQuality"], "2")

    def test_xyp_private_encoded_ini_marked_without_decrypting(self):
        with tempfile.TemporaryDirectory() as td:
            install = _build_install(Path(td), user=None)
            p = install / "X6Game" / "Saved" / "Config" / "Windows" / "GameUserSettings.ini"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"_XYP_htvIs4dKStpVHJJ0j90" * 100)
            rep = inspect_game_config(install)
        us = rep["user_settings"]
        self.assertEqual(us["status"], "private_encoded")
        self.assertEqual(us["values"], {})
        self.assertEqual(us["diagnostics"]["format"], "xyp_private_encoded")
        self.assertIn("_XYP_", us["diagnostics"]["read_note"])
        self.assertIn("不", us["diagnostics"]["read_note"])
        self.assertNotIn("htvIs4dK", repr(us["diagnostics"]))


if __name__ == "__main__":
    unittest.main()
