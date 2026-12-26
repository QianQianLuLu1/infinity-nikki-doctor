"""M4/T3 + T6: read-only system policy snapshot and Engine.ini override detection."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.collect_game_config import ENGINE_INI_KEYS, inspect_game_config
from scripts.collect_system_policy import build_system_policy
from scripts.parse_blame_ranker import classify_crash_dimensions


def _tdr(**values):
    return lambda: {"status": "ok", "reason": None, "values": dict(values)}


class TestTdrPolicy(unittest.TestCase):
    def test_default_policy_no_findings(self):
        res = build_system_policy({}, tdr_reader=_tdr())
        self.assertEqual(res["findings"], [])
        self.assertTrue(res["registry_read_only"])
        self.assertTrue(res["available"])

    def test_tdr_level_zero_is_high(self):
        res = build_system_policy({}, tdr_reader=lambda: {"values": {"TdrLevel": 0}})
        self.assertTrue(res["available"])
        self.assertEqual(res["checks"][0]["status"], "ok")
        codes = {f["code"]: f["severity"] for f in res["findings"]}
        self.assertEqual(codes.get("tdr_detection_disabled"), "high")
        self.assertIn("核对", res["findings"][0]["detail"])
        self.assertNotIn("删除", res["findings"][0]["detail"])

    def test_tdr_delay_thresholds(self):
        low = build_system_policy({}, tdr_reader=_tdr(TdrDelay=1))
        self.assertEqual({f["code"]: f["severity"] for f in low["findings"]}["tdr_delay_too_low"], "high")
        for delay in (2, 3):
            self.assertFalse(build_system_policy({}, tdr_reader=_tdr(TdrDelay=delay))["findings"])
        relaxed = build_system_policy({}, tdr_reader=_tdr(TdrDelay=10))
        self.assertEqual({f["code"]: f["severity"] for f in relaxed["findings"]}["tdr_delay_relaxed"], "low")

    def test_registry_unavailable_never_crashes(self):
        res = build_system_policy({}, tdr_reader=lambda: {"status": "unavailable", "reason": "x", "values": {"TdrLevel": 0}})
        self.assertFalse(res["available"])
        self.assertEqual(res["findings"], [])
        self.assertEqual(res["checks"][0]["status"], "unavailable")

    def test_tdr_values_parsed_from_cim_block(self):
        res = build_system_policy({}, raw_blocks={"graphics_drivers": {"TdrDelay": 1, "TdrDdiDelay": 5}})
        codes = {f["code"]: f["severity"] for f in res["findings"]}
        self.assertEqual(codes.get("tdr_delay_too_low"), "high")

    def test_missing_block_reports_unavailable(self):
        res = build_system_policy({}, raw_blocks={"os": []})
        self.assertEqual(res["checks"][0]["status"], "unavailable")
        self.assertEqual(res["findings"], [])

    def test_null_block_reports_unavailable(self):
        for block in (None, {}, {"TdrLevel": False}, {"TdrDelay": "invalid"}):
            with self.subTest(block=block):
                res = build_system_policy({}, raw_blocks={"graphics_drivers": block})
                self.assertEqual(res["checks"][0]["status"], "unavailable")
                self.assertFalse(res["available"])
                self.assertFalse(res["findings"])

    def test_reader_exception_swallowed(self):
        def boom():
            raise OSError("denied")
        res = build_system_policy({}, tdr_reader=boom)
        self.assertEqual(res["findings"], [])
        self.assertEqual(res["checks"][0]["status"], "unavailable")

    def test_tdr_finding_feeds_sixth_dimension(self):
        res = build_system_policy({}, tdr_reader=_tdr(TdrDelay=1))
        cls = classify_crash_dimensions({"system_policy": res})
        self.assertEqual(cls["dimensions"]["system_policy"]["score"], 46)
        self.assertEqual(cls["leading_dimension"], "system_policy")


class TestPagefileAndGpuPreference(unittest.TestCase):
    def test_pagefile_disabled_medium_below_32gb(self):
        snap = {"system": {"pagefile": {"policy": "disabled"}, "total_ram_gb": 16.0}}
        res = build_system_policy(snap, tdr_reader=_tdr())
        self.assertEqual({f["code"]: f["severity"] for f in res["findings"]}["pagefile_disabled"], "medium")

    def test_pagefile_disabled_low_at_32gb(self):
        snap = {"system": {"pagefile": {"policy": "disabled"}, "total_ram_gb": 32.0}}
        res = build_system_policy(snap, tdr_reader=_tdr())
        self.assertEqual({f["code"]: f["severity"] for f in res["findings"]}["pagefile_disabled"], "low")

    def test_pagefile_small_max_flagged_low(self):
        snap = {"system": {"pagefile": {"policy": "manual", "configured_max_total_mb": 2048}, "total_ram_gb": 32.0}}
        res = build_system_policy(snap, tdr_reader=_tdr())
        self.assertIn("pagefile_max_too_small", {f["code"] for f in res["findings"]})

    def test_hybrid_without_preference_flagged(self):
        snap = {"gpu": {"has_integrated_gpu": True, "has_discrete_gpu": True,
                        "user_gpu_preference": {"explicit_high_performance_found": False}}}
        res = build_system_policy(snap, tdr_reader=_tdr())
        self.assertIn("gpu_preference_not_set", {f["code"] for f in res["findings"]})

    def test_desktop_without_preference_not_flagged(self):
        snap = {"gpu": {"has_integrated_gpu": False, "has_discrete_gpu": True,
                        "user_gpu_preference": {"explicit_high_performance_found": False}}}
        res = build_system_policy(snap, tdr_reader=_tdr())
        self.assertNotIn("gpu_preference_not_set", {f["code"] for f in res["findings"]})

    def test_two_mediums_cross_threshold(self):
        snap = {"system": {"pagefile": {"policy": "disabled"}, "total_ram_gb": 16.0},
                "gpu": {"has_integrated_gpu": True, "has_discrete_gpu": True,
                        "user_gpu_preference": {"explicit_high_performance_found": False}}}
        res = build_system_policy(snap, tdr_reader=_tdr())
        cls = classify_crash_dimensions({"system_policy": res})
        self.assertEqual(cls["dimensions"]["system_policy"]["score"], 44)
        self.assertEqual(cls["leading_dimension"], "system_policy")


class TestEngineIni(unittest.TestCase):
    def _write(self, text: str) -> tuple[str, tempfile.TemporaryDirectory]:
        tmp = tempfile.TemporaryDirectory()
        install = Path(tmp.name) / "Game"
        cfg_dir = install / "X6Game" / "Saved" / "Config" / "Windows"
        cfg_dir.mkdir(parents=True)
        (cfg_dir / "Engine.ini").write_text(text, encoding="utf-8")
        return str(install), tmp

    def test_no_engine_ini_reports_not_found(self):
        with tempfile.TemporaryDirectory() as t:
            res = inspect_game_config(t)
            block = res["user_engine_ini"]
            self.assertFalse(block["exists"])
            self.assertEqual(block["overridden_keys"], [])

    def test_non_default_keys_become_overrides(self):
        install, tmp = self._write("[SystemSettings]\nr.ScreenPercentage=100\nt.MaxFPS=60\n")
        with tmp:
            res = inspect_game_config(install)
            block = res["user_engine_ini"]
            self.assertTrue(block["exists"])
            self.assertEqual(block["overridden_keys"], ["t.MaxFPS"], "与默认值相同的键不算覆盖")
            self.assertEqual(block["values"].get("t.MaxFPS"), "60")
            codes = {w.get("code") for w in res["warnings"]}
            self.assertIn("engine_ini_override_detected", codes)

    def test_aggressive_override_flagged(self):
        install, tmp = self._write("[SystemSettings]\nr.ScreenPercentage=40\nr.Streaming.PoolSize=0\n")
        with tmp:
            res = inspect_game_config(install)
            codes = {w.get("code") for w in res["warnings"]}
            self.assertIn("engine_ini_aggressive_override", codes)

    def test_only_whitelisted_keys_are_read(self):
        install, tmp = self._write("[SystemSettings]\nr.ScreenPercentage=80\nr.SecretKey=1\n")
        with tmp:
            res = inspect_game_config(install)
            self.assertNotIn("r.SecretKey", res["user_engine_ini"]["values"])
            self.assertTrue(set(res["user_engine_ini"]["values"]).issubset(set(ENGINE_INI_KEYS)))

    def test_engine_ini_alone_keeps_report_available_flag_honest(self):
        install, tmp = self._write("[SystemSettings]\nt.MaxFPS=120\n")
        with tmp:
            res = inspect_game_config(install)
            self.assertFalse(res["available"], "只有 Engine.ini 时不应声称已解析到官方配置文件")
            self.assertTrue(res["user_engine_ini"]["exists"])

    def test_engine_ini_override_feeds_planner_flag(self):
        from scripts import triage_planner as planner
        flags = planner.build_evidence_flags({
            "game_config": {"user_engine_ini": {"exists": True, "overridden_keys": ["t.MaxFPS"]}},
        })
        self.assertTrue(flags["engine_ini"])


if __name__ == "__main__":
    unittest.main()
